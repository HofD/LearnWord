"""Regenerate the provisioned LearnWord Grafana dashboards with Python 3."""
import json
from pathlib import Path

OUT = Path(__file__).resolve().parent / 'dashboards'
OUT.mkdir(exist_ok=True)
SOURCE = {'type': 'prometheus', 'uid': 'lw-prometheus'}
NAMES = {'overview':'Состояние системы', 'api':'Производительность API',
         'learning':'Обучение и повторение', 'accounts':'Регистрация и почта', 'coach':'AI Coach'}
links = [dict(type='link', title=title, url=f'/d/lw-{key}', keepTime=True, targetBlank=False)
         for key, title in NAMES.items()]


class Board:
    def __init__(self, key, note, window='6h'):
        self.key = key
        self.note = note
        self.window = window
        self.panels = []
        self.y = 0

    def row(self, *cells, stat=False):
        width = 24 // len(cells)
        height = 4 if stat else 8
        for n, (title, query, unit, legend, levels, tooltip) in enumerate(cells):
            series = [(query, legend)] if isinstance(query, str) else query
            targets = [dict(datasource=SOURCE, expr=expr, legendFormat=label,
                            refId=chr(65+i), instant=stat, range=not stat, editorMode='code')
                       for i, (expr, label) in enumerate(series)]
            fields = dict(unit=unit, color=dict(mode='thresholds' if stat else 'palette-classic'),
                          noValue='Нет данных', min=0)
            if stat:
                colors = ['green','orange','red'] if levels else ['blue']
                if levels and levels[0] < 0:
                    colors = ['red','orange','green']
                    levels = [-v for v in levels]
                fields['thresholds'] = dict(mode='absolute', steps=[
                    dict(color=color, value=value) for color,value in zip(colors,[None]+list(levels))])
                options = dict(reduceOptions=dict(calcs=['lastNotNull'],fields='',values=False),
                               colorMode='value',graphMode='none',textMode='value')
            else:
                fields['custom'] = dict(drawStyle='line',lineWidth=2,fillOpacity=9,showPoints='auto',
                                        spanNulls=False,axisPlacement='auto')
                options = dict(legend=dict(displayMode='table',placement='bottom',showLegend=True,
                                           calcs=['lastNotNull','max']),
                               tooltip=dict(mode='multi',sort='desc'))
            self.panels.append(dict(id=len(self.panels)+1,title=title,description=tooltip,
                                    type='stat' if stat else 'timeseries', datasource=SOURCE,
                                    gridPos=dict(x=n*width,y=self.y,w=width,h=height),
                                    fieldConfig=dict(defaults=fields,overrides=[]),
                                    options=options,targets=targets))
        self.y += height

    def save(self):
        self.panels.append(dict(id=len(self.panels)+1,type='text',title='Как читать показатели',
                                gridPos=dict(x=0,y=self.y,w=24,h=3),
                                options=dict(mode='markdown',content=self.note)))
        data = dict(uid='lw-'+self.key,title='LW · '+NAMES[self.key],description=self.note,
                    refresh='30s',time={'from':'now-'+self.window,'to':'now'},timezone='browser',
                    schemaVersion=39,version=1,editable=False,tags=['LearnWord','production'],
                    panels=self.panels,links=[s for s in links if s['title']!=NAMES[self.key]])
        (OUT/(self.key+'.json')).write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n')


def p(title, expr, unit='short', legend='', levels=(), hint=''):
    return title, expr, unit, legend or title, levels, hint

# Keep current counter values separate from Prometheus range estimates.
NOTE = ('Карточки показывают накопленные значения текущего сборщика, включая импортированные события. '
        'Графики показывают изменение за скользящее окно 15 минут. Для первого интервала нужны две точки. '
        'Пустой график задержек означает отсутствие измерений. На малой выборке p95 приблизителен.')


def http(group, status='2..'):
    return 'lw_http_requests_total{group=~"'+group+'",status=~"'+status+'"}'


def total(metric):
    return 'sum('+metric+')'


def growth(metric, by=''):
    return ('sum by ('+by+')' if by else 'sum')+'(increase('+metric+'[15m]))'


def latency(group, q='0.95'):
    return 'histogram_quantile('+q+', '+growth('lw_http_duration_seconds_bucket{group=~"'+group+'"}','le,group')+')'


def avg_http(group):
    return 'sum(lw_http_duration_seconds_sum{group="'+group+'"}) / sum(lw_http_duration_seconds_count{group="'+group+'"})'


def success(label, group):
    return p(label,total(http(group)))


b = Board('api', NOTE+' Измерения внутренних сервисов могут относиться к одному и тому же запросу. Проверка авторизации каждые 30 секунд даёт ожидаемый ответ 401 в Gateway. Учитывайте её при оценке нагрузки.')
b.row(success('Успешные запросы API','api|review|learning|coach|register|resend|forgot|confirm'),
      p('Ошибки 5xx · весь сайт',total(http('.*','5..')),levels=(1,3)),
      p('Ограничения 429',total(http('.*','429'))),
      p('Доступно источников логов','sum(lw_log_source_up)'),stat=True)
b.row(p('Запросы · за 15 мин', growth('lw_http_requests_total','group'),legend='{{group}}'),
      p('Ответы 4xx и 5xx · за 15 мин',growth(http('.*','[45]..'),'status'),legend='HTTP {{status}}'))
b.row(p('Nginx · p95 успешных запросов',latency('.+'),'s','{{group}}'),
      p('Сервисы · p95 обработки','histogram_quantile(0.95, '+growth('lw_service_duration_seconds_bucket','le,service')+')','s','{{service}}'))
b.row(p('Обработано сервисами · за 15 мин',growth('lw_service_requests_total','service'),legend='{{service}}'),
      p('Доступность источников · 1 означает доступен','lw_log_source_up',legend='{{source}}'))
b.save()

b = Board('learning', NOTE+' Это сетевые запросы, а не уникальные карточки или сессии. Время отрисовки браузера не входит в замер.')
b.row(success('Review · 2xx','review'),p('Review · среднее',avg_http('review'),'s'),
      success('Learning · 2xx','learning'),p('Learning · среднее',avg_http('learning'),'s'),stat=True)
for group,title in [('review','Повторение'),('learning','Обучение')]:
    b.row(p(title+' · по статусам за 15 мин',growth(http(group,'...'),'status'),legend='HTTP {{status}}'),
          p(title+' · время ответа 2xx',[(latency(group,'0.50'),'Медиана'),(latency(group),'p95')],'s'))
b.row(p('Накопленный p95 · успешные запросы', 'histogram_quantile(0.95, sum by (le,group) (lw_http_duration_seconds_bucket{group=~"learning|review"}))', 's', '{{group}}'))
b.save()

b = Board('accounts', NOTE+' Регистрация может повторно отправить письмо. Ответ 2xx не равен новому пользователю. SMTP подтверждает приём, а не доставку в почтовый ящик.')
mail = 'register|confirm|resend|forgot'
b.row(success('Регистрация · 2xx','register'),success('Подтверждение · 2xx','confirm'),
      p('Принято SMTP',total('lw_smtp_accepted_total')),p('Ограничения 429',total(http(mail,'429'))),stat=True)
b.row(p('Запросы · за 15 мин',growth(http(mail,'...'),'group'),legend='{{group}}'),
      p('Принято SMTP · за 15 мин',growth('lw_smtp_accepted_total','kind'),legend='{{kind}}'))
b.row(p('Ответы 4xx и 5xx · за 15 мин',growth(http(mail,'[45]..'),'group,status'),legend='{{group}} · {{status}}'),
      p('Время ответа · p95 для 2xx',latency(mail),'s','{{group}}'))
b.row(p('Ошибки отправки писем · за 15 мин',growth('lw_smtp_failures_total')))
b.save()

b = Board('coach', NOTE+' Вызов API не всегда требует новой генерации. Этап Provider включает клиентскую обработку ответа. При малом числе событий ориентируйтесь на среднее и количество.')
b.row(success('Coach · 2xx','coach'),p('Ответ API · среднее',avg_http('coach'),'s'),
      p('Вызовы провайдера',total('lw_coach_phase_seconds_count{phase="Provider"}')),
      p('Провайдер · среднее','sum(lw_coach_phase_seconds_sum{phase="Provider"}) / sum(lw_coach_phase_seconds_count{phase="Provider"})','s'),stat=True)
b.row(p('Обращения · за 15 мин',growth(http('coach','...'),'status'),legend='HTTP {{status}}'),
      p('Ответ API · p95 для 2xx',latency('coach'),'s','Coach'))
for where,title in [('="Provider"','Вызов провайдера'),('!="Provider"','Внутренняя обработка')]:
    b.row(p(title+' · накопленное среднее','sum by (phase) (lw_coach_phase_seconds_sum{phase'+where+'}) / sum by (phase) (lw_coach_phase_seconds_count{phase'+where+'})','s','{{phase}}'))
b.save()

b = Board('overview', 'Ожидаются шесть внутренних проверок каждые 30 секунд. Они не подтверждают доступность сайта из внешней сети. '
          'При остановке самого сервера эти панели перестанут получать данные. Показатели ресурсов относятся ко всему узлу.', window='30m')
cpu = '100 * (1 - avg(rate(node_cpu_seconds_total{job="node",mode="idle"}[5m])))'
mem = 'node_memory_MemAvailable_bytes{job="node"}'
disk = 'node_filesystem_avail_bytes{job="node",mountpoint="/",fstype!="rootfs"}'
probes = 'probe_success{job="blackbox"}'
alerts = 'ALERTS{alertstate="firing",alertname=~"LW.*"}'
b.row(p('Успешно · из 6 проверок',total(probes),levels=(-5,-6)),
      p('Активные сигналы','count('+alerts+') or vector(0)',levels=(1,2)),
      p('CPU · за 5 мин',cpu,'percent',levels=(70,85)),
      p('Доступно памяти',mem,'bytes',levels=(-536870912,-1073741824)),stat=True)
b.row(p('Копия S3 · возраст', 'time() - lw_backup_last_success_timestamp_seconds','s',levels=(21600,25200)),
      p('Копия S3 · размер', 'lw_backup_size_bytes','bytes'),
      p('Ошибка бэкапа · 1 = да', '1 - lw_backup_last_run_success',levels=(0.5,1),
        hint='0 — последний запуск успешен, 1 — произошла ошибка.'), stat=True)
b.row(p('Настройки · давность проверки', 'time() - lw_config_backup_last_check_seconds','s',levels=(1800,3600)),
      p('Ошибка конфигурации · 1 = да', '1 - lw_config_backup_success',levels=(0.5,1),
        hint='Проверка изменений раз в 15 минут. В S3 отправляются только изменённые группы.'),stat=True)
b.row(p('Проверки · 1 означает успех',probes,legend='{{target}}'),
      p('Отклик проверок','probe_duration_seconds{job="blackbox"}','s','{{target}}'))
b.row(p('CPU · за 5 мин',cpu,'percent','Загрузка'),p('Доступно памяти',mem,'bytes','RAM'),
      p('Свободно на диске',disk,'bytes','Корневой раздел'))
b.row(p('Источники Prometheus · 1 означает доступен','min by (job) (up)',legend='{{job}}'),
      p('Сработавшие правила', 'sum by (alertname) ('+alerts+') or vector(0)',legend='{{alertname}}'))
b.save()
