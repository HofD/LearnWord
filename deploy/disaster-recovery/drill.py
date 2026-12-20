#!/usr/bin/env python3
"""Local app recovery drill, never selects a production database."""
import hashlib, io, os, re, secrets, sys, tarfile, time
from pathlib import Path
import subprocess as sp

here=Path(__file__).resolve().parent
if len(sys.argv)!=2:
    sys.exit('Usage: drill.py STAGING_DIRECTORY | down')
stage=Path(sys.argv[1]).resolve()
os.chdir(here)
def check(value,msg):
    if not value: raise RuntimeError(msg)

def run(args,data=None):
    r=sp.run(args,input=data,stdout=sp.PIPE,stderr=sp.PIPE,timeout=150)
    if r.returncode:
        if args[1]=='compose':print(r.stderr.decode()[-600:])
        raise RuntimeError('Failed '+str(args[:4]))
    return r.stdout

check(not os.getenv('DOCKER_HOST') and run(['docker','context','inspect','--format','{{.Endpoints.docker.Host}}']).startswith(b'unix://'),'Require local Docker')
os.environ.update(DR_JWT=secrets.token_hex(32),DR_DB=secrets.token_hex(20))
compose=['docker','compose','--env-file','/dev/null','-p','lw-dr3','-f','compose.yml']
if sys.argv[1]=='down':
    ids=run(compose+['ps','-aq']).decode().split()
    for cid in ids:
        image=run(['docker','inspect','-f','{{.Config.Image}}',cid]).decode().strip()
        check(image.startswith(('lw-dr3/','postgres@sha256:','axllent/mailpit:','nginx:')), 'Unexpected drill container')
    run(compose+['down','-v'])
    sys.exit()
def archive(part):
    path=stage/(part+'.tar.age')
    raw=path.read_bytes()
    check(hashlib.sha256(raw).hexdigest()==Path(str(path)+'.sha256').read_text().split()[0], 'Checksum mismatch')
    key=Path.home()/'.ssh/lw_backup.agekey'
    dec=run(['docker','run','--rm','--network','none','--read-only','--user','0:0','--cap-drop=ALL',
             '--security-opt=no-new-privileges','--pull=never','-v',str(key)+':/private-key:ro','-i',
             'lw-restore-age:1','age','-d','-i','/private-key'],raw)
    return tarfile.open(fileobj=io.BytesIO(dec),mode='r:*')

def up(*services):
    run(compose+['up','-d','--pull','never','--no-deps',*services])

def start():
    up('postgres','mailpit')
    check(run(['docker','network','inspect','lw-dr3_default','-f','{{.Internal}}']).strip()==b'true','Network not internal')
    db=['docker','exec','-i','lw-dr3-postgres-1']
    for _ in range(50):
        if sp.run(db+['sh','-c','test "$(cat /proc/1/comm)" = postgres && pg_isready -q -U postgres -d lw_verify'],capture_output=True).returncode==0: break
        time.sleep(1)
    else: raise RuntimeError("DB readiness timeout")
    with archive('db') as tar:
        run(db+['pg_restore','-U','postgres','-d','lw_verify','--single-transaction','--exit-on-error','--no-owner','--no-acl'],tar.extractfile('lw.dump').read())
        inventory=tar.extractfile('inventory.txt').read()
    sql=db+['psql','-U','postgres','-d','lw_verify','-XqAt','-v','ON_ERROR_STOP=1']
    actual=run(sql,(here.parent/'backup/inventory.sql').read_bytes())
    check(actual==inventory and actual,'Mismatch')
    print('Verified all tables:',len(actual.splitlines()),'rows:',sum(int(r.split(b'|')[1]) for r in actual.splitlines()),flush=True)
    counts=run(sql,b"SELECT count(*) FROM pg_index WHERE NOT indisvalid; SELECT count(*) FROM pg_constraint WHERE NOT convalidated;").splitlines()
    check(counts==[b'0',b'0'],'Invalid restored schema')
    up('identityservice','learnword.webapi','learnword.identity')
    identity=['docker','exec','-i','lw-dr3-identityservice-1']
    n=0
    with archive('identity') as tar:
        for m in tar:
            if not m.isfile():continue
            name=Path(m.name).name
            check(re.fullmatch(r'key-[0-9a-fA-F-]+\.xml',name),'Unexpected key')
            file='/home/app/.aspnet/DataProtection-Keys/'+name
            data=tar.extractfile(m).read()
            run(identity+['sh','-ec','umask 077; cat > "$1"','sh',file],data)
            check(run(identity+['cat',file])==data,'Key mismatch')
            n+=1
    check(n,'Missing keyring')
    print('Verified Identity keys:',n,flush=True)
    run(identity+['touch','/tmp/ready'])
    up('gateway','webapp')
    up('relay')
    for path in ['15100/health','18025/','18080/']:
        for _ in range(45):
            result=sp.run(['curl','--noproxy','*','--max-time','2','-fs','-o','/dev/null','http://127.0.0.1:'+path])
            if not result.returncode: break
            time.sleep(1)
        else: raise RuntimeError('Readiness failed: '+path)
    print('Started. Use drill.py down after QA.')

check(not run(compose+['ps','-aq']).strip(),'drill already exists')
try: start()
except BaseException:
    run(compose+['down','-v'])
    raise
