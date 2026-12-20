import os
from pathlib import Path
dest=Path('/var/lib/lw-backup-metrics')
stamp=Path('/var/lib/lw-backup/configuration/success')
timestamp=int(stamp.read_text()) if stamp.exists() else 0
ok=int(os.environ.get('SERVICE_RESULT')=='success')
p=dest/'config.tmp'
p.write_text(f'lw_config_backup_last_check_seconds {timestamp}\nlw_config_backup_success {ok}\n')
p.chmod(0o644)
p.replace(dest/'config.prom')
