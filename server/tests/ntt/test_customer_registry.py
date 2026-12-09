import uuid
from psycopg2 import sql
from test_v04_routes import http_workspace,auth
from services.ntt import data_model


def test_customer_registration_retry_scope_and_reviewed_profile(http_workspace):
    client,conn=http_workspace
    with conn.cursor() as cur:
        cur.execute('SELECT current_user');role=cur.fetchone()[0]
        cur.execute('RESET ROLE')
        data_model.install(cur)
        cur.execute('SELECT current_schema()');schema=cur.fetchone()[0]
        cur.execute(sql.SQL('GRANT SELECT,INSERT,UPDATE,DELETE ON ALL TABLES IN SCHEMA {} TO {}').format(sql.Identifier(schema),sql.Identifier(role)))
        cur.execute(sql.SQL('SET LOCAL ROLE {}').format(sql.Identifier(role)))
    ident=str(uuid.uuid4());body={'id':ident,'name':'Registered customer','industry':'Retail','owner':'Account team','revision':0,'role':'sales'}
    response=client.post('/ntt/customers',headers=auth(),json=body)
    assert response.status_code==200,response.json
    assert client.post('/ntt/customers',headers=auth(),json=body).status_code==200
    collision=client.post('/ntt/customers',headers=auth(),json={**body,'name':'Different identity'})
    assert collision.status_code==409
    deal=client.post('/ntt/deals',headers=auth(),json={'role':'sales','customer_id':ident,'request_id':str(uuid.uuid4()),'name':'Customer workload','mode':'shared','brief':'10 VMs, backup and no DR'})
    assert deal.status_code==200,deal.json
    assert deal.json['customer']['id']==ident and deal.json['solution']['customer_profile']['name']=='Registered customer'
    saved=client.post('/ntt/customers',headers=auth(),json={**body,'revision':1,'name':'Renamed customer'})
    assert saved.status_code==200,saved.json
    original=client.get('/ntt/deals/'+deal.json['id']+'?role=sales',headers=auth())
    assert original.json['customer']['name']=='Registered customer'
    with conn.cursor() as cur:
        cur.execute('SELECT count(*) FROM ntt_design_revisions WHERE deal_id=%s',(deal.json['id'],));assert cur.fetchone()[0]==1
        cur.execute('SELECT revision,profile FROM ntt_customer_events WHERE customer_id=%s ORDER BY revision',(ident,))
        history=cur.fetchall()
        assert [r[0] for r in history]==[1,2]
        assert [r[1]['name'] for r in history]==['Registered customer','Renamed customer']
    other=client.get('/ntt/customers?role=sales',headers=auth('other-token'))
    assert other.status_code in (403,404)


def test_production_rule_publication_requires_a_different_provisioned_owner(http_workspace,monkeypatch):
    import base64,json,time
    from test_rule_drafts import custom,save
    client,conn=http_workspace
    d=save(client,custom(scope='dedicated'))
    with conn.cursor() as cur:
        cur.execute('SELECT current_user');role=cur.fetchone()[0]
        cur.execute('RESET ROLE');data_model.install(cur)
        cur.execute('SELECT current_schema()');schema=cur.fetchone()[0]
        cur.execute(sql.SQL('GRANT SELECT,INSERT,UPDATE,DELETE ON ALL TABLES IN SCHEMA {} TO {}').format(sql.Identifier(schema),sql.Identifier(role)))
        cur.execute(sql.SQL('SET LOCAL ROLE {}').format(sql.Identifier(role)))
        cur.execute("UPDATE ntt_members SET role='architect' WHERE user_id='product-a'")
    issuer='https://identity.example.test'
    monkeypatch.setenv('NTT_OPERATING_MODE','production')
    monkeypatch.setenv('INTERNAL_API_SECRET','isolated-test-proxy')
    monkeypatch.setenv('ENTERPRISE_OIDC_ISSUER',issuer)
    monkeypatch.setenv('ENTERPRISE_OIDC_IDENTITIES',json.dumps({issuer+'|'+user:{'userId':user,'orgId':'a'} for user in ('architect-a','product-a')}))
    monkeypatch.setenv('ENTERPRISE_OIDC_GROUP_POLICY',json.dumps({'issuer':issuer,'version':'1','confirmed_by':'identity-owner','confirmed_at':'2026-01-01T00:00:00Z','groups':{'architects':{'workspace_roles':['architect']}}}))
    def headers(user):
        claims={'issuer':issuer,'subject':user+'-a','expires_at':time.time()+300,'policy_version':'1','groups':['architects']}
        return {**auth(user+'-token'),'X-Internal-Secret':'isolated-test-proxy','X-NTT-Identity':base64.urlsafe_b64encode(json.dumps(claims).encode()).decode()}
    body={'role':'architect','draft_id':d['id'],'draft_revision':d['revision']}
    tested=client.post('/ntt/rules',headers=headers('architect'),json={**body,'action':'draft_test','fixture_ids':['shared','dedicated'],
                       'expectations':{'fixture:shared':'not_applicable','fixture:dedicated':'violated'}})
    assert tested.status_code==200,tested.json
    assert tested.json['report']['publishable']
    publish={**body,'action':'publish','report_id':tested.json['report']['id']}
    denied=client.post('/ntt/rules',headers=headers('architect'),json=publish)
    assert denied.status_code==403 and 'different' in denied.json['error']
    accepted=client.post('/ntt/rules',headers=headers('product'),json=publish)
    assert accepted.status_code==200,accepted.json
    assert accepted.json['draft']['created_by']=='product-a'
