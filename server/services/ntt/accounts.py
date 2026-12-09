"""Workspace customer registry; saved deals retain their reviewed customer profile."""
from services.platform import workspaces as w


def available(cur):
    cur.execute("SELECT to_regclass('ntt_customer_accounts')")
    return bool(cur.fetchone()[0])


def list_accounts(cur, org, wid):
    from .catalog import CUSTOMERS
    from .production import enabled
    result = {} if enabled() else {c['id']: dict(c) for c in CUSTOMERS}
    if available(cur):
        cur.execute('SELECT id,display_name,industry,owner_name,origin,revision FROM ntt_customer_accounts WHERE org_id=%s AND workspace_id=%s ORDER BY display_name,id LIMIT 1000', (org,wid))
        for ident,name,industry,owner,origin,revision in cur.fetchall():
            old = result.get(ident, {})
            result[ident] = {'id':ident,'name':old.get('name',name) if origin=='legacy' else name,
                            'industry':industry or old.get('industry',''), 'owner':owner or old.get('owner','Sales'),
                            'brief':old.get('brief',''), 'discount':old.get('discount',0),
                            'origin':origin,'revision':revision}
    return list(result.values())


def get(cur, org, wid, ident):
    value = next((c for c in list_accounts(cur,org,wid) if c['id']==ident),None)
    if not value:
        raise ValueError('Choose a customer in this workspace.')
    return value


def manage(user, org, payload=None, requested=None):
    from . import service
    with w.transaction(user,org) as (cur,manager):
        wid=service.workspace(cur,user,org,manager,lock=bool(payload))
        role,admin=service.access(cur,user,org,wid,payload.get('role') if payload else requested)
        if role=='customer':
            raise w.Forbidden('Customer administration requires internal access.')
        if payload:
            if role not in ('sales','architect') and not admin:
                raise w.Forbidden('Sales or architect access is required to maintain customer records.')
            if not available(cur):
                raise w.Conflict('Install the domain migration before adding customer records.')
            ident=w.identity(payload.get('id'))
            name=w.text(payload.get('name'),'Customer name',200)
            industry=w.text(payload.get('industry',''),'Industry',100,minimum=0)
            owner=w.text(payload.get('owner',''),'Account owner',200,minimum=0)
            revision=payload.get('revision',0)
            if type(revision) is not int or revision<0:
                raise ValueError('Provide the current customer revision.')
            cur.execute('SELECT revision,display_name,industry,owner_name FROM ntt_customer_accounts WHERE org_id=%s AND workspace_id=%s AND id=%s FOR UPDATE',(org,wid,ident))
            existing=cur.fetchone()
            if existing:
                if revision==0 and (name,industry,owner)==existing[1:]:
                    return {'customers':list_accounts(cur,org,wid)}
                if revision!=existing[0]:raise w.Conflict('Customer record changed. Reload before saving.')
                cur.execute('UPDATE ntt_customer_accounts SET display_name=%s,industry=%s,owner_name=%s,revision=revision+1,origin=\'manual\' WHERE org_id=%s AND workspace_id=%s AND id=%s',(name,industry,owner,org,wid,ident))
            else:
                if revision:raise w.Conflict('Customer record no longer exists.')
                cur.execute("INSERT INTO ntt_customer_accounts(org_id,workspace_id,id,display_name,industry,owner_name,origin) VALUES(%s,%s,%s,%s,%s,%s,'manual')",(org,wid,ident,name,industry,owner))
            from services.platform.versions import canonical
            cur.execute('INSERT INTO ntt_customer_events(org_id,workspace_id,customer_id,revision,actor,profile) VALUES(%s,%s,%s,%s,%s,%s)',
                        (org,wid,ident,revision+1,user,canonical({'name':name,'industry':industry,'owner':owner})))
        return {'customers':list_accounts(cur,org,wid),'can_manage':admin or role in ('sales','architect')}
