#!/usr/bin/env python3
"""Loopback-only LW aggregate metrics. No log contents are returned or persisted."""
import math
import os
import re
import subprocess
import threading
import time
from collections import Counter
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

GROUPS = 'other api register resend forgot confirm review learning coach'.split()
PHASES = 'BuildContext PrepareDiagnostics Provider ValidateOutput Revalidate Persist MapResponse'.split()
SERVICES = dict(gateway='gateway', identity='learnword.identity', webapi='learnword.webapi',
                identityservice='identityservice')
BUCKETS = (.01, .025, .05, .1, .25, .5, 1, 2, 5, 10, 15, 30, 60, 120)
TYPES = dict(lw_smtp_failures_total='counter', lw_http_requests_total='counter', lw_http_5xx_total='counter',
             lw_http_duration_seconds='histogram', lw_service_requests_total='counter',
             lw_service_duration_seconds='histogram', lw_coach_phase_seconds='histogram',
             lw_smtp_accepted_total='counter', lw_log_source_up='gauge',
             lw_log_truncations_total='counter', lw_log_poll_timestamp_seconds='gauge')
STATUS = re.compile(r'[1-5][0-9]{2}')
REQUEST = re.compile(r'Request timing Service=\S+ Method=\S+ Route=.+? Status=([1-5][0-9]{2}) DurationMs=(\d{1,10}) ')
PHASE = re.compile(r'Coach phase .*? Phase=(\w+) DurationMs=(\d{1,10}) ')
SMTP = re.compile(r'SMTP accepted Kind=(confirmation|reset)$')
HISTORY = 10800
LINES = 4000


class Metrics:
    def __init__(self):
        self.values = Counter(lw_smtp_failures_total=0, lw_http_5xx_total=0, lw_log_poll_timestamp_seconds=0)
        for group in GROUPS:
            for code in ('200','400','401','404','429','500','502','503','504'):
                self.values[f'lw_http_requests_total{{group="{group}",status="{code}"}}'] = 0
            self.observe('lw_http_duration_seconds', f'group="{group}"', None)
        for src in ['nginx', *SERVICES]:
            self.values[f'lw_log_source_up{{source="{src}"}}'] = 0
            self.values[f'lw_log_truncations_total{{source="{src}"}}'] = 0
            if src in ('gateway','identity','webapi'):
                self.observe('lw_service_duration_seconds', f'service="{src}"', None)
        for phase in PHASES:
            self.observe('lw_coach_phase_seconds', f'phase="{phase}"', None)
        for kind in ('reset','confirmation'):
            self.values[f'lw_smtp_accepted_total{{kind="{kind}"}}'] = 0

    def observe(self, name, label, seconds):
        valid = seconds is not None
        for le in BUCKETS:
            self.values[f'{name}_bucket{{{label},le="{le}"}}'] += int(valid and seconds <= le)
        self.values[f'{name}_bucket{{{label},le="+Inf"}}'] += int(valid)
        self.values[f'{name}_count{{{label}}}'] += int(valid)
        self.values[f'{name}_sum{{{label}}}'] += seconds or 0

    def edge(self, line, start):
        cols = line.split()
        if len(cols) < 6:
            return
        stamp, group, code, duration = cols[:4]
        if group not in GROUPS or not STATUS.fullmatch(code):
            return
        try:
            stamp, duration = float(stamp), float(duration)
        except ValueError:
            return
        if not (start <= stamp < math.inf and 0 <= duration < math.inf):
            return
        self.values[f'lw_http_requests_total{{group="{group}",status="{code}"}}'] += 1
        self.values['lw_http_5xx_total'] += int(code.startswith('5'))
        if code.startswith('2'):
            self.observe('lw_http_duration_seconds', f'group="{group}"', duration)

    def app(self, src, line):
        if src == 'identityservice':
            if line.strip().startswith(("Confirmation email delivery failed (", "Password reset email delivery failed (")):
                self.values["lw_smtp_failures_total"] += 1
            match = SMTP.fullmatch(line.strip())
            if match:
                self.values[f'lw_smtp_accepted_total{{kind="{match[1]}"}}'] += 1
            return
        if src == 'webapi':
            match = PHASE.match(line.lstrip())
            if match and match[1] in PHASES:
                self.observe('lw_coach_phase_seconds', f'phase="{match[1]}"', int(match[2])/1000)
                return
        match = REQUEST.match(line.lstrip())
        if match:
            self.values[f'lw_service_requests_total{{service="{src}",status="{match[1]}"}}'] += 1
            self.observe('lw_service_duration_seconds', f'service="{src}"', int(match[2])/1000)

    def render(self):
        lines = [f'# TYPE {key} {value}' for key, value in TYPES.items()]
        lines.extend(f'{key} {value}' for key, value in sorted(self.values.items()))
        return ('\n'.join(lines)+'\n').encode()


class Edge:
    """Follow the open file through rename; drain the previous inode before switching."""
    def __init__(self, path='/var/log/nginx/lw.log'):
        self.path = Path(path)
        self.stream = None
        self.start = time.time()-HISTORY

    def drain(self, metrics):
        f = self.stream
        size = os.fstat(f.fileno()).st_size
        if size < f.tell():
            f.seek(0)
        if size - f.tell() > 2**20:
            metrics.values['lw_log_truncations_total{source="nginx"}'] += 1
            f.seek(size - 2**20)
            f.readline(2048)
        while f.tell() < size:
            pos = f.tell()
            line = f.readline(2048)
            if not line.endswith(b'\n') and len(line)<2048:
                f.seek(pos)
                break
            metrics.edge(line.decode('ascii', errors='replace'), self.start)

    def poll(self, metrics):
        if self.stream is None:
            previous = Path(str(self.path)+'.1')
            if previous.exists() and previous.stat().st_mtime >= self.start:
                self.stream = previous.open('rb')
                self.drain(metrics)
                self.stream.close()
                self.stream = None
            self.stream = self.path.open('rb')
        self.drain(metrics)
        if not os.path.samestat(os.fstat(self.stream.fileno()), self.path.stat()):
            new = self.path.open('rb')
            self.drain(metrics)
            self.stream.close()
            self.stream = new
            self.drain(metrics)


class Containers:
    def __init__(self):
        self.since = dict.fromkeys(SERVICES, int(time.time())-HISTORY)

    def poll(self, metrics, src, cutoff):
        if self.since[src] >= cutoff:
            return
        cmd = ['docker','logs','--timestamps','--since',str(self.since[src]),'--until',str(cutoff),
               '--tail',str(LINES),'learnword-'+SERVICES[src]+'-1']
        # The Docker client emits stdout and stderr on separate streams.
        result = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                timeout=4, check=True)
        rows = result.stdout.splitlines()
        if len(rows) >= LINES:
            metrics.values[f'lw_log_truncations_total{{source="{src}"}}'] += 1
        for row in rows:
            if len(row) <= 4096:
                metrics.app(src, row.partition(b' ')[2].decode(errors='replace'))
        self.since[src] = cutoff


payload = b''


def collect():
    global payload
    metrics, edge, containers = Metrics(), Edge(), Containers()
    while True:
        cutoff = int(time.time())-2
        for src in ['nginx', *SERVICES]:
            try:
                if src == 'nginx':
                    edge.poll(metrics)
                else:
                    containers.poll(metrics, src, cutoff)
                up = 1
            except (OSError, subprocess.SubprocessError):
                up = 0
            metrics.values[f'lw_log_source_up{{source="{src}"}}'] = up
        metrics.values['lw_log_poll_timestamp_seconds'] = int(time.time())
        payload = metrics.render()
        time.sleep(10)


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        if self.path != '/metrics' or not payload:
            self.send_response(404 if self.path != '/metrics' else 503)
            self.end_headers()
            return
        data = payload
        self.send_response(200)
        self.send_header('Content-Type','text/plain; version=0.0.4; charset=utf-8')
        self.send_header('Content-Length',str(len(data)))
        self.end_headers()
        self.wfile.write(data)


if __name__ == '__main__':
    threading.Thread(target=collect, daemon=True).start()
    HTTPServer(('127.0.0.1',9105), Handler).serve_forever()
