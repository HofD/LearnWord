# Восстановление LearnWord

Служба lw-config-backup проверяет изменения каждые 15 минут и после деплоя. В lw-backup хранятся зашифрованные age группы identity, infrastructure, releases и monitoring. Группа manifests связывает их по именам и SHA-256. База независима, расписание и доступы описаны в [инструкции](../backup/README.md). История хранится 14 дней. Последний экземпляр каждой группы защищён от удаления даже при долгом отсутствии изменений. Не задавайте безусловное удаление всех объектов бакета. Старые манифесты могут ссылаться на уже удалённую версию компонента. Всегда проверяйте комплект до восстановления.

## Репетиция на Mac

Нужны соседние Git-клоны LearnWord и LearnWordWebApp с нужными ревизиями, Docker Desktop, Node с Playwright и Chromium, Python 3, ключ ~/.ssh/lw_backup.agekey. Выполняйте команды из deploy/disaster-recovery. В закрытый каталог вне Git (режим 0700) скачайте последнюю полную пару из manifests/ и переименуйте в manifests.tar.age и manifests.tar.age.sha256. Сверьте SHA-256. Прочитайте список объектов локально командой
`age -d -i ~/.ssh/lw_backup.agekey "$STAGE/manifests.tar.age" | tar -xOf - manifest.json`.
Здесь STAGE — абсолютный путь к этому каталогу. Скачайте из каждого префикса объект по полю name и его .sha256, назовите их по схеме identity.tar.age и identity.tar.age.sha256. Выбранную пару postgres/ назовите db.tar.age и db.tar.age.sha256.

```bash
set -e
docker build -f ../backup/Dockerfile.age -t lw-restore-age:1 ../backup
docker pull python:3.11-slim
docker pull postgres@sha256:13549a9e842d6c688c77087e518976f54fa998fb961eeb642e9f86ff0af27caa
docker pull axllent/mailpit:v1.27
docker pull nginx:1.27-alpine
python3 check_set.py "$STAGE"
# Подставьте обе ревизии, выведенные проверкой
bash build.sh "$BACKEND" "$FRONTEND"
trap 'python3 drill.py down' EXIT
python3 drill.py "$STAGE"
python3 qa.py
```

Запускайте блок отдельным Bash-скриптом. После остановки удалите скачанные пары и пять локальных образов проекта lw-dr3 с тегом dr3. Стенд использует внутреннюю сеть, временные пароли, локальную почту и заглушку AI. Не подключайте штатный .env к стенду.

## Новый сервер при аварии

1. Проверьте комплект. На доверенной машине расшифруйте группы в закрытой временной файловой системе. Проверьте пути в tar перед переносом. Не переносите личный ключ age на сервер.
2. На новом PostgreSQL создайте отдельную БД и роль приложения. Выполните pg_restore --exit-on-error --single-transaction --no-owner --no-acl для lw.dump от имени владельца. Сверьте результат inventory.sql с inventory.txt, проверьте права.
3. Верните файлы infrastructure по исходным путям, ограничьте .env правами 0600, замените подключение БД. До старта Identity восстановите XML в том learnword_identity-keys с владельцем UID 1654 и правами 0600. Верните release.json в /images/lw. Соберите штатные образы по обеим ревизиям и image_tag через docker-compose.build.yml по [инструкции](../health/README.md). build.sh предназначен только для репетиции.
4. Запустите Compose, проверьте health, авторизацию и чтение коллекций. Проверьте Nginx, выпустите TLS заново. Переключайте DNS только после приёмки. Старый узел сохраните до проверки отката.
5. Восстановите monitoring и grafana.db в остановленный том Grafana с правами владельца службы. Запустите мониторинг и verify.py. История Prometheus не архивируется. Верните S3-доступ отдельно, выполните установку из ../backup, затем bash stage3.sh в /opt/lw-backup. Проверьте таймеры и новые объекты.
