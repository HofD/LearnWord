#!/bin/bash
set -euo pipefail
cd /opt/lw-backup
test -x age && test -x rclone
test -s /etc/lw-backup/recipient
test "$(stat -c '%u:%a' /etc/lw-backup/s3.env)" = 0:600
install -d -m700 /var/lib/lw-backup
install -d -m755 /var/lib/lw-backup-metrics
systemd-analyze verify ./lw-backup.service ./lw-backup.timer
install -m644 lw-backup.service lw-backup.timer /etc/systemd/system/
systemctl daemon-reload
systemctl enable --now lw-backup.timer
systemctl list-timers lw-backup.timer
