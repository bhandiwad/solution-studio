"""Read-only deployment checks. Configuration is not live NTT acceptance."""
import json
import os
from datetime import date
from services.platform import workspaces as w


def current_approved_rates(items, as_of=None):
    today=as_of or date.today()
    for item in items.values():
        evidence=item.get('commercial_approval') or {}
        try:
            if item.get('price_status')=='approved' and date.fromisoformat(evidence['valid_from'])<=today<=date.fromisoformat(evidence['valid_until']):
                return True
        except (KeyError,TypeError,ValueError):
            continue
    return False


def integrity(cur, org, wid):
    checks={
      'current_revision': '''SELECT count(*) FROM ntt_deals d LEFT JOIN ntt_design_revisions r
       ON (d.org_id,d.workspace_id,d.id,d.revision)=(r.org_id,r.workspace_id,r.deal_id,r.revision)
       WHERE d.org_id=%s AND d.workspace_id=%s AND (r.deal_id IS NULL OR r.solution IS DISTINCT FROM d.solution)''',
      'inventory_projection': '''SELECT count(*) FROM ntt_design_revisions r WHERE r.org_id=%s AND r.workspace_id=%s
       AND jsonb_array_length(COALESCE(r.solution->'workloads','[]'))<>(SELECT count(*) FROM ntt_inventory_workloads i
       WHERE (i.org_id,i.workspace_id,i.deal_id,i.revision)=(r.org_id,r.workspace_id,r.deal_id,r.revision))''',
      'bom_totals': '''SELECT count(*) FROM ntt_commercial_calculations c WHERE c.org_id=%s AND c.workspace_id=%s
       AND (c.monthly<>COALESCE((SELECT sum(total) FROM ntt_bom_lines b WHERE (b.org_id,b.workspace_id,b.deal_id,b.revision,b.calculation_digest)=(c.org_id,c.workspace_id,c.deal_id,c.revision,c.digest) AND NOT b.one_time),0)
       OR c.setup<>COALESCE((SELECT sum(total) FROM ntt_bom_lines b WHERE (b.org_id,b.workspace_id,b.deal_id,b.revision,b.calculation_digest)=(c.org_id,c.workspace_id,c.deal_id,c.revision,c.digest) AND b.one_time),0))''',
      'released_quote_lines': '''SELECT count(*) FROM ntt_releases r WHERE r.org_id=%s AND r.workspace_id=%s AND
       (jsonb_array_length(r.snapshot->'pricing'->'lines')<>(SELECT count(*) FROM ntt_quote_lines l WHERE (l.org_id,l.workspace_id,l.release_id)=(r.org_id,r.workspace_id,r.id))
        OR (r.snapshot->'pricing'->>'monthly')::numeric<>COALESCE((SELECT sum(total) FROM ntt_quote_lines l WHERE (l.org_id,l.workspace_id,l.release_id)=(r.org_id,r.workspace_id,r.id) AND NOT l.one_time),0)
        OR (r.snapshot->'pricing'->>'setup')::numeric<>COALESCE((SELECT sum(total) FROM ntt_quote_lines l WHERE (l.org_id,l.workspace_id,l.release_id)=(r.org_id,r.workspace_id,r.id) AND l.one_time),0))''',
      'connector_snapshot': '''SELECT count(*) FROM ntt_sync_runs s WHERE s.org_id=%s AND s.workspace_id=%s AND s.status='complete'
       AND (s.next_path IS NOT NULL OR s.record_count<>(SELECT count(*) FROM ntt_sync_records r WHERE (r.org_id,r.workspace_id,r.run_id)=(s.org_id,s.workspace_id,s.id)))''',
    }
    result=[]
    for key,query in checks.items():
        cur.execute(query,(org,wid));count=cur.fetchone()[0]
        result.append({'id':key,'status':'pass' if not count else 'fail','violations':count})
    return result


def report(user, org, requested=None):
    from . import service, jobs, commercial_catalog, catalog, launch_scope, monitoring
    scope=launch_scope.configured()
    required=set(scope['required_connectors'])
    with w.transaction(user,org) as (cur,manager):
        wid=service.workspace(cur,user,org,manager,lock=False);role,admin=service.access(cur,user,org,wid,requested)
        if not (manager or admin or role=='architect'):raise w.Forbidden('Production checks require an authorised workspace owner.')
        if not jobs.installed(cur):return {'ready_for_acceptance':False,'production_qualified':False,'scope':scope,'checks':[{'id':'domain_migration','status':'fail'}]}
        checks=integrity(cur,org,wid)
        cur.execute('SELECT max(version) FROM ntt_domain_migrations')
        checks.append({'id':'domain_migration','status':'pass' if (cur.fetchone()[0] or 0)>=3 else 'fail'})
        operations=monitoring.snapshot(cur,org,wid)
        checks.append({'id':'worker_heartbeat','status':'pass' if operations['worker']['alive'] else 'fail'})
        queue={}
        active_failures=0
        for row in operations['queue']:
            queue[row['status']]=queue.get(row['status'],0)+row['count']
            if row['status']=='dead' and (row['kind']!='cpq_delivery' or 'oracle_cpq' in required):active_failures+=row['count']
        checks.append({'id':'dead_letter_queue','status':'fail' if active_failures else 'warning' if operations['failed_jobs'] else 'pass',
                       'remedy':'Review failed operations; out-of-scope CPQ failures remain visible in Operations.'})
        checks.append({'id':'overdue_background_work','status':'fail' if operations['oldest_overdue_seconds']>300 or operations['expired_leases'] else 'pass'})
        cur.execute('SELECT DISTINCT ON(kind) kind,specification FROM ntt_connections WHERE org_id=%s AND workspace_id=%s ORDER BY kind,revision DESC',(org,wid))
        configured={r[0]:r[1] for r in cur.fetchall()}
    issuer=os.getenv('ENTERPRISE_OIDC_ISSUER','')
    try:
        policy=json.loads(os.getenv('ENTERPRISE_OIDC_GROUP_POLICY','{}'))
        identities=json.loads(os.getenv('ENTERPRISE_OIDC_IDENTITIES','{}'))
        oidc=bool(issuer.startswith('https://') and policy.get('issuer')==issuer and policy.get('confirmed_by') and policy.get('groups') and identities and os.getenv('INTERNAL_API_SECRET'))
    except (ValueError,AttributeError):oidc=False
    checks.append({'id':'enterprise_identity_configuration','status':'pass' if oidc else 'fail'})
    try:
        approved=commercial_catalog.apply(catalog.DPC_BY_ID)
        rates=bool(os.getenv('NTT_APPROVED_PRICEBOOK_FILE')) and current_approved_rates(approved)
    except (ValueError,OSError):rates=False
    checks.append({'id':'approved_rate_configuration','status':'pass' if rates else 'fail'})
    for kind in ('servicenow','salesforce','catalog','oracle_cpq','billing','capacity'):
        spec=configured.get(kind,{})
        valid=bool(spec.get('endpoint') and spec.get('credential'))
        if kind in ('oracle_cpq','billing','servicenow'):valid=valid and isinstance(spec.get('contract'),dict) and bool(spec['contract'].get('confirmed_by'))
        checks.append({'id':kind+'_configuration','status':('pass' if valid else 'fail') if kind in required else 'not_required',
                       'required':kind in required,'remedy':'Confirm the endpoint, service credential and business mapping with NTT.' if kind in required and not valid else ''})
    return {'ready_for_acceptance':all(c['status'] not in ('fail','unknown') for c in checks),'production_qualified':False,
            'scope':scope,'checks':checks,'queue':queue,'operations':operations,'external_acceptance':['NTT SSO sign-in and revocation','Approved catalog and independently checked reference deals','Restoration and operational RTO on the deployment','Agreed load and penetration testing']+[kind+' live contract acceptance' for kind in sorted(required)]}
