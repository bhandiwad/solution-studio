"""Rule authoring is inert until a current, server-owned impact report is published."""
from copy import deepcopy
from datetime import date, timedelta
from uuid import uuid4
import pytest
import psycopg2
from services.ntt import rule_drafts, rule_store, rules
from test_v04_routes import http_workspace, auth


def custom(**changes):
    value = {'id': 'TEST-VM-MIN', 'name': 'VM minimum', 'category': 'compute', 'scope': 'all', 'kind': 'minimum', 'field': 'vm_count', 'threshold': 11, 'sku': '', 'severity': 'blocking', 'enabled': True, 'question': 'Confirm the required VM count.', 'rationale': 'Validate the configured VM minimum.', 'source': 'Reviewed internal capacity policy version 1', 'basis': 'business_requirement', 'owner': 'Capacity lead', 'review_due': (date.today() + timedelta(days=90)).isoformat()}
    return {**value, **changes}


def draft(rule=None):
    return {'id': str(uuid4()), 'revision': 1, 'base_version': 0, 'operation': 'upsert', 'rule_id': 'TEST-VM-MIN', 'rule': rule or custom(), 'reason': '', 'status': 'draft'}


def test_server_scenarios_are_reproducible_and_trials_report_missing_changes():
    assert rule_drafts.digest(rule_drafts.fixtures()) == rule_drafts.digest(rule_drafts.fixtures())
    cases = [{'kind': 'fixture', **f} for f in rule_drafts.fixtures()]
    report = rule_drafts.trial({'version': 0, 'rules': []}, draft(), cases)
    assert report['changed_cases'] == 3
    assert all(c['changes'][0]['after']['status'] == 'violated' for c in report['cases'])
    missing = deepcopy(cases); missing[0]['solution']['facts'].pop('vm_count')
    changed = rule_drafts.trial({'version': 0, 'rules': []}, draft(), missing)
    assert changed['cases'][0]['changes'][0]['after']['missing'] == ['vm_count']
    assert report['binding_hash'] != changed['binding_hash']


@pytest.mark.parametrize('change', [{'owner': ''}, {'review_due': ''}, {'review_due': '2000-01-01'}])
def test_publication_requires_named_owner_and_current_review(change):
    with pytest.raises(ValueError): rule_drafts.publication_checks(draft(custom(**change)))


def test_protected_control_cannot_be_retired_and_direct_publication_has_no_bypass():
    mandatory = deepcopy(next(r for r in rules.SEED if r['id'] == 'F01'))
    d = {**draft(mandatory), 'rule_id': 'F01', 'operation': 'retire'}
    with pytest.raises(ValueError): rule_drafts.candidate({'rules': [mandatory]}, d)
    for action in ('save', 'remove', 'adopt_source', 'import_builder'):
        with pytest.raises(ValueError, match='draft'): rule_store.save('user', 'org', {'action': action})


def test_accountable_roles_can_author_their_rules_without_escalation():
    licensing = custom(category='licensing', kind='evidence', scope='licenses')
    backup = custom(category='backup', kind='evidence', scope='backup')
    commercial = custom(category='commercial', kind='evidence')
    assert rule_store.allowed(licensing, 'product')
    assert rule_store.allowed(backup, 'delivery')
    assert rule_store.allowed(commercial, 'finance')
    assert not rule_store.allowed(commercial, 'architect')
    assert not rule_store.allowed(custom(category='Commercial approvals'), 'architect')
    assert not rule_store.allowed(licensing, 'finance')
    assert not rule_store.allowed(backup, 'sales')
    imported = deepcopy(next(r for r in rule_store.SEED if r.get('definition', {}).get('verify_before_production')))
    imported.update(owner='Licensing lead', review_due=(date.today()+timedelta(days=90)).isoformat())
    with pytest.raises(ValueError, match='verification'): rule_drafts.publication_checks(draft(imported))


def post(client, body, token='architect-token'):
    return client.post('/ntt/rules', headers=auth(token), json={'role': 'architect', **body})


def save(client, rule=None, **body):
    result = post(client, {'action': 'draft_save', 'base_version': 0, 'rule': rule or custom(), **body})
    assert result.status_code == 200, result.json
    return result.json['draft']


def run(client, d, **body):
    result = post(client, {'action': 'draft_test', 'draft_id': d['id'], 'draft_revision': d['revision'], 'fixture_ids': ['shared'], **body})
    assert result.status_code == 200, result.json
    return result.json['report']


def publish(client, d, report):
    return post(client, {'action': 'publish', 'draft_id': d['id'], 'draft_revision': d['revision'], 'report_id': report['id']})


def test_real_rule_draft_test_publish_retire_and_history(http_workspace):
    client, conn = http_workspace
    state = client.get('/ntt?role=architect', headers=auth('architect-token')).json
    ident = state['deals'][0]['id']; before = state['deals'][0]['revision']
    with conn.cursor() as cur:
        cur.execute("UPDATE ntt_deals SET status='in_review',approvals=%s WHERE id=%s", ('{"architect":{"status":"pending"}}', ident))
    d = save(client)
    unchanged = client.get('/ntt?role=architect', headers=auth('architect-token')).json
    assert unchanged['rulebook']['version'] == 0
    assert next(x for x in unchanged['deals'] if x['id'] == ident)['status'] == 'in_review'
    fake = publish(client, d, {'id': str(uuid4())})
    assert fake.status_code == 409
    report = run(client, d, deal_ids=[ident])
    assert report['publishable'] and len(report['cases']) == 2
    result = publish(client, d, report)
    assert result.status_code == 200, result.json
    assert result.json['rulebook']['version'] == 1
    current = client.get('/ntt/deals/' + ident + '?role=architect', headers=auth('architect-token')).json
    assert current['status'] == 'draft' and current['approvals'] == {} and current['revision'] == before + 1
    assert publish(client, d, report).status_code == 409
    retiring = save(client, base_version=1, operation='retire', rule_id=d['rule_id'], reason='Retire superseded minimum after the reviewed capacity policy update.')
    retired = publish(client, retiring, run(client, retiring))
    assert retired.status_code == 200, retired.json
    assert not any(r['id'] == d['rule_id'] for r in retired.json['rulebook']['rules'])
    listing = client.get('/ntt/rules/drafts?role=architect', headers=auth('architect-token')).json
    assert len(listing['drafts']) == 2 and all(x['status'] == 'published' for x in listing['drafts'])
    assert listing['automation'] and listing['condition_schema']['fields']
    with conn.cursor() as cur:
        cur.execute('SELECT rules FROM ntt_rulebooks WHERE version=1')
        assert any(r['id'] == d['rule_id'] for r in cur.fetchone()[0])
        cur.execute('SELECT count(*) FROM ntt_rule_drafts')
        assert cur.fetchone()[0] == 4
        cur.execute('SELECT inputs,report FROM ntt_rule_tests WHERE id=%s', (report['id'],))
        inputs, stored = cur.fetchone()
        assert [rule_drafts.digest(c['solution']) for c in inputs] == [c['input_hash'] for c in stored['binding']['cases']]
        cur.execute('SAVEPOINT immutable_rule_report')
        with pytest.raises(psycopg2.Error): cur.execute("UPDATE ntt_rule_tests SET report='{}' WHERE id=%s", (report['id'],))
        cur.execute('ROLLBACK TO SAVEPOINT immutable_rule_report')


def test_stale_input_draft_and_evaluator_cannot_publish(http_workspace, monkeypatch):
    client, conn = http_workspace
    ident = client.get('/ntt?role=architect', headers=auth('architect-token')).json['deals'][0]['id']
    d = save(client); report = run(client, d, deal_ids=[ident])
    with conn.cursor() as cur: cur.execute('UPDATE ntt_deals SET revision=revision+1 WHERE id=%s', (ident,))
    assert publish(client, d, report).status_code == 409
    report = run(client, d)
    original = rules.EVALUATOR_VERSION; monkeypatch.setattr(rules, 'EVALUATOR_VERSION', original + '-changed')
    assert publish(client, d, report).status_code == 409
    monkeypatch.setattr(rules, 'EVALUATOR_VERSION', original)
    edited = save(client, custom(threshold=12), draft_id=d['id'], draft_revision=d['revision'])
    assert publish(client, edited, report).status_code == 409
    assert publish(client, d, report).status_code == 409
    assert publish(client, edited, run(client, edited)).status_code == 200


def test_authorization_policy_staleness_and_missing_owner_are_enforced(http_workspace):
    client, _ = http_workspace
    d = save(client)
    denied = post(client, {'action': 'draft_test', 'draft_id': d['id'], 'draft_revision': d['revision'], 'fixture_ids': ['shared'], 'role': 'sales'}, 'sales-token')
    assert denied.status_code == 403
    other = post(client, {'action': 'draft_test', 'draft_id': d['id'], 'draft_revision': d['revision'], 'fixture_ids': ['shared']}, 'other-token')
    assert other.status_code == 404
    d2 = save(client, custom(id='TEST-NO-OWNER', owner=''))
    report2 = run(client, d2); assert report2['publishable'] is False
    assert publish(client, d2, report2).status_code == 400
    assert publish(client, d, run(client, d)).status_code == 200
    assert post(client, {'action': 'draft_test', 'draft_id': d2['id'], 'draft_revision': d2['revision'], 'fixture_ids': ['shared']}).status_code == 409
    rebased = save(client, custom(id='TEST-NO-OWNER'), base_version=1, draft_id=d2['id'], draft_revision=d2['revision'])
    assert publish(client, rebased, report2).status_code == 409
    assert publish(client, rebased, run(client, rebased)).status_code == 200


def test_publication_rolls_back_when_approval_invalidation_audit_fails(http_workspace, monkeypatch):
    from services.ntt import service
    client, conn = http_workspace
    state = client.get('/ntt?role=architect', headers=auth('architect-token')).json
    ident = state['deals'][0]['id']
    with conn.cursor() as cur: cur.execute("UPDATE ntt_deals SET status='in_review' WHERE id=%s", (ident,))
    d = save(client); report = run(client, d)
    def unavailable(*args, **kwargs): raise RuntimeError('Audit unavailable')
    monkeypatch.setattr(service, 'event', unavailable)
    assert publish(client, d, report).status_code == 500
    state = client.get('/ntt?role=architect', headers=auth('architect-token')).json
    assert state['rulebook']['version'] == 0
    assert next(x for x in state['deals'] if x['id'] == ident)['status'] == 'in_review'
    listed = client.get('/ntt/rules/drafts?role=architect', headers=auth('architect-token')).json
    assert listed['drafts'][0]['status'] == 'draft'


def test_publication_preserves_unrelated_active_reviews(http_workspace):
    client,conn=http_workspace
    state=client.get('/ntt?role=architect',headers=auth('architect-token')).json
    ids=[d['id'] for d in state['deals'][:2]]
    cases={f['id']:f['solution'] for f in rule_drafts.fixtures()}
    import json
    with conn.cursor() as cur:
        for ident,key in zip(ids,('shared','recovery')):
            cur.execute("UPDATE ntt_deals SET solution=%s,status='in_review',approvals=%s WHERE id=%s",(json.dumps(cases[key]),json.dumps({'architect':{'status':'approved'}}),ident))
    d=save(client,custom(scope='dr'))
    report=run(client,d)
    assert {r['id'] for r in report['affected_deals']}=={ids[1]}
    assert publish(client,d,report).status_code==200
    with conn.cursor() as cur:
        cur.execute('SELECT status,approvals FROM ntt_deals WHERE id=%s',(ids[0],));unchanged=cur.fetchone()
        cur.execute('SELECT status,approvals FROM ntt_deals WHERE id=%s',(ids[1],));changed=cur.fetchone()
    assert unchanged==('in_review',{'architect':{'status':'approved'}})
    assert changed==('draft',{})
