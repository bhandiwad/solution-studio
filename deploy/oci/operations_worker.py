"""Durable NTT operations; separate from the existing Temporal worker."""
import os
import runpy
import sys

if __name__=='__main__':
    user=os.environ.get('NTT_WORKER_USER','').strip()
    org=os.environ.get('NTT_WORKER_ORG','').strip()
    if not user or not org:
        raise SystemExit('Provision NTT_WORKER_USER and NTT_WORKER_ORG before starting durable operations.')
    sys.argv=['run_ntt_worker','--user',user,'--org',org]
    runpy.run_path('/opt/ntt-scripts/run_ntt_worker.py',run_name='__main__')
