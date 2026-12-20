"""Run in the LW Compose directory. Dry run unless --apply is supplied."""
import argparse
import json
import subprocess
import time
from pathlib import Path


def docker(*args):
    return subprocess.check_output(['docker', *args], text=True).strip()


def require(ok):
    if not ok:
        raise RuntimeError('LW release not ready. Image cleanup skipped.')


def ready(tag):
    ids = docker('compose', 'ps', '-a', '-q').split()
    require(len(ids) == 6)
    active = set()
    repos = set()
    for row in docker('inspect', '-f', '{{.Config.Image}} {{.Image}} {{.State.Status}} {{.State.ExitCode}} {{if .State.Health}}{{.State.Health.Status}}{{else}}none{{end}}', *ids).splitlines():
        ref, image, status, code, health = row.split()
        repo, version = ref.rsplit(':', 1)
        name = repo.split('/')[-1]
        require(docker('image', 'inspect', '-f', '{{.Id}}', ref) == image)
        if name == 'migrations':
            require(status == 'exited' and code == '0')
        else:
            require(status == 'running' and version == tag and health in ('none', 'healthy'))
        if name in ('gateway', 'webapp'):
            port, path = ('8080', '/health') if name == 'gateway' else ('80', '/')
            host = docker('compose', 'port', name, port)
            require(host.startswith('127.0.0.1:'))
            require(docker_http(host, path) == '200')
        repos.add(repo)
        active.add(ref)
    require(repos == {'learnword/'+n for n in ('gateway','webapp','learnword-identity','learnword-webapi','identityservice','migrations')})
    require(active == set(docker('compose','config','--images').split()))
    return active, repos


def docker_http(host, path):
    return subprocess.check_output(['curl','--noproxy','*','-sS','--max-time','5','-o','/dev/null',
                                    '-w','%{http_code}', 'http://'+host+path], text=True)


def cleanup(tag, apply):
    require(json.loads(Path('release.json').read_text())['image_tag'] == tag)
    # Inventory before readiness checks so later uploads are outside this run.
    refs = set(docker('image','ls','--format','{{.Repository}}:{{.Tag}}').split())
    for attempt in range(12):
        try:
            active, repos = ready(tag)
            break
        except (RuntimeError, subprocess.CalledProcessError):
            if attempt == 11:
                raise
            time.sleep(3)
    containers = docker('ps','-aq').split()
    require(containers)
    used = set(docker('inspect','-f','{{.Config.Image}}',*containers).split())
    stale = sorted(r for r in refs-active-used if r.rsplit(':',1)[0] in repos and '<none>' not in r)
    print('LW release verified, protected:', sorted(active), 'obsolete tags:', len(stale), flush=True)
    if apply and stale:
        require(ready(tag)[0] == active)
        docker('image','rm','--no-prune',*stale)
        print('Removed', len(stale), 'obsolete LW tags')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('tag')
    parser.add_argument('--apply',action='store_true')
    args = parser.parse_args()
    cleanup(args.tag, args.apply)
