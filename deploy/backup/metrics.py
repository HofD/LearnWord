"""Write only aggregate operational signals for node_exporter."""
from pathlib import Path
import json
import os

dest = Path('/var/lib/lw-backup-metrics')
last = Path('/var/lib/lw-backup/last.json')
info = json.loads(last.read_text()) if last.exists() else {}
values = {
    'lw_backup_last_success_timestamp_seconds': int(info.get('utc', 0)),
    'lw_backup_size_bytes': int(info.get('size', 0)),
    'lw_backup_last_run_success': int(os.environ.get('SERVICE_RESULT') == 'success'),
}
tmp = dest / 'backup.tmp'
tmp.write_text(''.join(f'# TYPE {k} gauge\n{k} {v}\n' for k,v in values.items()))
tmp.chmod(0o644)
tmp.replace(dest / 'backup.prom')
