#!/bin/bash
set -euo pipefail
cd /opt/lw-backup
test -s /images/lw/release.json
test -s /var/lib/lw-backup/last.json
test -s /etc/lw-backup/recipient
systemd-analyze verify ./lw-backup.timer ./lw-config-backup.{service,timer}
install -m644 lw-config-backup.service lw-config-backup.timer lw-backup.timer /etc/systemd/system/
systemctl daemon-reload
systemctl restart lw-backup.timer
systemctl enable --now lw-config-backup.timer
systemctl start lw-config-backup.service
systemctl list-timers lw-backup.timer lw-config-backup.timer
