"""Container health probe; outputs no credentials or tenant data."""
import os
import psycopg2

def healthy():
    with psycopg2.connect(host=os.environ['POSTGRES_HOST'],port=os.environ['POSTGRES_PORT'],dbname=os.environ['POSTGRES_DB'],
                          user=os.environ['POSTGRES_USER'],password=os.environ['POSTGRES_PASSWORD'],connect_timeout=5,
                          options='-c statement_timeout=5000') as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT set_config('myapp.current_org_id',%s,true)",(os.environ['NTT_WORKER_ORG'],))
            cur.execute("SELECT 1 FROM ntt_worker_heartbeats WHERE org_id=%s AND worker_id=%s AND last_seen>clock_timestamp()-interval '120 seconds'",(os.environ['NTT_WORKER_ORG'],os.environ['NTT_WORKER_USER']))
            return bool(cur.fetchone())
if __name__=='__main__':
    try:ok=healthy()
    except Exception:ok=False
    raise SystemExit(0 if ok else 1)
