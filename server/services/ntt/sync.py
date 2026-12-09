"""Version-pinned, resumable connector snapshots. Imports never approve prices."""
import json
import uuid
from urllib.parse import urlsplit, urljoin, urlencode, parse_qsl
from psycopg2.extras import execute_values
from services.platform import workspaces as w, versions
from . import jobs

TABLES = {
 'ntt_sync_runs': '''CREATE TABLE IF NOT EXISTS ntt_sync_runs (
 org_id varchar(255) NOT NULL, workspace_id uuid NOT NULL, id uuid NOT NULL,
 job_id uuid NOT NULL, kind text NOT NULL, connection_revision integer NOT NULL,
 status text NOT NULL DEFAULT 'staging' CHECK(status IN ('staging','complete')),
 next_path text, pages integer NOT NULL DEFAULT 0, record_count integer NOT NULL DEFAULT 0,
 created_at timestamptz NOT NULL DEFAULT clock_timestamp(), completed_at timestamptz,
 PRIMARY KEY(org_id,workspace_id,id), UNIQUE(org_id,workspace_id,job_id),
 FOREIGN KEY(org_id,workspace_id,job_id) REFERENCES ntt_jobs(org_id,workspace_id,id));''',
 'ntt_sync_records': '''CREATE TABLE IF NOT EXISTS ntt_sync_records (
 org_id varchar(255) NOT NULL, workspace_id uuid NOT NULL, run_id uuid NOT NULL,
 external_id text NOT NULL, object_type text NOT NULL, source_version text, record jsonb NOT NULL,
 PRIMARY KEY(org_id,workspace_id,run_id,external_id),
 FOREIGN KEY(org_id,workspace_id,run_id) REFERENCES ntt_sync_runs(org_id,workspace_id,id));''',
 'ntt_sync_pages': '''CREATE TABLE IF NOT EXISTS ntt_sync_pages (
 org_id varchar(255) NOT NULL, workspace_id uuid NOT NULL, run_id uuid NOT NULL, ordinal integer NOT NULL,
 path text NOT NULL, digest text NOT NULL, record_count integer NOT NULL,
 PRIMARY KEY(org_id,workspace_id,run_id,ordinal), UNIQUE(org_id,workspace_id,run_id,path),
 FOREIGN KEY(org_id,workspace_id,run_id) REFERENCES ntt_sync_runs(org_id,workspace_id,id));''',
}


def path_for(endpoint, value):
    if not isinstance(value,str) or not value or len(value)>4000 or any(ord(c)<32 for c in value):
        raise ValueError('Invalid pagination path.')
    base=urlsplit(endpoint);dest=urlsplit(urljoin(endpoint,value))
    if dest.scheme!='https' or (dest.hostname,dest.port)!=(base.hostname,base.port) or dest.username or dest.password or dest.fragment:
        raise ValueError('Pagination cannot leave the configured HTTPS origin.')
    return dest.path+('?' + dest.query if dest.query else '')


def page(kind, payload, current_path, mapping=None):
    from .connector_records import preview
    parsed=preview(kind,payload,limit=1000)
    if kind=='servicenow' and mapping:
        from .cmdb_contract import workload
        for record,raw in zip(parsed['records'],payload['result']):
            record['workload']=workload(raw,mapping)
            record['customer_external_id']=record['workload']['customer_external_id']
    next_path=payload.get('nextRecordsUrl') if kind=='salesforce' else payload.get('next')
    if kind=='salesforce' and payload.get('done') is False and not next_path:
        raise ValueError('Salesforce pagination is incomplete.')
    if kind=='servicenow' and not next_path and parsed['count']==1000:
        url=urlsplit(current_path);query=dict(parse_qsl(url.query))
        query.update(sysparm_limit='1000',sysparm_offset=str(int(query.get('sysparm_offset','0'))+1000))
        next_path=url.path+'?'+urlencode(query)
    if kind=='catalog' and parsed['count']==1000 and not next_path and payload.get('complete') is not True:
        raise ValueError('The catalog must identify its next page or explicitly mark completion.')
    return parsed['records'],next_path


def enqueue(user, org, payload):
    from . import service
    with w.transaction(user,org) as (cur,manager):
        wid=service.workspace(cur,user,org,manager)
        role,admin=service.access(cur,user,org,wid,payload.get('role'))
        if not (manager or admin or role=='architect'):raise w.Forbidden('An integration owner must request synchronisation.')
        if not jobs.installed(cur):raise w.Conflict('Install the durable operations migration first.')
        kind=payload.get('kind')
        if kind not in ('servicenow','salesforce','catalog'):raise ValueError('Choose ServiceNow, Salesforce or Catalog.')
        from .launch_scope import require,CONNECTOR_CAPABILITY
        require(CONNECTOR_CAPABILITY[kind])
        cur.execute('SELECT revision,specification FROM ntt_connections WHERE org_id=%s AND workspace_id=%s AND kind=%s ORDER BY revision DESC LIMIT 1',(org,wid,kind))
        row=cur.fetchone()
        if not row or row[0]!=payload.get('revision'):raise w.Conflict('Save the current connection before synchronising.')
        if not row[1].get('credential') or not row[1].get('endpoint'):raise ValueError('Configure the authenticated read endpoint first.')
        key=w.identity(payload.get('request_id'))
        ident=jobs.enqueue(cur,org,wid,user,role,'connector_sync',key,{'kind':kind,'connection_revision':row[0]})
        return {'job_id':ident,'status':'queued'}


def process(job, transport=None):
    from . import service
    from .rules import signature
    from services.platform import adapter_http, integrations
    actor,org,wid=job['actor'],job['org'],job['wid'];kind=job['payload']['kind'];revision=job['payload']['connection_revision']
    from .launch_scope import require,CONNECTOR_CAPABILITY
    require(CONNECTOR_CAPABILITY[kind])
    with w.transaction(actor,org) as (cur,manager):
        service.workspace(cur,actor,org,manager,lock=False)
        role,admin=service.access(cur,actor,org,wid,job['role'])
        if not (manager or admin or role=='architect'):raise w.Forbidden('Integration owner access was revoked.')
        cur.execute('SELECT revision,specification FROM ntt_connections WHERE org_id=%s AND workspace_id=%s AND kind=%s ORDER BY revision DESC LIMIT 1',(org,wid,kind))
        row=cur.fetchone()
        if not row or row[0]!=revision:raise ValueError('Connection changed; start a new synchronisation.')
        spec=row[1];endpoint=spec['endpoint']
        initial=path_for(endpoint,endpoint)
        if kind=='servicenow':
            url=urlsplit(initial);query=dict(parse_qsl(url.query));query.update(sysparm_limit='1000',sysparm_offset='0',sysparm_exclude_reference_link='true')
            initial=url.path+'?'+urlencode(query)
        cur.execute('INSERT INTO ntt_sync_runs(org_id,workspace_id,id,job_id,kind,connection_revision,next_path) VALUES(%s,%s,%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING',(org,wid,job['id'],job['id'],kind,revision,initial))
        cur.execute('SELECT status,next_path,pages,record_count FROM ntt_sync_runs WHERE org_id=%s AND workspace_id=%s AND id=%s',(org,wid,job['id']))
        state,path,pages,count=cur.fetchone()
        if state=='complete':return {'snapshot_id':job['id'],'records':count,'complete':True}
    # One bounded page per claim; committed pages survive worker or API restarts.
    if pages>=100 or count>=10000:raise ValueError('Connector snapshot exceeds the configured 10,000-record / 100-page bound.')
    if transport:payload=transport(spec,path)
    else:
        _,raw=adapter_http.request({'url':endpoint,'address':integrations.destination(endpoint),'credential':spec['credential']},'GET',path)
        payload=json.loads(raw)
    records,next_path=page(kind,payload,path,spec.get('contract'))
    if next_path:next_path=path_for(endpoint,next_path)
    if count+len(records)>10000:raise ValueError('Connector snapshot exceeds 10,000 records.')
    with w.transaction(actor,org) as (cur,manager):
        service.workspace(cur,actor,org,manager,lock='shared')
        service.access(cur,actor,org,wid,job['role'])
        cur.execute('SELECT max(revision) FROM ntt_connections WHERE org_id=%s AND workspace_id=%s AND kind=%s',(org,wid,kind))
        if cur.fetchone()[0]!=revision:raise ValueError('Connection changed during synchronisation.')
        cur.execute("SELECT 1 FROM ntt_jobs WHERE org_id=%s AND workspace_id=%s AND id=%s AND claim_id=%s AND status='running' AND lease_until>clock_timestamp() FOR UPDATE",(org,wid,job['id'],job['claim']))
        if not cur.fetchone():raise w.Conflict('Synchronisation lease changed; this page was not committed.')
        cur.execute('SELECT next_path FROM ntt_sync_runs WHERE org_id=%s AND workspace_id=%s AND id=%s FOR UPDATE',(org,wid,job['id']))
        if cur.fetchone()[0]!=path:raise w.Conflict('Another worker advanced this snapshot.')
        if next_path:
            cur.execute('SELECT 1 FROM ntt_sync_pages WHERE org_id=%s AND workspace_id=%s AND run_id=%s AND path=%s',(org,wid,job['id'],next_path))
            if next_path==path or cur.fetchone():raise ValueError('Connector pagination contains a cycle.')
        if records:
            execute_values(cur,'INSERT INTO ntt_sync_records VALUES %s',[(org,wid,job['id'],r['external_id'],r['object_type'],r.get('source_version'),versions.canonical(r)) for r in records])
        cur.execute('INSERT INTO ntt_sync_pages VALUES(%s,%s,%s,%s,%s,%s,%s)',(org,wid,job['id'],pages+1,path,signature(payload),len(records)))
        cur.execute("UPDATE ntt_sync_runs SET next_path=%s,pages=pages+1,record_count=record_count+%s,status=%s,completed_at=CASE WHEN %s THEN clock_timestamp() ELSE NULL END WHERE org_id=%s AND workspace_id=%s AND id=%s",(next_path,len(records),'staging' if next_path else 'complete',not bool(next_path),org,wid,job['id']))
    return {'snapshot_id':job['id'],'records':count+len(records),'complete':not bool(next_path)}


def listing(user,org,requested=None):
    from . import service
    with w.transaction(user,org) as (cur,manager):
        wid=service.workspace(cur,user,org,manager,lock=False);role,admin=service.access(cur,user,org,wid,requested)
        if not (admin or manager or role in ('sales','architect','product')):raise w.Forbidden('Internal design or integration access is required.')
        if not jobs.installed(cur):return {'snapshots':[]}
        cur.execute("SELECT id,kind,connection_revision,record_count,completed_at FROM ntt_sync_runs WHERE org_id=%s AND workspace_id=%s AND status='complete' ORDER BY completed_at DESC LIMIT 30",(org,wid))
        return {'snapshots':[{'id':str(r[0]),'kind':r[1],'connection_revision':r[2],'records':r[3],'completed_at':r[4].isoformat(),'approved':False} for r in cur.fetchall()]}


def crm_accounts(user, org, requested=None, payload=None):
    """Explicit adoption of completed Account records; never infer a customer match."""
    from . import service,accounts,launch_scope
    if payload:launch_scope.require('crm')
    with w.transaction(user,org) as (cur,manager):
        wid=service.workspace(cur,user,org,manager,lock=bool(payload))
        role,admin=service.access(cur,user,org,wid,(payload or {}).get('role') or requested)
        if not (admin or role in ('sales','architect')):raise w.Forbidden('Sales or architect access is required.')
        if not jobs.installed(cur):return {'accounts':[]}
        cur.execute("SELECT id FROM ntt_sync_runs WHERE org_id=%s AND workspace_id=%s AND kind='salesforce' AND status='complete' ORDER BY completed_at DESC LIMIT 1",(org,wid))
        latest=cur.fetchone()
        if not latest:return {'accounts':[]}
        run=str(latest[0])
        if payload:
            if payload.get('snapshot_id')!=run:raise w.Conflict('A newer CRM snapshot is available. Refresh before importing.')
            external=payload.get('external_id')
            cur.execute("SELECT record FROM ntt_sync_records WHERE org_id=%s AND workspace_id=%s AND run_id=%s AND external_id=%s AND object_type='Account'",(org,wid,run,external))
            row=cur.fetchone()
            if not row:raise w.NotFound('CRM account not found in this snapshot.')
            record=row[0]
            if len(record['name'])>200 or len(record.get('industry',''))>100:
                raise ValueError('CRM account name or industry exceeds the customer field limit.')
            cur.execute("SELECT customer_id FROM ntt_external_references WHERE org_id=%s AND workspace_id=%s AND connection_kind='salesforce' AND object_type='customer' AND external_id=%s",(org,wid,external))
            mapped=cur.fetchone()
            if mapped:return {'customer_id':mapped[0],'imported':False}
            ident=str(uuid.uuid5(uuid.NAMESPACE_URL,org+':'+wid+':salesforce:'+external))
            cur.execute("INSERT INTO ntt_customer_accounts(org_id,workspace_id,id,display_name,industry,origin) VALUES(%s,%s,%s,%s,%s,'salesforce')",(org,wid,ident,record['name'],record.get('industry','')))
            cur.execute('INSERT INTO ntt_customer_events(org_id,workspace_id,customer_id,revision,actor,profile) VALUES(%s,%s,%s,1,%s,%s)',(org,wid,ident,user,versions.canonical({'name':record['name'],'industry':record.get('industry',''),'source_snapshot':run,'source_id':external})))
            cur.execute("INSERT INTO ntt_external_references(org_id,workspace_id,connection_kind,object_type,external_id,customer_id,external_version) VALUES(%s,%s,'salesforce','customer',%s,%s,%s)",(org,wid,external,ident,record.get('source_version')))
            return {'customer_id':ident,'imported':True}
        cur.execute("""SELECT r.external_id,r.record,x.customer_id FROM ntt_sync_records r
          LEFT JOIN ntt_external_references x ON x.org_id=r.org_id AND x.workspace_id=r.workspace_id
          AND x.connection_kind='salesforce' AND x.object_type='customer' AND x.external_id=r.external_id
          WHERE r.org_id=%s AND r.workspace_id=%s AND r.run_id=%s AND r.object_type='Account' ORDER BY r.external_id LIMIT 1000""",(org,wid,run))
        return {'snapshot_id':run,'accounts':[{'external_id':r[0],'name':r[1]['name'],'customer_id':r[2]} for r in cur.fetchall()]}


def map_customer(user, org, payload):
    from . import service,accounts
    from .connector_records import text
    with w.transaction(user,org) as (cur,manager):
        wid=service.workspace(cur,user,org,manager);role,admin=service.access(cur,user,org,wid,payload.get('role'))
        if not (admin or manager or role=='architect'):raise w.Forbidden('An integration owner must confirm customer mapping.')
        customer=accounts.get(cur,org,wid,payload.get('customer_id'));external=text(payload.get('external_id'),'External customer ID')
        kind=payload.get('kind')
        if kind not in ('servicenow','salesforce'):raise ValueError('Choose a customer-data connector.')
        cur.execute('INSERT INTO ntt_external_references(org_id,workspace_id,connection_kind,object_type,external_id,customer_id,external_version) VALUES(%s,%s,%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING',
                    (org,wid,kind,'customer',external,customer['id'],'confirmed_by:'+user))
        cur.execute('SELECT customer_id FROM ntt_external_references WHERE org_id=%s AND workspace_id=%s AND connection_kind=%s AND object_type=%s AND external_id=%s',(org,wid,kind,'customer',external))
        if cur.fetchone()[0]!=customer['id']:raise w.Conflict('This external identity is already bound to another customer.')
        return {'customer_id':customer['id'],'external_id':external,'confirmed':True}


def inventory_preview(user,org,payload):
    from . import launch_scope
    launch_scope.require('cmdb')
    from . import service
    from .rules import signature
    from .intake import MAX_APPLY_WORKLOADS
    with w.transaction(user,org) as (cur,manager):
        wid=service.workspace(cur,user,org,manager);role,_=service.access(cur,user,org,wid,payload.get('role'))
        if role not in ('sales','architect'):raise w.Forbidden('Sales or architect access is required.')
        deal=service.load(cur,org,wid,payload.get('deal_id'))
        if deal['revision']!=payload.get('revision'):raise w.Conflict('Opportunity changed. Refresh before importing.')
        run=w.identity(payload.get('snapshot_id'))
        cur.execute("SELECT 1 FROM ntt_sync_runs WHERE org_id=%s AND workspace_id=%s AND id=%s AND kind='servicenow' AND status='complete'",(org,wid,run))
        if not cur.fetchone():raise w.Conflict('Choose a complete ServiceNow snapshot.')
        cur.execute("""SELECT r.record FROM ntt_sync_records r JOIN ntt_external_references x ON
          x.org_id=r.org_id AND x.workspace_id=r.workspace_id AND x.connection_kind='servicenow' AND x.object_type='customer'
          AND x.external_id=r.record->>'customer_external_id'
          WHERE r.org_id=%s AND r.workspace_id=%s AND r.run_id=%s AND x.customer_id=%s ORDER BY r.external_id""",(org,wid,run,deal['customer_id']))
        records=[r[0] for r in cur.fetchall()]
        if not records:raise ValueError('No workloads match this customer. Confirm the inventory field and customer mappings.')
        if len(records)>MAX_APPLY_WORKLOADS:raise ValueError('Split this inventory into a bounded opportunity scope before applying.')
        workloads=[]
        for record in records:
            if not record.get('workload'):raise ValueError('Confirm the ServiceNow capacity field/unit mapping and sync a new snapshot.')
            workloads.append({**record['workload'],'target':deal['solution']['platform']})
        preview={'source':'ServiceNow','source_sha256':signature(records),'snapshot_id':run,'target':deal['solution']['platform'],
                 'workloads':workloads,'issues':[],'summary':{'workloads':len(workloads),'vcpu':sum(r['vcpu'] for r in workloads),
                 'ram_gib':sum(r['ram_gib'] for r in workloads),'disk_gib':sum(r['disk_gib'] for r in workloads)}}
        ident=str(uuid.uuid4())
        cur.execute("INSERT INTO ntt_events(id,org_id,workspace_id,deal_id,revision,actor,role,action,detail) VALUES(%s,%s,%s,%s,%s,%s,%s,'intake_preview',%s)",(ident,org,wid,deal['id'],deal['revision'],user,role,versions.canonical(preview)))
        return {**preview,'intake_id':ident,'solution_revision':deal['revision']}
