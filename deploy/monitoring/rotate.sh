#!/bin/bash
# Apply only to the original health20261219 deployment; future deployments use production compose.
set -euo pipefail
cd /images/lw
umask 077
backup=$(mktemp -d /var/backups/lw-monitoring.XXXXXXXX)
echo "$backup"
cp -p docker-compose.yml "$backup/"
all=(learnword.webapi learnword.identity identityservice gateway webapp)
docker compose config --quiet
for s in "${all[@]}"; do
    c=learnword-$s-1
    tag=$(docker inspect -f '{{.Config.Image}}' "$c")
    test "${tag##*:}" = health20261219
    test "$(docker image inspect -f '{{.Id}}' "$tag")" = "$(docker inspect -f '{{.Image}}' "$c")"
    docker logs --timestamps "$c" 2>&1 | gzip > "$backup/$s.log.gz"
done
docker volume inspect learnword_identity-keys >/dev/null
changed=()
rollback(){
    trap - ERR
    cp -p "$backup/docker-compose.yml" docker-compose.yml
    if (( ${#changed[@]} )); then
        docker compose up -d --pull never --no-deps "${changed[@]}"
    fi
    echo "rolled back"
}
trap rollback ERR
python3 - <<'PY'
from pathlib import Path
p=Path("docker-compose.yml")
s=p.read_text()
assert 'logging:' not in s and s.count('    restart: unless-stopped') == 5
s=s.replace("    restart: unless-stopped",'''    restart: unless-stopped
    logging:
      driver: json-file
      options: {max-size: "10m", max-file: "3"}''')
p.write_text(s)
PY
docker compose config --quiet
ready(){
    local url=$1 code=$2
    for attempt in {1..20};do
        if [[ $(curl --max-time 4 -so /dev/null -w '%{http_code}' "$url") = "$code" ]];then return 0;fi
        sleep 1
    done
    return 1
}
for s in "${all[@]}";do
    changed+=("$s")
    docker compose up -d --pull never --no-deps "$s"
    c=learnword-$s-1
    case "$s" in
        gateway) url=http://127.0.0.1:5000/health ;;
        webapp) url=http://127.0.0.1:8080/ ;;
        *) ip=$(docker inspect -f '{{(index .NetworkSettings.Networks "learnword_default").IPAddress}}' "$c")
           url=http://$ip:8080/health ;;
    esac
    ready "$url" 200
    docker inspect -f '{{.Name}} {{json .HostConfig.LogConfig}}' "$c"
done
ready https://learnword.online/ 200
ready https://learnword.online/api/learning/sessions/1 401
ready https://learnword.online/api/account/confirm 400
docker exec learnword-identityservice-1 sh -ec 'test -r "$(find "$HOME/.aspnet/DataProtection-Keys" -name "*.xml" | head -1)"'
trap - ERR
systemctl start lw-targets.service
echo "LW OK"
