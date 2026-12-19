#!/usr/bin/env python3
"""Restore the latest verified S3 object on the local Mac. No connection to any external database."""
import hashlib
import io
import json
from pathlib import Path
import os
import secrets
import subprocess as sp
import sys
import tarfile
import time

base=Path(__file__).resolve().parent
key=Path.home()/'.ssh/lw_backup.agekey'
ssh=['ssh','-o','BatchMode=yes','-o','IdentitiesOnly=yes','-o','StrictHostKeyChecking=yes',
     '-i',str(Path.home()/'.ssh/lw_codex'),'root@72.56.124.85']
pg_image='postgres@sha256:13549a9e842d6c688c77087e518976f54fa998fb961eeb642e9f86ff0af27caa'
container='lw-isolated-'+secrets.token_hex(6)

def require(test,message):
    if not test:
        raise RuntimeError(message)

def run(cmd,data=None,timeout=120):
    result=sp.run(cmd,input=data,capture_output=True,timeout=timeout)
    require(result.returncode==0,'Step failed: '+cmd[0]+' '+cmd[1]+' code '+str(result.returncode))
    return result.stdout

def main():
    start=time.monotonic()
    require(key.is_file() and not key.stat().st_mode & 0o077,'Expected private local age key, chmod 600')
    require(not os.environ.get('DOCKER_HOST') or os.environ['DOCKER_HOST'].startswith('unix://'),'Remote Docker not allowed')
    require(run(['docker','context','inspect','--format','{{.Endpoints.docker.Host}}']).strip().startswith(b'unix://'),
            'Only local Docker is allowed')
    if len(sys.argv)==2:
        file=Path(sys.argv[1])
        encrypted=file.read_bytes()
        expected=Path(str(file)+'.sha256').read_text().split()[0]
        name=file.name
    else:
        require(len(sys.argv)==1,'Expected a local encrypted archive or no arguments')
        info=json.loads(run(ssh+['cat /var/lib/lw-backup/last.json']))
        expected,name=info['sha256'],info['name']
        encrypted=run(ssh+['python3 /opt/lw-backup/backup.py fetch'],timeout=360)
    require(hashlib.sha256(encrypted).hexdigest()==expected,'Archive checksum mismatch')
    print('SHA-256 verified',name,flush=True)
    plain=run(['docker','run','--rm','--network','none','--read-only','--user','0:0',
               '--cap-drop=ALL','--security-opt=no-new-privileges','--pull=never',
               '-v',str(key)+':/private-key:ro','-i','lw-restore-age:1','age','-d','-i','/private-key'],encrypted)
    with tarfile.open(fileobj=io.BytesIO(plain),mode='r:') as tar:
        dump=tar.extractfile('lw.dump').read()
        inventory=tar.extractfile('inventory.txt').read()
    print('Decrypted in memory, starting isolated PostgreSQL 16',flush=True)
    run(['docker','run','--name',container,'--rm','-d','--network','none','--pull=never',
         '--memory=768m','--cpus=1','--log-driver=none','--tmpfs','/var/lib/postgresql/data:rw,size=384m',
         '-e','POSTGRES_HOST_AUTH_METHOD=trust','-e','POSTGRES_DB=lw_verify',
         '-e','POSTGRES_INITDB_ARGS=--encoding=UTF8 --locale=en_US.UTF-8',pg_image,
         'postgres','-c','listen_addresses='])
    try:
        cfg=json.loads(run(['docker','inspect',container]))[0]
        require(cfg['HostConfig']['NetworkMode']=='none' and not cfg['HostConfig']['PortBindings']
                and '/var/lib/postgresql/data' in cfg['HostConfig']['Tmpfs'],'Isolation check failed')
        db=['docker','exec','-i',container]
        psql=db+['psql','-U','postgres','-d','lw_verify','-XqAt','-v','ON_ERROR_STOP=1']
        for _ in range(60):
            if sp.run(db+['sh','-c','test "$(cat /proc/1/comm)" = postgres && pg_isready -q -U postgres -d lw_verify'],
                      capture_output=True).returncode==0:
                break
            time.sleep(1)
        else:
            raise RuntimeError('Isolated PostgreSQL did not start')
        run(db+['pg_restore','--exit-on-error','--single-transaction','--no-owner','--no-acl',
                '-U','postgres','-d','lw_verify'],dump)
        actual=run(psql,(base/'inventory.sql').read_bytes())
        require(actual==inventory and len(inventory)>0,'Restored tables differ from snapshot')
        rows=[r.split('|') for r in actual.decode().splitlines()]
        checks=run(psql,b"""SELECT count(*) FROM pg_index WHERE NOT indisvalid;
SELECT count(*) FROM pg_constraint WHERE NOT convalidated;
SELECT count(*) FROM pg_constraint WHERE contype='f';""").decode().splitlines()
        require(checks[:2]==['0','0'],'Invalid constraints or indexes')
        print('Verified tables, counts and row digests:',len(rows),'rows:',sum(int(r[1]) for r in rows))
        print('Foreign keys:',checks[2], 'invalid indexes:',checks[0], 'unvalidated constraints:',checks[1])
        print('Total elapsed seconds:',round(time.monotonic()-start,1))
    finally:
        run(['docker','rm','-f',container])
        print('Disposable database removed')

if __name__=='__main__':
    main()
