"""Verify an encrypted configuration set offline without writing plaintext."""
import hashlib, io, json, subprocess, sys, tarfile
from pathlib import Path

stage = Path(sys.argv[1])
key = Path.home()/'.ssh/lw_backup.agekey'
docker = ['docker','run','--rm','--pull=never','--network=none','--read-only',
          '--cap-drop=ALL','--security-opt=no-new-privileges','-i']
def require(ok):
    if not ok:
        raise ValueError('Recovery set mismatch')

require(not __import__('os').getenv('DOCKER_HOST'))
require(subprocess.check_output(['docker','context','inspect','--format','{{.Endpoints.docker.Host}}']).startswith(b'unix:'))
def unpack(group, ref=None):
    path = stage/(group+'.tar.age')
    data = path.read_bytes()
    sha = hashlib.sha256(data).hexdigest()
    require(sha == Path(str(path)+'.sha256').read_text().split()[0])
    if ref:
        require(sha == ref['sha256'] and len(data) == ref['bytes'])
    raw = subprocess.check_output(docker+['-v',str(key)+':/private-key:ro',
        'lw-restore-age:1','age','-d','-i','/private-key'],input=data)
    with tarfile.open(fileobj=io.BytesIO(raw),mode='r:*') as archive:
        return {m.name:archive.extractfile(m).read() for m in archive if m.isfile()}

refs = json.loads(unpack('manifests')['manifest.json'])
for group in ('identity','releases','infrastructure','monitoring'):
    files = unpack(group, refs[group])
    if group == 'releases':
        release = json.loads(files['release.json'])
        for name, repo in [('backend','../..'),('frontend','../../../LearnWordWebApp')]:
            subprocess.run(['git','-C',repo,'cat-file','-e',release[name]+'^{commit}'],check=True)
            print(name,release[name])
    elif group == 'infrastructure':
        for name in ('images/lw/.env','images/lw/docker-compose.yml','etc/nginx/nginx.conf'):
            require(files[name])
    elif group == 'monitoring':
        subprocess.run(docker+['python:3.11-slim','python','-c',"""
import sqlite3,sys
db=sqlite3.connect(':memory:')
db.deserialize(sys.stdin.buffer.read())
assert db.execute('pragma integrity_check').fetchone()==('ok',)
"""],input=files['grafana.db'],check=True)
    require(files)
    print(group,'OK')
dashboards = {json.loads(data)['uid'] for path,data in files.items()
              if path.startswith('opt/lw-monitoring/dashboards/') and path.endswith('.json')}
require({'lw-overview','lw-api','lw-learning','lw-accounts','lw-coach'} <= dashboards)
print('Provisioned dashboards',len(dashboards))
