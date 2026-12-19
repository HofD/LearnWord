#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
site=/etc/nginx/sites-available/learnword.online.conf
backup=/var/backups/lw-health
test ! -e "$backup/site"
test ! -e /etc/nginx/conf.d/lw.conf
install -d -m 700 "$backup"
cp -p "$site" "$backup/site"
rollback() {
    cp -p "$backup/site" "$site"
    mv /etc/nginx/conf.d/lw.conf "$backup/rejected.conf"
    nginx -t && systemctl reload nginx
}
install -m644 lw.conf /etc/nginx/conf.d/lw.conf
trap rollback ERR
grep -q 'location /api {' "$site"
sed -i '/server_name .*learnword.online/a\    access_log /var/log/nginx/lw.log lw_safe;
 /location \/api {/a\        limit_req zone=lw_mail burst=5 nodelay;\n        limit_req_status 429;' "$site"
nginx -t
systemctl reload nginx
trap - ERR
install -m755 lw-sample /usr/local/sbin/lw-sample
cat >/etc/systemd/system/lw-sample.service <<'UNIT'
[Unit]
Description=LearnWord resource and HTTP counters
[Service]
Type=oneshot
ExecStart=/usr/local/sbin/lw-sample
NoNewPrivileges=yes
ProtectSystem=full
ProtectHome=yes
UNIT
cat >/etc/systemd/system/lw-sample.timer <<'UNIT'
[Unit]
Description=Sample LearnWord every minute
[Timer]
OnBootSec=1min
OnUnitActiveSec=1min
AccuracySec=2s
[Install]
WantedBy=timers.target
UNIT
systemctl daemon-reload
systemctl enable --now lw-sample.timer
systemctl start lw-sample.service
