#!/usr/bin/env python3
"""Read-only LW snapshot, client-side encryption and S3 read-back verification."""
import datetime as dt
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import subprocess as sp
import sys
import tarfile
import tempfile
import time

HERE = Path(__file__).resolve().parent
ETC = Path('/etc/lw-backup')
STORE = Path('/var/lib/lw-backup')
REMOTE = 'tw:lw-backup/postgres/'
PG = 'postgres@sha256:e7642ac3e515e24afb33f63eb6a21f3326e4c0ae6110129f5ef206ee48502c93'
NAME = re.compile(r'lw-\d{8}T\d{6}Z-[a-f0-9]{8}\.tar\.age')
os.umask(0o077)

def check(ok, message):
    if not ok:
        raise RuntimeError(message)

def client():
    # Only provide the necessary variables to the temporary postgres client.
    config = json.loads(sp.check_output(['docker','inspect','-f','{{json .Config.Env}}',
                                         'learnword-identityservice-1']))
    dsn = next(x.split('=',1)[1] for x in config if x.startswith('ConnectionStrings__LwConnection='))
    values = {k.lower():v for k,v in (part.split('=',1) for part in dsn.split(';') if '=' in part)}
    env = {'PG'+k.upper():values[key] for k,key in [('host','host'),('port','port'),
           ('database','database'),('user','username'),('password','password')]}
    env.update(PGSSLMODE='require',PGCONNECT_TIMEOUT='10',PGAPPNAME='lw-backup',
               PGOPTIONS='-c default_transaction_read_only=on -c lock_timeout=5000 -c statement_timeout=120000 -c idle_in_transaction_session_timeout=180000')
    cmd = ['docker','run','--rm','--pull=never','--read-only','--cap-drop=ALL','--user','postgres',
           '--cpus=0.5','--memory=256m','-i'] + [x for key in env for x in ('-e',key)] + [PG]
    return cmd, dict(os.environ, **env)

def snapshot(tmp):
    cmd,env=client()
    inventory=(HERE/'inventory.sql').read_text()
    with sp.Popen(cmd+['psql','-XqAt','-v','ON_ERROR_STOP=1'],env=env,stdin=sp.PIPE,
                  stdout=sp.PIPE,text=True) as proc:
        try:
            proc.stdin.write('BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY;\nSELECT pg_export_snapshot();\n')
            proc.stdin.flush()
            snap=proc.stdout.readline().strip()
            check(re.fullmatch('[0-9A-Fa-f-]+',snap),'No read-only snapshot')
            with (tmp/'lw.dump').open('wb') as dump:
                sp.run(cmd+['pg_dump','-Fc','--no-owner','--no-acl','--lock-wait-timeout=5s',
                       '--snapshot='+snap],env=env,stdout=dump,stdin=sp.DEVNULL,check=True,timeout=150)
            text,_=proc.communicate(inventory+'\nCOMMIT;\n',timeout=150)
            check(proc.returncode==0,'Snapshot inventory failed')
        finally:
            if proc.poll() is None:
                proc.kill()
    tables=[line.split('|')[0] for line in text.splitlines()]
    check({'public.AspNetUsers','words.Collections','words.Cards','words.Words',
           'identitywords.CollectionIdentities'} <= set(tables),'Required LW tables missing')
    (tmp/'inventory.txt').write_text(text)
    print('Read-only snapshot verified, tables:',len(tables),flush=True)

def encrypt(tmp, dest):
    key=(ETC/'recipient').read_text().strip()
    check(re.fullmatch('age1[a-z0-9]{58}',key),'Invalid age recipient')
    with dest.open('xb') as out, sp.Popen([HERE/'age','-r',key],stdin=sp.PIPE,stdout=out) as proc:
        with tarfile.open(fileobj=proc.stdin,mode='w|') as tar:
            for part in ('lw.dump','inventory.txt'):
                tar.add(tmp/part,arcname=part)
        proc.stdin.close()
        check(proc.wait()==0,'Encryption failed')
        out.flush()
        os.fsync(out.fileno())

def cloud(*args,stdout=None):
    path=ETC/'s3.env'
    check(path.stat().st_uid==0 and not path.stat().st_mode & 0o077,'s3.env must be private')
    env=dict(os.environ, RCLONE_CONFIG='/dev/null',RCLONE_CONFIG_TW_TYPE='s3',
        RCLONE_CONFIG_TW_PROVIDER='Other',RCLONE_CONFIG_TW_REGION='ru-1',
        RCLONE_CONFIG_TW_LOCATION_CONSTRAINT='ru-1',RCLONE_CONFIG_TW_FORCE_PATH_STYLE='true',
        RCLONE_CONFIG_TW_NO_CHECK_BUCKET='true',RCLONE_CONFIG_TW_ENV_AUTH='false',
        RCLONE_CONFIG_TW_ENDPOINT='https://s3.twcstorage.ru',RCLONE_CONFIG_TW_ACL='private')
    keys=dict(line.split('=',1) for line in path.read_text().splitlines() if line.startswith('S3_') and '=' in line)
    for k in ('ACCESS_KEY_ID','SECRET_ACCESS_KEY'):
        v=keys.get('S3_'+k,'').strip()
        if len(v)>1 and v[0]==v[-1] and v[0] in ['"',"'"]:
            v=v[1:-1]
        check(v,'Missing S3 credential')
        env['RCLONE_CONFIG_TW_'+k]=v
    # Avoid forwarding provider error bodies or authorization details into logs.
    result=sp.run([HERE/'rclone','--retries','3','--low-level-retries','5','--contimeout','10s',
                   '--timeout','60s',*args],env=env,stdout=stdout,stderr=sp.PIPE,timeout=300)
    if result.returncode:
        codes=re.findall(rb'(?:status code: |StatusCode: |HTTP/1.1 )(\d{3})',result.stderr)
        raise RuntimeError('S3 '+args[0]+' failed, status '+str(codes[-1:]))

def digest(path):
    h=hashlib.sha256()
    with path.open('rb') as f:
        for chunk in iter(lambda:f.read(1024*1024),b''):
            h.update(chunk)
    return h.hexdigest()

def upload(file,tmp):
    remote=REMOTE+file.name
    checksum=digest(file)
    cloud('copyto','--immutable',str(file),remote)
    with (tmp/'check').open('wb') as out:
        cloud('cat',remote,stdout=out)
    check(digest(tmp/'check')==checksum,'S3 verification failed')
    (tmp/'sum').write_text(checksum+'  '+file.name+'\n')
    cloud('copyto','--immutable',str(tmp/'sum'),remote+'.sha256')
    with (tmp/'remote-sum').open('wb') as out:
        cloud('cat',remote+'.sha256',stdout=out)
    check((tmp/'remote-sum').read_bytes()==(tmp/'sum').read_bytes(),'Checksum sidecar mismatch')
    print('Verified S3 read-back:',remote,'bytes:',file.stat().st_size,flush=True)
    (STORE/'last.tmp').write_text(json.dumps(dict(utc=int(time.time()),name=file.name,
                              sha256=checksum,size=file.stat().st_size)))
    (STORE/'last.tmp').replace(STORE/'last.json')
    old=sorted(p for p in STORE.iterdir() if NAME.fullmatch(p.name) and p.is_file())
    for p in old[:-2]:
        p.unlink()

def main():
    STORE.mkdir(mode=0o700,parents=True,exist_ok=True)
    with (STORE/'lock').open('w') as lock, tempfile.TemporaryDirectory(dir='/dev/shm') as folder:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        tmp=Path(folder)
        mode=sys.argv[1] if len(sys.argv)>1 else 'backup'
        if mode=='fetch':
            name=json.loads((STORE/'last.json').read_text())['name']
            check(NAME.fullmatch(name),'Bad archive name')
            cloud('cat',REMOTE+name,stdout=sys.stdout.buffer)
            return
        if mode=='publish':
            name=sys.argv[2]
            check(NAME.fullmatch(name),'Bad archive name')
            file=STORE/name
        else:
            check(mode in ('backup','local'),'Unknown mode')
            snapshot(tmp)
            name=dt.datetime.now(dt.timezone.utc).strftime('lw-%Y%m%dT%H%M%SZ-')+secrets.token_hex(4)+'.tar.age'
            file=STORE/name
            (STORE/'encrypted.tmp').unlink(missing_ok=True)
            encrypt(tmp,STORE/'encrypted.tmp')
            (STORE/'encrypted.tmp').replace(file)
            print('Encrypted:',name,flush=True)
            if mode=='local':
                return
        upload(file,tmp)

if __name__=='__main__':
    main()
