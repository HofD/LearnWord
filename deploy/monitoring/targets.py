"""Refresh private Docker IPs after application deployments. Retain last targets on failure."""
import json
import subprocess
import ipaddress
from pathlib import Path

def probe(target, url, module="healthy"):
    return {"targets": [url], "labels": {"target": target, "module": module}}

items = [
    probe("site", "https://learnword.online/", "site"),
    probe("gateway", "http://127.0.0.1:5000/health"),
    probe("learning_auth", "http://127.0.0.1:5000/api/learning/sessions/1", "protected"),
]
for name in ("identity", "webapi", "identityservice"):
    service = name if name == "identityservice" else "learnword." + name
    ip = subprocess.check_output(["docker", "inspect", "-f",
        '{{(index .NetworkSettings.Networks "learnword_default").IPAddress}}',
        "learnword-" + service + "-1"], timeout=5, text=True).strip()
    items.append(probe(name, f"http://{ipaddress.IPv4Address(ip)}:8080/health"))
dest = Path(__file__).parent / "targets/lw.json"
payload = json.dumps(items, indent=2)
if not dest.exists() or dest.read_text() != payload:
    tmp = dest.with_suffix(".tmp")
    tmp.write_text(payload)
    tmp.chmod(0o644)
    tmp.replace(dest)
