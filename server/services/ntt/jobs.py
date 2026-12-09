"""Transactional work queue with bounded retries, leases and fenced completion."""
import uuid
from services.platform import workspaces as w, versions

KINDS = {'connector_sync','context_parse','rfp_analysis','rfp_parse','cpq_delivery','review_dispatch'}
REMEDIES = {
 'connector_sync':'Integration owner: verify the connection and mapping. A changed connection needs a new sync.',
 'context_parse':'Document owner: check the file. Retry extraction or upload a corrected version.',
 'rfp_parse':'RFP owner: check the document format and retry extraction.',
 'rfp_analysis':'RFP owner: check the model connection, then resume analysis.',
 'cpq_delivery':'Commercial owner: inspect the release and CPQ reconciliation. Retry preserves the quote key.',
 'review_dispatch':'Workflow owner: check Temporal connectivity, then retry dispatch.',
}
TABLES = {
 'ntt_jobs': '''CREATE TABLE IF NOT EXISTS ntt_jobs (
 id uuid NOT NULL, org_id varchar(255) NOT NULL, workspace_id uuid NOT NULL,
 kind text NOT NULL CHECK(kind IN ('connector_sync','context_parse','rfp_analysis','rfp_parse','cpq_delivery','review_dispatch')),
 operation_key text NOT NULL, actor text NOT NULL, role text NOT NULL, payload jsonb NOT NULL,
 status text NOT NULL DEFAULT 'queued' CHECK(status IN ('queued','running','retry','succeeded','dead','cancelled')),
 attempts integer NOT NULL DEFAULT 0 CHECK(attempts>=0), max_attempts integer NOT NULL DEFAULT 5 CHECK(max_attempts BETWEEN 1 AND 10),
 claim_id uuid, lease_until timestamptz, available_at timestamptz NOT NULL DEFAULT clock_timestamp(),
 result jsonb NOT NULL DEFAULT '{}', error_code text, created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
 updated_at timestamptz NOT NULL DEFAULT clock_timestamp(),
 PRIMARY KEY(org_id,workspace_id,id), UNIQUE(org_id,workspace_id,kind,operation_key),
 FOREIGN KEY(org_id,workspace_id) REFERENCES platform_workspaces(org_id,id));
 CREATE INDEX IF NOT EXISTS ntt_jobs_active ON ntt_jobs(org_id,workspace_id,status) WHERE status IN ('queued','retry','running','dead');
 CREATE INDEX IF NOT EXISTS ntt_jobs_due ON ntt_jobs(org_id,workspace_id,available_at) WHERE status IN ('queued','retry','running');''',
 'ntt_job_events': '''CREATE TABLE IF NOT EXISTS ntt_job_events (
 id uuid PRIMARY KEY, org_id varchar(255) NOT NULL, workspace_id uuid NOT NULL, job_id uuid NOT NULL,
 state text NOT NULL, actor text NOT NULL, detail jsonb NOT NULL,
 created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
 FOREIGN KEY(org_id,workspace_id,job_id) REFERENCES ntt_jobs(org_id,workspace_id,id));''',
 'ntt_worker_heartbeats': '''CREATE TABLE IF NOT EXISTS ntt_worker_heartbeats (
 org_id varchar(255) NOT NULL, workspace_id uuid NOT NULL, worker_id text NOT NULL,
 last_seen timestamptz NOT NULL DEFAULT clock_timestamp(), PRIMARY KEY(org_id,workspace_id,worker_id),
 FOREIGN KEY(org_id,workspace_id) REFERENCES platform_workspaces(org_id,id));''',
}


def installed(cur):
    cur.execute("SELECT to_regclass('ntt_jobs')")
    return bool(cur.fetchone()[0])


def event(cur, org, wid, job, actor, state, detail=None):
    cur.execute('INSERT INTO ntt_job_events(id,org_id,workspace_id,job_id,state,actor,detail) VALUES(%s,%s,%s,%s,%s,%s,%s)',
                (str(uuid.uuid4()),org,wid,job,actor,state,versions.canonical(detail or {})))


def enqueue(cur, org, wid, actor, role, kind, key, payload):
    if not installed(cur):
        return None
    if kind not in KINDS or not isinstance(payload,dict) or len(versions.canonical(payload))>20000:
        raise ValueError('Invalid background operation.')
    ident=str(uuid.uuid4())
    cur.execute('INSERT INTO ntt_jobs(id,org_id,workspace_id,kind,operation_key,actor,role,payload) VALUES(%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING RETURNING id',
                (ident,org,wid,kind,key,actor,role,versions.canonical(payload)))
    if cur.fetchone():
        event(cur,org,wid,ident,actor,'queued')
        return ident
    cur.execute('SELECT id,payload,actor,role FROM ntt_jobs WHERE org_id=%s AND workspace_id=%s AND kind=%s AND operation_key=%s',(org,wid,kind,key))
    row=cur.fetchone()
    if row[1]!=payload or row[2]!=actor or row[3]!=role:
        raise w.Conflict('The operation ID is already bound to another request.')
    return str(row[0])


def claim(cur, org, wid, worker):
    cur.execute('INSERT INTO ntt_worker_heartbeats(org_id,workspace_id,worker_id) VALUES(%s,%s,%s) ON CONFLICT(org_id,workspace_id,worker_id) DO UPDATE SET last_seen=clock_timestamp()', (org,wid,worker))
    # Expired last attempts must be visible, rather than remaining stuck forever.
    cur.execute("UPDATE ntt_jobs SET status='dead',error_code='attempts_exhausted',claim_id=NULL,lease_until=NULL,updated_at=clock_timestamp() WHERE org_id=%s AND workspace_id=%s AND status='running' AND lease_until<=clock_timestamp() AND attempts>=max_attempts RETURNING id",(org,wid))
    for row in cur.fetchall():event(cur,org,wid,row[0],worker,'dead',{'reason':'attempts_exhausted'})
    cur.execute("""SELECT id,kind,actor,role,payload,attempts FROM ntt_jobs WHERE org_id=%s AND workspace_id=%s
      AND attempts<max_attempts AND ((status IN ('queued','retry') AND available_at<=clock_timestamp())
      OR (status='running' AND lease_until<=clock_timestamp())) ORDER BY available_at,id FOR UPDATE SKIP LOCKED LIMIT 1""",(org,wid))
    row=cur.fetchone()
    if not row:return None
    token=str(uuid.uuid4())
    cur.execute("UPDATE ntt_jobs SET status='running',attempts=attempts+1,claim_id=%s,lease_until=clock_timestamp()+interval '120 seconds',updated_at=clock_timestamp() WHERE org_id=%s AND workspace_id=%s AND id=%s",(token,org,wid,row[0]))
    event(cur,org,wid,row[0],worker,'running',{'attempt':row[5]+1})
    return dict(id=str(row[0]),kind=row[1],actor=row[2],role=row[3],payload=row[4],attempt=row[5]+1,claim=token,org=org,wid=wid,worker=worker)


def renew(cur, job):
    cur.execute("UPDATE ntt_jobs SET lease_until=clock_timestamp()+interval '120 seconds' WHERE org_id=%s AND workspace_id=%s AND id=%s AND claim_id=%s AND status='running' AND lease_until>clock_timestamp() RETURNING id",(job['org'],job['wid'],job['id'],job['claim']))
    renewed=bool(cur.fetchone())
    if renewed:
        cur.execute('UPDATE ntt_worker_heartbeats SET last_seen=clock_timestamp() WHERE org_id=%s AND workspace_id=%s AND worker_id=%s',(job['org'],job['wid'],job['worker']))
    return renewed


def finish(cur, job, worker, result=None, *, error=None, permanent=False, again=False, retry_after=None):
    state='dead' if error and permanent else 'retry' if error or again else 'succeeded'
    cur.execute("""UPDATE ntt_jobs SET status=CASE WHEN %s='retry' AND attempts>=max_attempts AND NOT %s THEN 'dead' ELSE %s END,
      result=%s,error_code=%s,claim_id=NULL,lease_until=NULL, attempts=CASE WHEN %s THEN 0 ELSE attempts END,
      available_at=clock_timestamp()+(%s * interval '1 second'),updated_at=clock_timestamp()
      WHERE org_id=%s AND workspace_id=%s AND id=%s AND claim_id=%s AND status='running' AND lease_until>clock_timestamp() RETURNING status""",
      (state,again,state,versions.canonical(result or {}),error,again,0 if again else min(900,max(1,retry_after or 15*2**min(job['attempt']-1,6))),job['org'],job['wid'],job['id'],job['claim']))
    row=cur.fetchone()
    if not row:raise w.Conflict('Background operation ownership expired; a new worker owns recovery.')
    event(cur,job['org'],job['wid'],job['id'],worker,row[0],{'error_code':error} if error else {})
    return row[0]


def manage(user, org, requested=None, payload=None):
    from . import service
    with w.transaction(user,org) as (cur,manager):
        wid=service.workspace(cur,user,org,manager,lock=False)
        role,admin=service.access(cur,user,org,wid,(payload or {}).get('role') or requested)
        if role=='customer':raise w.Forbidden('Internal operations access is required.')
        if not installed(cur):return {'jobs':[],'installed':False}
        if payload:
            ident=w.identity(payload.get('id'))
            cur.execute('SELECT actor,status FROM ntt_jobs WHERE org_id=%s AND workspace_id=%s AND id=%s FOR UPDATE',(org,wid,ident))
            row=cur.fetchone()
            if not row:raise w.NotFound('Operation not found.')
            if row[0]!=user and not (admin or manager):raise w.Forbidden('Only the operation owner or administrator can retry it.')
            if payload.get('action')!='retry' or row[1] not in ('dead','retry'):
                raise w.Conflict('Only a failed or delayed operation can be retried.')
            # Preserve original actor, pinned destination and operation key.
            cur.execute("UPDATE ntt_jobs SET status='queued',attempts=0,available_at=clock_timestamp(),error_code=NULL,updated_at=clock_timestamp() WHERE org_id=%s AND workspace_id=%s AND id=%s",(org,wid,ident))
            event(cur,org,wid,ident,user,'queued',{'reason':'explicit_retry'})
        cur.execute("SELECT j.id,j.kind,j.status,j.attempts,j.error_code,j.created_at,j.updated_at,j.actor,j.result,COALESCE(NULLIF(u.name,''),j.actor) FROM ntt_jobs j LEFT JOIN users u ON u.org_id=j.org_id AND u.id=j.actor WHERE j.org_id=%s AND j.workspace_id=%s AND (%s OR j.actor=%s) ORDER BY j.created_at DESC LIMIT 100",(org,wid,bool(admin or manager or role=='architect'),user))
        return {'installed':True,'jobs':[{'id':str(r[0]),'kind':r[1],'status':r[2],'attempts':r[3],'error_code':r[4],'created_at':r[5].isoformat(),'updated_at':r[6].isoformat(),'owner':r[9],'owner_id':r[7],'result':r[8],
           'can_retry':r[2] in ('dead','retry') and bool(r[7]==user or admin or manager),
           'remedy':REMEDIES[r[1]] if r[4] else None} for r in cur.fetchall()]}
