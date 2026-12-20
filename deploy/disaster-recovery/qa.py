"""Run only against the disposable lw-dr3 stack after comparing the restored snapshot."""
import html
import http.client
import json
import os
from pathlib import Path
import re
import secrets
import subprocess as sp
import uuid
from urllib.parse import urlsplit

def check(ok, step):
    if not ok:
        raise RuntimeError(step)

def docker(*args, data=None):
    proc = sp.run(['docker', *args], input=data, capture_output=True, timeout=30)
    check(proc.returncode == 0, 'isolated Docker operation failed')
    return proc.stdout.decode().strip()

def sql(statement):
    return docker('exec', '-i', 'lw-dr3-postgres-1', 'psql', '-XqAt', '-v', 'ON_ERROR_STOP=1',
                  '-U', 'postgres', '-d', 'lw_verify', data=statement.encode())

def verify_stack():
    check(not os.getenv('DOCKER_HOST') or os.environ['DOCKER_HOST'].startswith('unix:'), 'remote Docker')
    check(docker('context','inspect','--format','{{.Endpoints.docker.Host}}').startswith('unix:'), 'remote context')
    ids = docker('ps','-q','--filter','label=com.docker.compose.project=lw-dr3').splitlines()
    check(len(ids)>=7, 'incomplete drill')
    ports=set()
    check(docker('network','inspect','-f','{{.Internal}}','lw-dr3_default')=='true','network not private')
    for c in json.loads(docker('inspect',*ids)):
        networks = c['NetworkSettings']['Networks']
        relay=c['Name']=='/lw-dr3-relay-1'
        check(set(networks)==({'lw-dr3_default','lw-dr3_ingress'} if relay else {'lw-dr3_default'}), 'unexpected network')
        for bindings in (c['HostConfig']['PortBindings'] or {}).values():
            for binding in bindings or []:
                check(binding['HostIp']=='127.0.0.1','public binding')
                ports.add(int(binding['HostPort']))
    check({18080,15100,18025} <= ports, 'missing ports')
    check(sql('SELECT current_database()')=='lw_verify','unexpected DB')

def request(path, body=None, token=None, status=(200,), port=15100):
    conn=http.client.HTTPConnection('127.0.0.1',port,timeout=40)
    headers={'Content-Type':'application/json'}
    if token:
        headers['Authorization']='Bearer '+token
    conn.request('GET' if body is None else 'POST', path, json.dumps(body) if body is not None else None, headers)
    response=conn.getresponse()
    data=response.read()
    conn.close()
    check(response.status in status, path.split('?')[0]+' HTTP '+str(response.status))
    return json.loads(data) if data and 'json' in response.getheader('Content-Type','') else data

def main():
    verify_stack()
    check(b'<app-root' in request('/',port=18080),'webapp')
    request('/api/collections',status=(401,))
    seed=secrets.token_hex(10)
    user=dict(email='dr-'+seed+'@example.invalid',password='Dr3!'+secrets.token_hex(16))
    request('/api/account/register',user)
    mail=next(m for m in request('/api/v1/messages',port=18025)['messages'] if m['To'][0]['Address']==user['email'])
    body=request('/api/v1/message/'+mail['ID'],port=18025)['HTML']
    query=urlsplit(html.unescape(re.search(r"""href=['"]([^'"]+)""",body)[1])).query
    request('/api/account/confirm?'+query)
    token=request('/api/auth/login',user)['token']
    print('Landing, 401, registration, Mailpit, confirmation, login OK',flush=True)
    def api(path, body=None, status=(200,)):
        return request('/api/'+path,body,token,status)
    check(not api('collections')['collections'],'new user isolation')
    title='Recovery '+seed
    cid=api('collections',{'name':title},(201,200))['id']
    card=api('cards',dict(collectionId=cid, words=[dict(value='forest',translation='лес',transcription='forest')]),(201,200))['id']
    check(api(f'collections/{cid}')['cards'][0]['words'][0]['value']=='forest','word round trip')
    learn=f'learning/collections/{cid}/'
    check(api(learn+'today')['cards'][0]['id']==card,'today plan')
    session=api(learn+'sessions',{},(200,201))['id']
    api(f'review/cards/{card}/review',dict(outcome='Good',sessionId=session,requestId=str(uuid.uuid4())),(200,204))
    complete=api(f'learning/sessions/{session}/complete',{})
    check(complete['completedCardsCount']==1 and complete['completedAt'],'session completion')
    check(api(learn+'summary')['attemptsCount']==1,'attempt summary')
    check(sql(f'SELECT "ReviewCount" FROM words."Cards" WHERE "Id"={int(card)}')=='1','persisted review')
    print('Collection, card, plan, session, review, persisted result OK',flush=True)
    largest,count=map(int,sql('SELECT "CollectionId", count(*) FROM words."Cards" WHERE "DeletedAt" IS NULL GROUP BY 1 ORDER BY 2 DESC LIMIT 1').split('|'))
    check(count>1000,'no large collection')
    api(f'collections/{largest}',status=(403,404))
    # Only add an ephemeral ownership link in the disposable copy, never impersonate a restored user.
    link=str(uuid.uuid4())
    sql(f"""INSERT INTO identitywords."CollectionIdentities" ("Id","UserId","CollectionId")
        SELECT '{link}', "Id", {largest} FROM public."AspNetUsers" WHERE "Email"='{user['email']}'""")
    try:
        cards=api(f'collections/{largest}')['cards']
        check(len(cards)==count,'restored collection size')
        print('Restored collection, cards:',count,'words:',sum(len(c['words']) for c in cards),flush=True)
    finally:
        sql(f"""DELETE FROM identitywords."CollectionIdentities" WHERE "Id"='{link}'""")
    api(f'collections/{largest}',status=(403,404))
    env = os.environ.copy()
    modules=Path.home()/'.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules'
    if (modules/'playwright').exists():
        env.setdefault('NODE_PATH',str(modules))
    browsers=sorted((Path.home()/'Library/Caches/ms-playwright').glob('chromium_headless_shell-*/chrome-headless-shell-mac-arm64/chrome-headless-shell'))
    if browsers:
        env.setdefault('DR_CHROMIUM',str(browsers[-1]))
    sp.run(['node',str(Path(__file__).with_name('qa-browser.cjs'))],env=env,input=json.dumps(dict(**user,title=title)).encode(),check=True,timeout=90)

if __name__=='__main__':
    main()
