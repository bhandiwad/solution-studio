"""Scoped operational signals. No credentials, document content or job payloads."""
from services.platform import workspaces as w
from . import service,jobs,worker_access


def snapshot(cur,org,wid):
    if not jobs.installed(cur):
        return {'status':'critical','failed_jobs':0,'oldest_overdue_seconds':0,'expired_leases':0,'queue':[],'worker':{'alive':False,'age_seconds':None},'alerts':[{'id':'migration','severity':'critical','title':'Operations migration missing','owner':'Platform operations','remedy':'Run the release migration before starting workers.'}]}
    cur.execute('SELECT EXTRACT(EPOCH FROM clock_timestamp()-max(last_seen)) FROM ntt_worker_heartbeats WHERE org_id=%s AND workspace_id=%s',(org,wid))
    age=cur.fetchone()[0];age=float(age) if age is not None else None
    worker={'alive':age is not None and age<=120,'age_seconds':round(age,1) if age is not None else None}
    cur.execute('''SELECT kind,status,count(*),COALESCE(max(EXTRACT(EPOCH FROM clock_timestamp()-created_at)),0),
       COALESCE(max(EXTRACT(EPOCH FROM clock_timestamp()-available_at)) FILTER(WHERE status IN ('queued','retry')),0),
       count(*) FILTER(WHERE status='running' AND lease_until<clock_timestamp())
       FROM ntt_jobs WHERE org_id=%s AND workspace_id=%s AND status IN ('queued','retry','running','dead') GROUP BY kind,status ORDER BY kind,status''',(org,wid))
    queue=[{'kind':k,'status':s,'count':n,'oldest_age_seconds':max(0,round(float(age),1)),
            'overdue_seconds':max(0,round(float(due),1)),'expired_leases':leases} for k,s,n,age,due,leases in cur.fetchall()]
    alerts=[]
    if not worker['alive']:alerts.append({'id':'worker_stale','severity':'critical','title':'Operations worker is not reporting','owner':'Platform operations','remedy':'Check the worker process, database access and provisioned operations grant. Restart only this worker after correcting the cause.'})
    cur.execute('''SELECT j.id,j.kind,j.status,j.error_code,j.created_at,
       COALESCE(NULLIF(u.name,''),j.actor),EXTRACT(EPOCH FROM clock_timestamp()-j.created_at)
       FROM ntt_jobs j LEFT JOIN users u ON u.org_id=j.org_id AND u.id=j.actor
       WHERE j.org_id=%s AND j.workspace_id=%s AND (j.status='dead'
        OR (j.status IN ('queued','retry') AND j.available_at<clock_timestamp()-interval '5 minutes')
        OR (j.status='running' AND j.lease_until<clock_timestamp()))
       ORDER BY CASE WHEN j.status='dead' THEN 0 ELSE 1 END,j.created_at LIMIT 100''',(org,wid))
    for ident,kind,state,error,created,owner,age in cur.fetchall():
        alerts.append({'id':str(ident),'kind':kind,'severity':'critical' if state=='dead' else 'warning',
                       'title':kind.replace('_',' ').capitalize()+(' failed' if state=='dead' else ' needs attention'),
                       'owner':owner,'since':created.isoformat(),'age_seconds':round(float(age),1),
                       'error_code':error,'remedy':jobs.REMEDIES[kind]})
    # Aggregate counts stay complete even if the bounded detail list is truncated.
    failures=sum(q['count'] for q in queue if q['status']=='dead')
    overdue=max((q['overdue_seconds'] for q in queue),default=0)
    leases=sum(q['expired_leases'] for q in queue)
    state='critical' if failures or not worker['alive'] else 'warning' if overdue>300 or leases else 'healthy'
    return {'status':state,'worker':worker,'queue':queue,'alerts':alerts,'failed_jobs':failures,
            'oldest_overdue_seconds':overdue,'expired_leases':leases,'thresholds':{'worker_stale_seconds':120,'queue_overdue_seconds':300}}


def report(user,org,requested=None):
    with w.transaction(user,org) as (cur,manager):
        wid=service.workspace(cur,user,org,manager,lock=False)
        if worker_access.is_worker(user):worker_access.authorize(cur,user,org,wid)
        else:
            role,admin=service.access(cur,user,org,wid,requested)
            if not (admin or role=='architect'):raise w.Forbidden('Operations monitoring requires an integration owner.')
        return snapshot(cur,org,wid)


def metrics(report):
    lines=['# HELP ntt_operations_worker_alive A worker heartbeat was observed in the last 120 seconds.',
           '# TYPE ntt_operations_worker_alive gauge',f"ntt_operations_worker_alive {int(report['worker']['alive'])}",
           '# TYPE ntt_operations_failed_jobs gauge',f"ntt_operations_failed_jobs {report.get('failed_jobs',0)}",
           '# TYPE ntt_operations_oldest_overdue_seconds gauge',f"ntt_operations_oldest_overdue_seconds {report.get('oldest_overdue_seconds',0)}",
           '# TYPE ntt_operations_expired_leases gauge',f"ntt_operations_expired_leases {report.get('expired_leases',0)}",
           '# TYPE ntt_operations_jobs gauge']
    for row in report['queue']:
        # Database-enforced fixed enums only; no customer or document labels.
        lines.append(f'ntt_operations_jobs{{kind="{row["kind"]}",status="{row["status"]}"}} {row["count"]}')
    return '\n'.join(lines)+'\n'
