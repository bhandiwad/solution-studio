"""Upgrade recovery for committed requests created before the durable queue.

Only unfinished work with its original, still-provisioned actor is adopted.
Existing jobs, including dead letters, are never silently restarted.
"""
from services.platform import workspaces as w
from . import jobs,service,worker_access


def recover(user,org):
    with w.transaction(user,org) as (cur,manager):
        wid=service.workspace(cur,user,org,manager)
        worker_access.authorize(cur,user,org,wid)
        if not jobs.installed(cur):raise w.Conflict('Install the domain migration first.')
        queries=[
          ('cpq_delivery','release_id',"""SELECT r.id::text,r.revision,r.created_by FROM ntt_releases r JOIN ntt_cpq_outbox o
            ON (o.org_id,o.workspace_id,o.release_id)=(r.org_id,r.workspace_id,r.id)
            WHERE r.org_id=%s AND r.workspace_id=%s AND o.status IN ('pending','processing')
            AND (o.lease_until IS NULL OR o.lease_until<clock_timestamp())"""),
          ('context_parse','document_id',"""SELECT d.id::text,d.revision,v.created_by FROM ntt_context_documents d JOIN ntt_context_versions v
            ON (v.org_id,v.workspace_id,v.document_id,v.version)=(d.org_id,d.workspace_id,d.id,d.revision)
            WHERE d.org_id=%s AND d.workspace_id=%s AND d.status='processing'"""),
          ('rfp_analysis','rfp_id',"""SELECT id::text,revision,created_by FROM ntt_rfps WHERE org_id=%s AND workspace_id=%s
            AND status IN ('uploaded','analysing') AND COALESCE(document->>'parse_pending','false')='false'
            AND (lease_until IS NULL OR lease_until<clock_timestamp())"""),
        ]
        recovered=[];skipped=[]
        for kind,field,query in queries:
            cur.execute(query,(org,wid));rows=cur.fetchall()
            for ident,revision,actor in rows:
                cur.execute('SELECT 1 FROM ntt_jobs WHERE org_id=%s AND workspace_id=%s AND kind=%s AND payload->>%s=%s',(org,wid,kind,field,ident))
                if cur.fetchone():continue
                cur.execute('SELECT role FROM ntt_members WHERE org_id=%s AND workspace_id=%s AND user_id=%s',(org,wid,actor));member=cur.fetchone()
                if not member or member[0]=='demo-admin':
                    skipped.append({'kind':kind,'id':ident,'reason':'Original actor needs a provisioned role.'});continue
                try:service.access(cur,actor,org,wid,member[0])
                except (w.Forbidden,w.NotFound):
                    skipped.append({'kind':kind,'id':ident,'reason':'Original actor no longer has workspace access.'});continue
                payload={field:ident}
                if kind=='context_parse':payload['revision']=revision
                key=ident if kind=='cpq_delivery' else ident+':'+str(revision)
                recovered.append(jobs.enqueue(cur,org,wid,actor,member[0],kind,key,payload))
        return {'queued':recovered,'skipped':skipped}
