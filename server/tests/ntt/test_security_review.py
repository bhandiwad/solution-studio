"""Customer isolation and bounded upload regressions at the authenticated boundary."""
from io import BytesIO
import uuid
import pytest

from services.ntt import service, voice
from test_v04_routes import http_workspace, auth


def test_customer_catalog_hides_annual_floors_and_floor_policy():
    from services.ntt.catalog import catalog, DPC_PRICEBOOK
    internal=catalog(True,DPC_PRICEBOOK)
    assert any(row.get('annual_floor') for row in internal)
    public=catalog(False,DPC_PRICEBOOK)
    assert all(not {'floor','annual_floor','floor_basis'} & row.keys() for row in public)
    assert any(row.get('annual_floor') for row in catalog(True,DPC_PRICEBOOK))


def provision_customer(conn, account=None):
    with conn.cursor() as cur:
        cur.execute("INSERT INTO users VALUES('customer-a','a','Customer A','customer@example.test')")
        cur.execute("SELECT id FROM platform_workspaces WHERE org_id='a' AND key='ntt-solutions'")
        wid = str(cur.fetchone()[0])
        cur.execute("INSERT INTO platform_workspace_members(org_id,workspace_id,user_id,enabled) VALUES('a',%s,'customer-a',true)", (wid,))
        cur.execute("INSERT INTO ntt_members(org_id,workspace_id,user_id,role,customer_id) VALUES('a',%s,'customer-a','customer',%s)", (wid, account))
        from services.platform.access_permissions import application_domain
        cur.execute("INSERT INTO casbin_rule(ptype,v0,v1,v2) VALUES('g','customer-a','fabric_solution_reader',%s)", (application_domain('a', 'ntt'),))
    from utils.auth.enforcer import increment_policy_version
    increment_policy_version()
    return wid


def test_customer_reads_only_provisioned_account_and_cannot_research(http_workspace, monkeypatch):
    client, conn = http_workspace
    provision_customer(conn, 'acme')
    internal = service.snapshot('admin-a', 'a', 'sales')
    own = next(d for d in internal['deals'] if d['customer_id']=='acme')
    other = next(d for d in internal['deals'] if d['customer_id']!='acme')
    state = service.snapshot('customer-a', 'a')
    assert {d['customer_id'] for d in state['deals']} == {'acme'}
    assert {c['id'] for c in state['customers']} == {'acme'}
    detail = service.detail('customer-a', 'a', own['id'])
    assert not detail['approvals'] and 'reviewer_roster' not in detail
    assert all('floor' not in line for line in detail['pricing']['lines'])
    for read in (service.detail, service.export, service.diagram_export):
        with pytest.raises(service.w.NotFound):read('customer-a', 'a', other['id'], None)
    def forbidden(*args, **kwargs):raise AssertionError('Customer must not trigger external research')
    import requests
    monkeypatch.setattr(requests, 'get', forbidden)
    for kind in ('web','design','advice'):
        with pytest.raises(service.w.Forbidden):
            service.research('customer-a', 'a', own['id'], {'kind':kind,'query':'Research this account'})
    with pytest.raises(service.w.Forbidden):service.snapshot('customer-a','a','sales')
    assert len(service.snapshot('admin-a','a','customer')['deals'])==len(internal['deals'])


def test_unbound_customer_cannot_default_to_all_accounts(http_workspace):
    _, conn = http_workspace
    provision_customer(conn)
    with pytest.raises(service.w.Forbidden, match='assign your customer account'):
        service.snapshot('customer-a','a')


def test_voice_multipart_is_bounded_before_parsing(http_workspace, monkeypatch):
    client, _ = http_workspace
    monkeypatch.setattr(voice, 'MAX_AUDIO', 1024)
    def forbidden(*args, **kwargs):raise AssertionError('Oversized data reached the provider')
    monkeypatch.setattr(voice, 'transcribe', forbidden)
    response=client.post('/ntt/voice',headers=auth(),data={'role':'sales','audio':(BytesIO(b'a'*20000),'voice.wav')})
    assert response.status_code==413
    # WSGI terminated streams need a bound even without Content-Length.
    from werkzeug.test import EnvironBuilder
    environ=EnvironBuilder(path='/ntt/voice',method='POST',headers=auth(),
        data={'role':'sales','audio':(BytesIO(b'a'*20000),'voice.wav')}).get_environ()
    environ.pop('CONTENT_LENGTH',None);environ['wsgi.input_terminated']=True
    assert client.open(environ).status_code==413


def test_large_multipart_files_reach_context_parser(http_workspace, monkeypatch):
    from services.ntt import context
    client,_=http_workspace;captured=[]
    monkeypatch.setattr(context,'upload',lambda user,org,data,name,form:captured.append(len(data)) or {'status':'processing'})
    response=client.post('/ntt/context',headers=auth(),data={'role':'sales','scope':'organisation',
        'file':(BytesIO(b'a'*(2*1024*1024)),'architecture.txt')})
    assert response.status_code==200,response.json
    assert captured==[2*1024*1024]
