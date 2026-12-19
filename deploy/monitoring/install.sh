#!/bin/bash
set -euo pipefail
cd /opt/lw-monitoring
install -d -m 700 /etc/lw-monitoring
if [[ ! -f /etc/lw-monitoring/admin ]]; then
    (umask 077; openssl rand -hex 20 > /etc/lw-monitoring/admin)
fi
chown 472:472 /etc/lw-monitoring/admin
chmod 400 /etc/lw-monitoring/admin
mkdir -p targets
python3 targets.py
docker compose config --quiet
docker compose run --no-deps --rm --entrypoint /bin/promtool prometheus check config /etc/prometheus/prometheus.yml
cat >/etc/systemd/system/lw-exporter.service <<'UNIT'
[Unit]
Description=LearnWord aggregate log exporter
After=docker.service
Wants=docker.service
[Service]
WorkingDirectory=/opt/lw-monitoring
ExecStart=/usr/bin/python3 -B exporter/exporter.py
Restart=always
RestartSec=5
NoNewPrivileges=yes
ProtectSystem=strict
ProtectHome=yes
PrivateTmp=yes
MemoryMax=192M
[Install]
WantedBy=multi-user.target
UNIT
cat >/etc/systemd/system/lw-targets.service <<'UNIT'
[Unit]
Description=Refresh LearnWord health probe addresses
After=docker.service
[Service]
Type=oneshot
ExecStart=/usr/bin/python3 -B /opt/lw-monitoring/targets.py
ProtectSystem=strict
ReadWritePaths=/opt/lw-monitoring/targets
ProtectHome=yes
NoNewPrivileges=yes
UNIT
cat >/etc/systemd/system/lw-targets.timer <<'UNIT'
[Unit]
Description=Discover LW service addresses every minute
[Timer]
OnBootSec=30s
OnUnitActiveSec=1min
AccuracySec=3s
[Install]
WantedBy=timers.target
UNIT
systemctl daemon-reload
systemctl enable --now lw-targets.timer lw-exporter.service
systemctl start lw-targets.service
docker compose up -d --pull never
