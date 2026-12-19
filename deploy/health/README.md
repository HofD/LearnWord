# LearnWord production health

The December 2026 upgrade used install.sh for the existing Nginx virtual host and rollout.sh for the original Compose deployment in /images/lw. Both are one-time scripts with preconditions. Use the normal deployment workflow for subsequent releases. The external Docker volume learnword_identity-keys must exist and be writable by UID 1654. On a fresh installation provision the volume before starting Identity. For a migration, preserve the existing key ring. Never print or copy it into source control.

## Check production

Run on the host. The Nginx safe log replaces the inherited combined access log for the LW virtual host. It stores epoch time, route group, HTTP status, elapsed and upstream seconds, and request ID. Existing Nginx logrotate rules cover lw.log. The sampler reads the current and previous log every minute, includes host CPU, available memory, disk space and load, and writes JSON to the journal. Retention follows host journald settings. No external notifications are configured.

```sh
cd /images/lw
docker compose ps
systemctl is-active lw-sample.timer
journalctl -u lw-sample.service --since '1 hour ago' -o cat | grep '^{'
docker logs --since 24h learnword-gateway-1 2>&1 | grep 'Request timing'
docker logs --since 24h learnword-learnword.webapi-1 2>&1 | grep 'Coach phase'
docker logs --since 24h learnword-identityservice-1 2>&1 | grep 'SMTP accepted' | sort | uniq -c
```

Compare p95 only with sufficient requests. Minute percentiles cannot be averaged into a daily percentile. SMTP counts cover calls that completed successfully, not inbox delivery. HTTP 429 can originate at Nginx or Identity. The edge shares a 2/minute per-IP budget with five excess requests allowed immediately across POST register, conformation/send and password/forgot. Reassess if legitimate users share a NAT. The second limit covers register and resend per normalized email across IPs.

## Rollback for the December release

Verify the prior images still exist and confirm there have been no intervening deployments. Keep the key volume mounted and retain the working SMTP host. Change LW_IMAGE_TAG in /images/lw/.env back to 20261107044104 and run the following. The migration image was pinned to the original release on this host. A subsequent full release replaces the Compose file.

```sh
cd /images/lw
docker compose config --images
docker compose up -d --no-deps --pull never learnword.webapi learnword.identity identityservice gateway webapp
```

For an independent Nginx rollback, restore /var/backups/lw-health/site to /etc/nginx/sites-available/learnword.online.conf, move /etc/nginx/conf.d/lw.conf out of conf.d, run nginx -t before systemctl reload nginx, then disable the sampler with systemctl disable --now lw-sample.timer. The original environment and Compose file are root-only backups in /var/backups/lw-health. Restoring the old environment verbatim also restores the expired SMTP endpoint.

## Restore health20261219 on the existing host

Use the backend commit containing this release record and frontend commit
`95cb4b8c2c05e5b41dc6de2eb5f1e358be99e571` in sibling LearnWord and LearnWordWebApp directories.
The local release archive is in LearnWord/deploy/dist/health20261219, excluded from Git.
It contains five linux/amd64 service images and the previous migration image. The SHA256 file identifies the original archive only.
If it is unavailable, rebuild the application images from the two checkouts using
`LW_IMAGE_TAG=health20261219 docker compose -f deploy/docker-compose.build.yml build learnword.webapi learnword.identity identityservice gateway webapp`
and transfer them with docker save/load. Rebuilds can differ as base images change.

Keep the current /images/lw/.env, external key volume, database, Nginx virtual host and TLS files. The pre-upgrade env backup has an obsolete SMTP setting. Confirm database schema compatibility before reverting a later deployment. Keep a copy of the current Compose file before replacing it. Transfer images.tar.gz, images.sha256, deploy/docker-compose.prod.yml and deploy/health/release.yml to a private staging directory on the server. Run there as root with the original archive.

```bash
set -euo pipefail
sha256sum -c images.sha256
docker load -i images.tar.gz
docker volume inspect learnword_identity-keys >/dev/null
test -s /images/lw/.env
export LW_IMAGE_TAG=health20261219
docker compose --env-file /images/lw/.env -f docker-compose.prod.yml -f release.yml config --images
docker compose --env-file /images/lw/.env -f docker-compose.prod.yml -f release.yml up -d --no-deps --pull never learnword.webapi learnword.identity identityservice gateway webapp
curl --retry 8 --retry-connrefused -fsS http://127.0.0.1:5000/health
curl -fsS --resolve learnword.online:443:127.0.0.1 -o /dev/null https://learnword.online/
systemctl is-active lw-sample.timer
```

The Compose project name is learnword. Keep both Compose files together for subsequent commands if using this overlay. For persistent recovery align /images/lw/.env (LW_IMAGE_TAG=health20261219, LW_SMTP_HOST=mail.hosting.reg.ru) and use these files in /images/lw as docker-compose.yml and docker-compose.override.yml. Remove the release override before a later deployment. Do not run the one-time rollout again.

A full host loss also requires separately secured backups of the database, environment secrets, Identity key ring and host configuration. Neither Git nor the image archive includes those backups.
