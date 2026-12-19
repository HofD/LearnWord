#!/bin/bash
# One-time upgrade of the 20261107044104 installation. No migrations.
set -euo pipefail
cd /images/lw
backup=/var/backups/lw-health
services=(learnword.webapi learnword.identity identityservice gateway webapp)
test ! -e "$backup/docker-compose.yml"
grep -qx 'LW_IMAGE_TAG=20261107044104' .env
grep -qx 'LW_SMTP_HOST=mail.learnword.online' .env
test "$(docker compose config --images | grep -c ':20261107044104$')" = 6
install -d -m700 "$backup"
cp -p docker-compose.yml "$backup/"
install -m600 .env "$backup/env"
# Keep key material on this host. Do not overwrite an existing volume.
! docker volume inspect learnword_identity-keys >/dev/null 2>&1 || exit 1
docker volume create learnword_identity-keys >/dev/null
keys=$(docker volume inspect -f '{{.Mountpoint}}' learnword_identity-keys)
docker cp -a learnword-identityservice-1:/home/app/.aspnet/DataProtection-Keys/. "$keys/"
test -n "$(find "$keys" -name '*.xml' -print -quit)"
chown -R 1654:1654 "$keys"
chmod 700 "$keys"
chmod 600 "$keys"/*.xml
rollback() {
    cp -p "$backup/docker-compose.yml" docker-compose.yml
    cp -p "$backup/env" .env
    # Keep original signing keys available to the previous version too.
    add_volume
    docker compose up -d --no-deps --pull never "${services[@]}"
}
add_volume() {
    sed -i '/^    hostname: identity$/a\    volumes:\n      - identity-keys:/home/app/.aspnet/DataProtection-Keys' docker-compose.yml
    printf '\nvolumes:\n  identity-keys:\n    name: learnword_identity-keys\n    external: true\n' >>docker-compose.yml
}
trap rollback ERR
add_volume
sed -i 's/^LW_SMTP_HOST=.*/LW_SMTP_HOST=mail.hosting.reg.ru/;s/^LW_IMAGE_TAG=.*/LW_IMAGE_TAG=health20261219/' .env
# Retain existing migrator for this release only.
sed -i '/\/migrations:/s/:\${LW_IMAGE_TAG.*$/:20261107044104/' docker-compose.yml
docker compose config --quiet
images=$(docker compose config --images)
echo "$images"
test "$(grep -c ':health20261219$' <<<"$images")" = 5
grep -qx 'learnword/migrations:20261107044104' <<<"$images"
docker compose up -d --no-deps --pull never "${services[@]}"
ready() {
    local path=$1 expected=$2
    for attempt in {1..20}; do
        status=$(curl --max-time 4 -s -o /dev/null -w '%{http_code}' --resolve learnword.online:443:127.0.0.1 "https://learnword.online$path") || status=0
        if [[ $status = "$expected" ]]; then echo "$path $status"; return 0; fi
        sleep 2
    done
    return 1
}
ready / 200
ready /api/learning/sessions/1 401
ready /api/account/confirm 400
docker exec learnword-identityservice-1 sh -ec 'test -r "$(find "$HOME/.aspnet/DataProtection-Keys" -name "*.xml" | head -1)"'
