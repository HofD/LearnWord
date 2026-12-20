#!/usr/bin/env python3
"""LW encrypted change-only backups. No plaintext secrets or row data in manifests."""
import datetime as dt
import fcntl
import hashlib
import io
import json
from pathlib import Path
import re
import secrets
import sqlite3
import subprocess as sp
import sys
import tarfile
import tempfile
import time

from backup import STORE, ETC, HERE, NAME, check, cloud, digest

ROOT = 'tw:lw-backup/'
GROUPS = ('identity','infrastructure','monitoring','releases','manifests')
STATE = STORE / 'configuration'
CONFIG_NAME = re.compile(r'lwcfg-\d{8}T\d{6}Z-[a-f0-9]{8}\.tar\.age')
DAY=86400

def encoded(obj):
    return json.dumps(obj,sort_keys=True,separators=(',',':')).encode()

def remote_bytes(name):
    with tempfile.TemporaryFile(dir='/dev/shm') as f:
        cloud('cat',ROOT+name,stdout=f)
        f.seek(0)
        return f.read()

def files_in(group):
    with tempfile.TemporaryFile(dir='/dev/shm') as f:
        cloud('lsf',ROOT+group+'/', '--files-only','--max-depth','1',stdout=f)
        f.seek(0)
        return set(f.read().decode().splitlines())

def previous(group):
    p=STATE/(group+'.json')
    return json.loads(p.read_text()) if p.exists() else {}

def save(group,files,tmp,logical=None):
    # Fingerprints never leave the backup host. The public archive names are random.
    key=(ETC/'recipient').read_text().strip()
    check(re.fullmatch('age1[a-z0-9]{58}',key),'Invalid recipient')
    h=hashlib.sha256(key.encode())
    for name,data in sorted(files.items()):
        h.update(encoded([name,hashlib.sha256((logical or {}).get(name,data)).hexdigest()]))
    old=previous(group)
    if old.get('fingerprint')==h.hexdigest():
        current=files_in(group)
        if {old['name'],old['name']+'.sha256'} <= current:
            print(group,'unchanged',flush=True)
            return old
    name=dt.datetime.now(dt.timezone.utc).strftime('lwcfg-%Y%m%dT%H%M%SZ-')+secrets.token_hex(4)+'.tar.age'
    remote=group+'/'+name
    path=tmp/name
    with path.open('xb') as out,sp.Popen([HERE/'age','-r',key],stdin=sp.PIPE,stdout=out) as age:
        with tarfile.open(fileobj=age.stdin,mode='w|') as tar:
            for filename,data in sorted(files.items()):
                entry=tarfile.TarInfo(filename)
                entry.mode=0o600
                entry.size=len(data)
                tar.addfile(entry,io.BytesIO(data))
        age.stdin.close()
        check(age.wait()==0,'age failed')
    sha=digest(path)
    side=tmp/(name+'.sha256')
    side.write_text(sha+'  '+name+'\n')
    cloud('copyto','--immutable',str(path),ROOT+remote)
    check(hashlib.sha256(remote_bytes(remote)).hexdigest()==sha,'Archive verification failed')
    cloud('copyto','--immutable',str(side),ROOT+remote+'.sha256')
    check(remote_bytes(remote+'.sha256')==side.read_bytes(),'Checksum verification failed')
    state=dict(fingerprint=h.hexdigest(),name=name,sha256=sha,bytes=path.stat().st_size)
    temp=STATE/(group+'.tmp')
    temp.write_bytes(encoded(state))
    temp.replace(STATE/(group+'.json'))
    print(group,'verified',name,flush=True)
    return state

def volume(name):
    return Path(sp.check_output(['docker','volume','inspect','-f','{{.Mountpoint}}',name],text=True).strip())

def identity(tmp):
    keys=volume('learnword_identity-keys')
    parts={p.name:p.read_bytes() for p in keys.glob('key-*.xml') if p.is_file() and not p.is_symlink()}
    check(parts,'No Identity keys')
    return save('identity',parts,tmp)

def read_paths(paths):
    result={}
    for p in map(Path,paths):
        check(p.is_file() and not p.is_symlink(), 'Missing or unexpected backup source '+str(p))
        result[str(p).lstrip('/')]=p.read_bytes()
    return result

def infrastructure(tmp):
    paths=['/images/lw/.env','/images/lw/docker-compose.yml',
           '/etc/nginx/nginx.conf','/etc/nginx/sites-available/learnword.online.conf',
           '/etc/nginx/conf.d/lw.conf','/etc/logrotate.d/nginx',
           '/etc/letsencrypt/cli.ini','/etc/letsencrypt/options-ssl-nginx.conf',
           '/etc/letsencrypt/renewal/learnword.online.conf',
           '/usr/local/sbin/lw-sample','/etc/lw-backup/recipient']
    paths.extend(Path('/etc/systemd/system').glob('lw-*.service'))
    paths.extend(Path('/etc/systemd/system').glob('lw-*.timer'))
    for glob in ('*.py','*.sh','*.sql'):
        paths.extend(HERE.glob(glob))
    override=Path('/images/lw/docker-compose.override.yml')
    if override.exists():
        paths.append(override)
    parts=read_paths(paths)
    check(not re.search(rb'(?im)^\s*(?:export\s+)?(?:LW_)?(?:S3_|AWS_)',parts['images/lw/.env']),
          'S3 credentials cannot be part of application configuration')
    return save('infrastructure',parts,tmp)

def grafana(tmp):
    base=Path('/opt/lw-monitoring')
    paths=[base/name for name in ('compose.yml','blackbox.yml','prometheus.yml','targets.py',
           'install.sh','exporter/exporter.py','build_dashboards.py','verify.py')]
    for glob in ('provisioning/*/*.yml','dashboards/*.json','rules/*.yml'):
        paths.extend(base.glob(glob))
    paths.append('/etc/lw-monitoring/admin')
    parts=read_paths(paths)
    # SQLite online backup, never copy live WAL files. Watch durable settings, not live sessions.
    db=volume('lw-monitoring_grafana')/'grafana.db'
    snapshot=tmp/'grafana.db'
    source=sqlite3.connect(db.as_uri()+'?mode=ro',uri=True,timeout=5)
    dest=sqlite3.connect(snapshot)
    try:
        source.backup(dest,pages=512,sleep=0.05)
        check(dest.execute('pragma quick_check').fetchone()==('ok',),'Bad Grafana snapshot')
        tables={r[0] for r in dest.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        fingerprint=hashlib.sha256()
        for tbl in ('user','org','org_user','user_role','preferences','data_source','dashboard','folder',
                    'dashboard_acl','alert_rule','alert_configuration','ngalert_configuration',
                    'sso_setting','plugin_setting','resource','team','team_member','permission','role'):
            if tbl not in tables:
                continue
            columns=[r[1] for r in dest.execute(f'pragma table_info("{tbl}")')
                     if r[1] not in ('last_seen_at','last_seen','updated','updated_at','last_checked_at')]
            fields=','.join('"'+x.replace('"','""')+'"' for x in columns)
            query=f'SELECT {fields} FROM "{tbl}"'
            if tbl=='resource':
                query+=' WHERE "group" NOT IN (\'advisor.grafana.app\',\'userstorage.grafana.app\')'
            fingerprint.update(encoded([tbl,columns]))
            for row in sorted(hashlib.sha256(repr(r).encode()).digest() for r in dest.execute(query)):
                fingerprint.update(row)
        # Strip active web sessions from the copy. Never modify the source database.
        for tbl in ('user_auth_token','user_external_session','session'):
            if tbl in tables:
                dest.execute(f'DELETE FROM "{tbl}"')
        dest.commit()
        dest.execute('VACUUM')
    finally:
        dest.close()
        source.close()
    parts['grafana.db']=snapshot.read_bytes()
    return save('monitoring',parts,tmp,{'grafana.db':fingerprint.digest()})

def release(tmp):
    raw=Path('/images/lw/release.json').read_bytes()
    doc=json.loads(raw)
    for key in ('backend','frontend'):
        check(re.fullmatch('[0-9a-f]{40}',doc[key]),'Bad release revision')
    check(re.fullmatch('[a-zA-Z0-9_][a-zA-Z0-9_.-]{0,127}',doc['image_tag']),'Invalid release')
    for name in ('gateway','identityservice','learnword.webapi','learnword.identity','webapp'):
        tag=sp.check_output(['docker','inspect','-f','{{.Config.Image}}','learnword-'+name+'-1'],text=True).strip()
        check(tag.endswith(':'+doc['image_tag']),'Running tag differs from recorded release')
    return save('releases',{'release.json':encoded(doc)},tmp)

def expiry(names,group,keep,now):
    matcher=NAME if group=='postgres' else CONFIG_NAME
    for name in sorted(names):
        if name==keep or not matcher.fullmatch(name) or name+'.sha256' not in names:
            continue
        try:
            created=dt.datetime.strptime(name.split('-')[1],'%Y%m%dT%H%M%SZ').replace(tzinfo=dt.timezone.utc)
        except ValueError:
            continue
        if now-created.timestamp() >= 14*DAY:
            yield name

def prune(group,info):
    names=files_in(group)
    keep=info['name']
    check({keep,keep+'.sha256'}<=names,'Latest pair missing, refusing cleanup')
    expired=list(expiry(names,group,keep,time.time()))
    if not expired:
        return
    check(hashlib.sha256(remote_bytes(group+'/'+keep)).hexdigest()==info['sha256'],'Bad current archive')
    for name in expired:
        for suffix in ('','.sha256'):
            cloud('deletefile',ROOT+group+'/'+name+suffix)
    print('Expired pairs',group,len(expired))

def main():
    STATE.mkdir(mode=0o700,parents=True,exist_ok=True)
    with (STATE/'lock').open('w') as lock,tempfile.TemporaryDirectory(dir='/dev/shm') as folder:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        tmp=Path(folder)
        results={'releases':release(tmp),'identity':identity(tmp),
                 'infrastructure':infrastructure(tmp),'monitoring':grafana(tmp)}
        refs={k:{field:v[field] for field in ('name','sha256','bytes')} for k,v in results.items()}
        results['manifests']=save('manifests',{'manifest.json':encoded(refs)},tmp)
        for group,info in results.items():
            prune(group,info)
        with (STORE/'lock').open('w') as db_lock:
            fcntl.flock(db_lock,fcntl.LOCK_EX)
            prune('postgres',json.loads((STORE/'last.json').read_text()))
        stamp=STATE/'last.tmp'
        stamp.write_text(str(int(time.time())))
        stamp.replace(STATE/'success')

if __name__=='__main__':
    main()
