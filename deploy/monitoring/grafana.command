#!/bin/bash
set -euo pipefail
server=root@72.56.124.85
options=(-o IdentitiesOnly=yes -o StrictHostKeyChecking=yes -o ExitOnForwardFailure=yes -o ServerAliveInterval=30 -i "$HOME/.ssh/lw_codex")
case "${1:-}" in
  --password)
    ssh "${options[@]}" "$server" 'cat /etc/lw-monitoring/admin' | tr -d '\n' | pbcopy
    echo "Пароль admin скопирован в буфер обмена."
    exit ;;
  --tunnel) exec ssh "${options[@]}" -N -L 127.0.0.1:13000:127.0.0.1:3000 "$server" ;;
esac
dir=$(mktemp -d)
trap 'ssh -S "$dir/control" -O exit "$server" >/dev/null 2>&1 || true; rmdir "$dir" || true' EXIT
ssh "${options[@]}" -M -S "$dir/control" -fN -L 127.0.0.1:13000:127.0.0.1:3000 "$server"
echo "Grafana — http://127.0.0.1:13000/d/lw-overview"
echo "Логин admin. Введите p для копирования пароля или Enter, чтобы пропустить."
read -r choice
if [[ "$choice" = p ]]; then
    ssh -S "$dir/control" "$server" 'cat /etc/lw-monitoring/admin' | tr -d '\n' | pbcopy
    echo "Вставьте пароль через ⌘V. После входа очистите буфер обмена."
fi
open 'http://127.0.0.1:13000/d/lw-overview'
echo "Оставьте окно открытым. Для отключения туннеля нажмите Enter."
read -r
