"""Exporter failure signals must never disguise missing evidence as healthy."""
import importlib.util
import json
import threading
import urllib.error
import urllib.request
from pathlib import Path
import pytest


@pytest.fixture
def exporter(monkeypatch):
    path=Path('/opt/ntt-deploy/monitor.py')
    if not path.exists():path=Path(__file__).resolve().parents[3]/'deploy/oci/monitor.py'
    spec=importlib.util.spec_from_file_location('ntt_monitor_test',path)
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    monkeypatch.setenv('NTT_WORKER_USER','svc:test');monkeypatch.setenv('NTT_WORKER_ORG','test')
    return module


@pytest.mark.parametrize('stamp',[None,{},'invalid',float('nan'),float('inf'),-1,1100])
def test_invalid_or_future_backup_is_not_healthy(exporter,tmp_path,monkeypatch,stamp):
    monkeypatch.setattr(exporter.time,'time',lambda:1000)
    path=tmp_path/'backup.json';path.write_text(json.dumps({'completed_at_epoch':stamp}))
    assert exporter.backup_age(path)==float('inf')
    path.unlink();assert exporter.backup_age(path)==float('inf')


def test_fresh_backup_age(exporter,tmp_path,monkeypatch):
    monkeypatch.setattr(exporter.time,'time',lambda:1000)
    path=tmp_path/'backup.json';path.write_text('{"completed_at_epoch":900}')
    assert exporter.backup_age(path)==100


def test_exporter_reports_failure_instead_of_stale_healthy_cache(exporter,monkeypatch):
    healthy={'status':'healthy','worker':{'alive':True},'queue':[]}
    monkeypatch.setattr(exporter,'report',lambda *args:healthy)
    server=exporter.ThreadingHTTPServer(('127.0.0.1',0),exporter.Handler)
    thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
    url='http://127.0.0.1:'+str(server.server_port)
    try:
        with urllib.request.urlopen(url+'/metrics',timeout=3) as response:
            assert 'ntt_operations_worker_alive 1' in response.read().decode()
        exporter.checked=0
        def unavailable(*args):raise RuntimeError('private-database-credential')
        monkeypatch.setattr(exporter,'report',unavailable)
        for route in ('/metrics','/health'):
            with pytest.raises(urllib.error.HTTPError) as error:urllib.request.urlopen(url+route,timeout=3)
            assert error.value.code==503
            assert 'private-database-credential' not in error.value.read().decode()
    finally:
        server.shutdown();server.server_close();thread.join(timeout=3)
