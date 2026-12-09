"""Loopback-published Prometheus exporter. Use the provisioned operations identity."""
import json,logging,math,os,time
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from threading import Lock
from pathlib import Path
from services.ntt.monitoring import report,metrics
lock=Lock();cached=None;checked=0
def backup_age(path=Path('/monitor/backup-status.json')):
    try:
        completed=float(json.loads(path.read_text())['completed_at_epoch'])
        now=time.time()
        if not math.isfinite(completed) or completed<=0 or completed>now+60:
            return float('inf')
        return max(0,now-completed)
    except (OSError,ValueError,KeyError,TypeError):
        return float('inf')


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        global cached,checked
        if self.path not in ('/metrics','/health'):
            self.send_error(404);return
        try:
            with lock:
                if time.monotonic()-checked>15 or cached is None:
                    cached=report(os.environ['NTT_WORKER_USER'],os.environ['NTT_WORKER_ORG']);checked=time.monotonic()
                value=cached
            age=backup_age()
            disk=os.statvfs('/monitor') if Path('/monitor').exists() else os.statvfs('/')
            free=disk.f_bavail*disk.f_frsize
            payload=(metrics(value)+f'ntt_backup_age_seconds {age if age!=float("inf") else "+Inf"}\nntt_disk_available_bytes {free}\n') if self.path=='/metrics' else json.dumps({'status':value['status'],'backup_current':age<93600})
            self.send_response(200 if self.path=='/metrics' or value['status']=='healthy' else 503)
            self.send_header('Content-Type','text/plain; version=0.0.4' if self.path=='/metrics' else 'application/json')
            self.end_headers();self.wfile.write(payload.encode())
        except Exception:
            # Never return stale healthy metrics after a failed database read.
            logging.error('NTT monitoring collection failed')
            self.send_error(503,'Monitoring unavailable')
    def log_message(self,*args):pass
if __name__=='__main__':ThreadingHTTPServer(('0.0.0.0',9187),Handler).serve_forever()
