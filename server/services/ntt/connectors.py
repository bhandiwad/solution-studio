"""Workspace-versioned integration contracts; no credentials or implicit writeback."""
from urllib.parse import urlsplit
from services.platform import workspaces as w, versions
from . import service
SYSTEMS={
 'servicenow':{'name':'ServiceNow CMDB','purpose':'Customer CIs, relationships, location, tenancy and installed capacity','contract':'cmdb_ci, cmdb_rel_ci → inventory snapshot','mode':'local_fixture'},
 'oracle_cpq':{'name':'Oracle CPQ','purpose':'Accounts, product configuration, pricebooks, approvals and quote IDs','contract':'Commerce transaction and pricebook APIs → quote contract','mode':'not_connected'},
 'salesforce':{'name':'Salesforce','purpose':'Accounts, opportunities, contacts and sales stage','contract':'Account / Opportunity → customer and opportunity IDs','mode':'not_connected'},
 'billing':{'name':'Billing / subscription platform','purpose':'Active subscriptions, commitments, billing cycles and proration','contract':'Subscription API → recurring charges and commitment expiry','mode':'not_connected'},
 'capacity':{'name':'Capacity & serviceability','purpose':'Available regions, infrastructure pools and reservation validity','contract':'Capacity API → versioned availability and serviceability evidence','mode':'not_connected'},
 'catalog':{'name':'Catalog / custom API','purpose':'Approved SKUs, platform coverage, list and floor prices, effective dates','contract':'Product API → catalog items and versioned pricebook','mode':'not_connected'},
}

def list_connections(cur,org,wid):
    cur.execute('SELECT DISTINCT ON (kind) kind,revision,specification FROM ntt_connections WHERE org_id=%s AND workspace_id=%s ORDER BY kind,revision DESC',(org,wid))
    saved={r[0]:{'revision':r[1],**{k:v for k,v in r[2].items() if k!='credential'},'has_credential':bool(r[2].get('credential'))} for r in cur.fetchall()}
    return [{'kind':kind,**meta,'contract_description':meta['contract'],'has_credential':False,'revision':0,'endpoint':'','owner':'','mapping_notes':'',**saved.get(kind,{}),'status':('Fixture available' if kind=='servicenow' else 'Not connected') if not saved.get(kind,{}).get('endpoint') else saved[kind].get('test_status','Endpoint recorded · authenticated read test pending')} for kind,meta in SYSTEMS.items()]

def manage(user,org,payload=None,requested=None):
    with w.transaction(user,org) as (cur,manager):
        wid=service.workspace(cur,user,org,manager);role,admin=service.access(cur,user,org,wid,payload.get('role') if payload else requested)
        if role=='customer':raise w.Forbidden('Internal workspace access is required.')
        rows=list_connections(cur,org,wid)
        if payload:
            if not (admin or manager) and role!='architect':raise w.Forbidden('Workspace administrator or architect access is required.')
            kind=payload.get('kind');old=next((r for r in rows if r['kind']==kind),None)
            if not old:raise ValueError('Choose a supported system.')
            if type(payload.get('revision')) is not int or payload['revision']!=old['revision']:raise w.Conflict('Connection settings changed. Reload before saving.')
            endpoint=w.text(payload.get('endpoint',''),'Endpoint',500,minimum=0)
            if endpoint:
                try:url=urlsplit(endpoint);valid=url.scheme=='https' and url.hostname and not url.username and not url.password and not url.query and not url.fragment
                except ValueError:valid=False
                if not valid:raise ValueError('Use an HTTPS endpoint without credentials, query strings or fragments.')
            cur.execute('SELECT specification FROM ntt_connections WHERE org_id=%s AND workspace_id=%s AND kind=%s ORDER BY revision DESC LIMIT 1',(org,wid,kind))
            previous=cur.fetchone();previous=previous[0] if previous else {}
            credential=previous.get('credential') if previous.get('endpoint')==endpoint else None
            token=payload.get('token')
            if token:
                if not isinstance(token,str) or not 1<=len(token)<=4096 or any(ord(c)<33 or ord(c)>126 for c in token):raise ValueError('Invalid bearer token.')
                from utils.secrets import get_secrets_backend
                import uuid
                backend=get_secrets_backend();ref=backend.store_secret('ntt-connection-'+uuid.uuid4().hex,token)
                credential={'ref':ref,'version':1}
            contract=previous.get('contract') if previous.get('endpoint')==endpoint else None
            if 'contract' in payload:
                from datetime import datetime, timezone
                from copy import deepcopy
                import json
                contract=deepcopy(payload['contract'])
                if not isinstance(contract,dict) or len(json.dumps(contract))>20000:raise ValueError('Provide a bounded integration contract object.')
                if kind not in ('oracle_cpq','billing','servicenow'):raise ValueError('Choose a supported CPQ, Billing or ServiceNow mapping.')
                if payload.get('confirm_contract') is not True:raise ValueError('Explicitly confirm the integration mapping and operating contract before saving it.')
                if not (admin or manager):raise w.Forbidden('Workspace administrator confirmation is required for integration contracts.')
                contract['confirmed_by']=user;contract['confirmed_at']=datetime.now(timezone.utc).isoformat()
                if kind=='servicenow':
                    from .cmdb_contract import validate
                    contract=validate(contract)
                elif kind=='oracle_cpq':
                    from .cpq import validate_contract
                else:
                    from .billing_delta import validate_contract
                if kind!='servicenow':validate_contract(contract)
            specification={'credential':credential,'endpoint':endpoint,'owner':w.text(payload.get('owner',''),'Owner',100,minimum=0),'mapping_notes':w.text(payload.get('mapping_notes',''),'Mapping notes',2000,minimum=0),'contract':contract}
            cur.execute('INSERT INTO ntt_connections(org_id,workspace_id,kind,revision,specification,created_by) VALUES(%s,%s,%s,%s,%s,%s)',(org,wid,kind,old['revision']+1,versions.canonical(specification),user))
            rows=list_connections(cur,org,wid)
        return {'connections':rows,'can_manage':admin or manager or role=='architect','can_confirm_contract':admin or manager}


def test_read(user,org,payload):
    from services.platform import integrations,adapter_http
    import json
    with w.transaction(user,org) as (cur,manager):
        wid=service.workspace(cur,user,org,manager);role,admin=service.access(cur,user,org,wid,payload.get('role'))
        if not (admin or manager) and role!='architect':raise w.Forbidden('Workspace administrator or architect access is required.')
        kind=payload.get('kind')
        if kind not in SYSTEMS:raise ValueError('Choose a supported system.')
        cur.execute('SELECT revision,specification FROM ntt_connections WHERE org_id=%s AND workspace_id=%s AND kind=%s ORDER BY revision DESC LIMIT 1',(org,wid,kind))
        old=cur.fetchone()
        if not old or type(payload.get('revision')) is not int or old[0]!=payload['revision']:raise w.Conflict('Save the connection settings, then test the current revision.')
        spec=old[1]
        if not spec.get('credential') or not spec.get('endpoint'):raise ValueError('Save the exact read API endpoint and a bearer token before testing.')
        started={**spec,'test_status':'Read test started; result pending'}
        cur.execute('INSERT INTO ntt_connections(org_id,workspace_id,kind,revision,specification,created_by) VALUES(%s,%s,%s,%s,%s,%s)',(org,wid,kind,old[0]+1,versions.canonical(started),user))
    try:
        endpoint=spec['endpoint'];url=urlsplit(endpoint)
        contract={'url':endpoint,'address':integrations.destination(endpoint),'credential':spec['credential']}
        _,raw=adapter_http.request(contract,'GET',url.path or '/')
        result=json.loads(raw)
        if not isinstance(result,(dict,list)):raise ValueError('Expected a JSON object or list.')
        status='Authenticated JSON read verified · field mapping pending'
    except Exception:
        status='Read test failed · verify endpoint, token, permissions and response format'
    with w.transaction(user,org) as (cur,manager):
        service.workspace(cur,user,org,manager);service.access(cur,user,org,wid,payload.get('role'))
        cur.execute('SELECT max(revision) FROM ntt_connections WHERE org_id=%s AND workspace_id=%s AND kind=%s',(org,wid,kind))
        if cur.fetchone()[0]!=old[0]+1:raise w.Conflict('Connection settings changed during the test; retry the current revision.')
        cur.execute('INSERT INTO ntt_connections(org_id,workspace_id,kind,revision,specification,created_by) VALUES(%s,%s,%s,%s,%s,%s)',(org,wid,kind,old[0]+2,versions.canonical({**spec,'test_status':status}),user))
        return {'connections':list_connections(cur,org,wid),'status':status}


def preview_records(user, org, payload):
    from services.platform import integrations, adapter_http
    from .connector_records import preview
    import json
    with w.transaction(user, org) as (cur, manager):
        wid=service.workspace(cur,user,org,manager,lock=False)
        role,admin=service.access(cur,user,org,wid,payload.get('role'))
        if not (admin or manager) and role!='architect':
            raise w.Forbidden('An integration owner must preview external business data.')
        kind=payload.get('kind')
        if kind not in ('servicenow','salesforce','catalog'):
            raise ValueError('Choose a supported business-data connector.')
        cur.execute('SELECT revision,specification FROM ntt_connections WHERE org_id=%s AND workspace_id=%s AND kind=%s ORDER BY revision DESC LIMIT 1',(org,wid,kind))
        row=cur.fetchone()
        if not row or row[0]!=payload.get('revision'):
            raise w.Conflict('Save the connection and preview its current revision.')
        spec=row[1]
        if not spec.get('credential') or not spec.get('endpoint'):
            raise ValueError('Configure an authenticated read endpoint first.')
    url=urlsplit(spec['endpoint'])
    contract={'url':spec['endpoint'],'address':integrations.destination(spec['endpoint']),'credential':spec['credential']}
    _,raw=adapter_http.request(contract,'GET',url.path or '/')
    result=preview(kind,json.loads(raw))
    # Discard data if the connection or permission changed while the request ran.
    with w.transaction(user,org) as (cur,manager):
        service.workspace(cur,user,org,manager,lock=False)
        role,admin=service.access(cur,user,org,wid,payload.get('role'))
        if not (admin or manager) and role!='architect':
            raise w.Forbidden('Integration access changed. Reopen the connection.')
        cur.execute('SELECT max(revision) FROM ntt_connections WHERE org_id=%s AND workspace_id=%s AND kind=%s',(org,wid,kind))
        if cur.fetchone()[0]!=row[0]:
            raise w.Conflict('The connection changed. Preview the latest configuration.')
    return result
