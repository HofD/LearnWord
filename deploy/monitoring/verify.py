"""Read-only acceptance on the monitoring host. No credentials in arguments or output."""
import base64
import json
import urllib.request as web
import urllib.parse as parse
import urllib.error
from pathlib import Path

secret = Path("/etc/lw-monitoring/admin").read_text().strip()
auth = 'Basic ' + base64.b64encode(('admin:' + secret).encode()).decode()
def grafana(path):
    req = web.Request("http://127.0.0.1:3000/api/" + path, headers={"Authorization": auth})
    with web.urlopen(req,timeout=8) as r:
        return json.load(r)

def query(expr):
    path = "datasources/proxy/uid/lw-prometheus/api/v1/query?" + parse.urlencode({"query": expr})
    data = grafana(path)
    assert data["status"] == "success", expr
    return data["data"]["result"]

print(grafana("health"))
print("login",grafana("user")["login"])
print("datasource",grafana("datasources/uid/lw-prometheus/health")["status"])
for expr in ['up','probe_success','lw_log_source_up','node_filesystem_avail_bytes{mountpoint="/"}','ALERTS']:
    print(expr,[(next((item['metric'][k] for k in ('alertname','target','source','instance') if k in item['metric']), '?'),item['value'][1]) for item in query(expr)])
for uid in ['lw-overview','lw-api','lw-learning','lw-accounts','lw-coach']:
    dashboard = grafana("dashboards/uid/" + uid)["dashboard"]
    n = 0
    for panel in dashboard["panels"]:
        for target in panel.get("targets",[]):
            try:
                query(target["expr"])
                n += 1
            except urllib.error.HTTPError as err:
                print("Error",uid,panel["title"],err.code)
                raise
    print(uid, dashboard['title'], n, 'queries OK')
for expr,expected in [('up',9),('probe_success',6),('lw_log_source_up',5)]:
    values=query(expr)
    assert len(values) == expected and all(row['value'][1]=='1' for row in values),expr
