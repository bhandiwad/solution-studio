"""Release, identity, CPQ and billing boundaries use no live external writes."""
from copy import deepcopy
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
import os
import uuid

import pytest
from services.platform import workspaces as w
from services.ntt import release, cpq, billing_delta, identity


def priced():
    return {'complete': True, 'finance_required': False, 'pricebook': 'approved-test-v1', 'currency': 'INR',
            'monthly': 1000, 'setup': 0, 'contract': 12000, 'lines': [{'node': 'vm-app', 'sku': 'NTT-VM-G4x16', 'quantity': 2,
            'unit': 'VM / month', 'unit_price': 500, 'total': 1000, 'one_time': False, 'commitment_months': 0}]}


def approved(monkeypatch):
    from services.ntt import domain, catalog, rules, diagram
    monkeypatch.setattr(domain, 'validate', lambda solution: deepcopy(solution))
    monkeypatch.setattr(domain, 'price', lambda solution: priced())
    monkeypatch.setattr(domain, 'checks', lambda solution: [])
    monkeypatch.setattr(diagram, 'lint', lambda solution: [])
    monkeypatch.setattr(rules, 'evaluate', lambda solution, rules, **context: [])
    monkeypatch.setattr(catalog, 'items_for', lambda book: {'vm-m': {'price': 500, 'floor': 400}})
    solution = {'nodes': [{'id': 'vm-app', 'sku': 'vm-m'}], 'pricebook': 'approved-test-v1', 'term': 12,
                'facts': {'quote_validity_days': 30}}
    book = {'version': 1, 'rules': []}
    binding = release.approval_binding(solution, book)
    reviews = {role: {'status': 'approved', 'actor': role + '-user', 'decided_at': '2026-10-08T10:00:00Z', **binding}
               for role in ('architect', 'product', 'delivery')}
    deal = {'id': str(uuid.uuid4()), 'customer_id': 'acme', 'revision': 5, 'status': 'approved', 'solution': solution, 'approvals': reviews}
    return deal, book


def record(monkeypatch):
    deal, book = approved(monkeypatch)
    snapshot = release.prepare(deal, book)
    return {'id': str(uuid.uuid4()), 'deal_id': deal['id'], 'revision': deal['revision'], 'snapshot': snapshot, 'digest': release.signature(snapshot)}


def cpq_contract():
    return {'kind': 'oracle_cpq_v1', 'version': 'ntt-confirmed-v1', 'confirmed_by': 'commercial-owner', 'confirmed_at': '2026-10-08',
            'supports_idempotency': True, 'read_path': '/quotes/{quote_id}',
            'pricing_precision': deepcopy(cpq.PRICING_PRECISION),
            'request_fields': {key: key for key in cpq.REQUEST_FIELDS}, 'response_fields': {key: key for key in cpq.RESPONSE_FIELDS},
            'line_fields': {key: key for key in cpq.LINE_FIELDS}, 'response_line_fields': {key: key for key in (*cpq.LINE_FIELDS, 'line_id')}}


def response(expected):
    return {'quote_id': 'CPQ-123', 'version': '8', **{k: expected[k] for k in cpq.REQUEST_FIELDS if k != 'lines'},
            'lines': [{**line, 'line_id': 'oracle-line-' + str(i)} for i, line in enumerate(expected['lines'])]}


def test_release_recalculates_and_binds_current_rules_prices_approvals(monkeypatch):
    deal, book = approved(monkeypatch)
    snapshot = release.prepare(deal, book)
    assert snapshot['pricing']['monthly'] == 1000
    deal['solution']['term'] = 36
    with pytest.raises(w.Conflict, match='stale'):
        release.prepare(deal, book)
    deal['solution']['term'] = 12
    with pytest.raises(w.Conflict, match='stale'):
        release.prepare(deal, {**book, 'version': 2})
    deal['approvals'].pop('product')
    with pytest.raises(w.Conflict, match='Product'):
        release.prepare(deal, book)


def test_release_unknown_or_unpriced_is_not_pass(monkeypatch):
    from services.ntt import domain
    deal, book = approved(monkeypatch)
    monkeypatch.setattr(domain, 'price', lambda _: {**priced(), 'complete': False})
    with pytest.raises(w.Conflict, match='price and floor'):
        release.prepare(deal, book)
    monkeypatch.setattr(domain, 'price', lambda _: priced())
    monkeypatch.setattr(domain, 'checks', lambda _: [{'key': 'management-empty', 'message': 'Management is empty', 'level': 'blocking'}])
    with pytest.raises(w.Conflict, match='Management is empty'):
        release.prepare(deal, book)
    deal['status'] = 'in_review'
    with pytest.raises(w.Conflict, match='every assigned review'):
        release.prepare(deal, book)


def test_cpq_reconciles_readback_not_post_acknowledgement(monkeypatch):
    released = record(monkeypatch); expected = cpq.canonical_request(released, 'stable-idempotency')
    seen = []
    def transport(spec, method, path, body=None):
        seen.append((method, path, body))
        actual = response(expected)
        if method == 'GET':
            actual['lines'][0]['quantity'] = 3
        return actual
    spec = {'endpoint': 'https://cpq.example.test/quotes', 'credential': {'ref': 'secret-ref'}, 'contract': cpq_contract()}
    result = cpq.deliver(released, 'stable-idempotency', spec, transport)
    assert [v[0] for v in seen] == ['POST', 'GET']
    assert seen[0][2]['idempotency_key'] == 'stable-idempotency'
    assert result['status'] == 'mismatch' and result['quote_ready'] is False
    assert result['line_ids'] == {'vm-app': 'oracle-line-0'} and result['response_version'] == '8'


def test_cpq_exact_line_ids_rates_units_and_extra_lines(monkeypatch):
    expected = cpq.canonical_request(record(monkeypatch), 'idempotency-1')
    assert cpq.reconcile(expected, response(expected))['quote_ready']
    for change in ('unit', 'unit_price', 'sku', 'commitment_months', 'one_time'):
        actual = response(expected)
        actual['lines'][0][change] = {'unit': 'GiB', 'unit_price': '499.99', 'sku': 'OTHER', 'commitment_months': 36, 'one_time': True}[change]
        assert not cpq.reconcile(expected, actual)['quote_ready']
    actual = response(expected); actual['lines'].append(actual['lines'][0].copy())
    assert not cpq.reconcile(expected, actual)['quote_ready']
    actual = response(expected); actual['monthly_total'] = float('nan')
    assert not cpq.reconcile(expected, actual)['quote_ready']


@pytest.mark.parametrize('precision', [None, {},
    {**cpq.PRICING_PRECISION, 'line_total_authoritative': False},
    {**cpq.PRICING_PRECISION, 'unit_price_decimals': 4},
    {**cpq.PRICING_PRECISION, 'rounding': 'half_even'},
])
def test_cpq_requires_confirmed_precision_before_external_write(monkeypatch, precision):
    contract = cpq_contract(); contract['pricing_precision'] = precision
    calls = []
    with pytest.raises(cpq.NotConfigured, match='precision policy'):
        cpq.deliver(record(monkeypatch), 'precision-key',
            {'endpoint': 'https://cpq.example.test/quotes', 'credential': {'ref': 'test'}, 'contract': contract},
            lambda *args: calls.append(args))
    assert calls == []


def test_cpq_preserves_real_dpc_pricing_at_monthly_rounding_boundary():
    from decimal import Decimal
    from services.ntt import domain
    from services.ntt.pricing import tax_summary
    from test_migration_economics import assess
    candidate, _ = assess()
    candidate.setdefault('facts', {})['quote_validity_days'] = 30
    pricing = domain.price(candidate)
    assert pricing['complete']
    rounded = [row for row in pricing['lines']
               if Decimal(str(row['unit_price'])) * row['quantity'] != Decimal(str(row['total']))]
    assert {'NTT-DPC-OVE', 'PX-KV-BM', 'NTT-DPC-AAP-VM'} <= {row['sku'] for row in rounded}
    issued = datetime.now(timezone.utc)
    snapshot = {'customer_id': 'acme', 'solution': candidate, 'pricing': pricing, 'tax_summary': tax_summary(pricing),
                'released_at': issued.isoformat(), 'valid_until': (issued + timedelta(days=30)).isoformat()}
    before = deepcopy(snapshot)
    released = {'id': str(uuid.uuid4()), 'snapshot': snapshot, 'digest': release.signature(snapshot)}
    expected = cpq.canonical_request(released, 'dpc-rounding-key')
    spec = {'endpoint': 'https://cpq.example.test/quotes', 'credential': {'ref': 'test'}, 'contract': cpq_contract()}
    calls = []
    def transport(specification, method, path, body=None):
        calls.append((method, body))
        return response(expected)
    result = cpq.deliver(released, 'dpc-rounding-key', spec, transport)
    assert result['status'] == 'reconciled' and result['quote_ready']
    assert [method for method, _ in calls] == ['POST', 'GET']
    assert calls[0][1] == expected
    assert snapshot == before
    assert sum(Decimal(row['total']) for row in expected['lines'] if not row['one_time']) == Decimal(expected['monthly_total'])
    for original in rounded:
        sent = next(row for row in expected['lines'] if row['external_line_id'] == original['node'])
        assert sent['unit_price'] == cpq.money(original['unit_price'])
        assert sent['total'] == cpq.money(original['total'])
    recalculated = response(expected)
    for row in recalculated['lines']:
        row['total'] = cpq.money(Decimal(row['unit_price']) * row['quantity'])
    assert not cpq.reconcile(expected, recalculated)['quote_ready']


@pytest.mark.parametrize('field', ['monthly', 'setup', 'line_total'])
def test_cpq_rejects_release_totals_outside_rounding_contract(monkeypatch, field):
    released = record(monkeypatch)
    pricing = released['snapshot']['pricing']
    if field == 'line_total':
        pricing['lines'][0]['total'] = pricing['monthly'] = 1000.02
    else:
        pricing[field] += 1
    released['digest'] = release.signature(released['snapshot'])
    with pytest.raises(ValueError, match='Released'):
        cpq.canonical_request(released, 'bad-totals')


def test_cpq_readback_binds_customer_term_pricebook_and_release(monkeypatch):
    expected = cpq.canonical_request(record(monkeypatch), 'idempotency-1')
    for field, wrong in (('customer_id', 'another-customer'), ('term_months', 36),
                         ('term_months', '12'), ('term_months', True),
                         ('pricebook', 'different-pricebook'), ('release_id', str(uuid.uuid4())),
                         ('release_digest', 'different-digest')):
        actual = response(expected); actual[field] = wrong
        result = cpq.reconcile(expected, actual)
        assert result['status'] == 'mismatch' and result['quote_ready'] is False
        assert field in result['mismatches']
    actual = response(expected); actual.pop('customer_id')
    assert not cpq.reconcile(expected, actual)['quote_ready']
    contract = cpq_contract(); contract['response_fields'].pop('customer_id')
    with pytest.raises(ValueError, match='response_fields'):
        cpq.validate_contract(contract)


def test_cpq_dispatch_cannot_call_before_committed_release(monkeypatch):
    from services.ntt import service
    @contextmanager
    def transaction(*args):
        yield object(), True
    monkeypatch.setattr(w, 'transaction', transaction)
    monkeypatch.setattr(service, 'workspace', lambda *args: 'workspace')
    monkeypatch.setattr(service, 'access', lambda *args: ('sales', True))
    def unavailable(*args):
        raise w.NotFound('Released revision not found.')
    monkeypatch.setattr(release, 'load', unavailable)
    seen = []
    with pytest.raises(w.NotFound):
        cpq.dispatch('user', 'org', str(uuid.uuid4()), transport=lambda *args: seen.append(args))
    assert not seen


def billing_snapshot():
    return {'version': 'billing-12', 'customer_id': 'acme', 'currency': 'INR', 'period_start': '2026-10-01', 'period_end': '2026-11-01',
            'subscriptions': [{'id': 'subscription-1', 'external_line_id': 'vm-app', 'sku': 'NTT-VM-G4x16', 'unit': 'VM / month',
                               'quantity': 1, 'unit_price': '500.00', 'status': 'active', 'expires_at': None}], 'commitments': []}


def test_billing_delta_uses_released_price_decimal_actual_day_proration(monkeypatch):
    result = billing_delta.calculate(record(monkeypatch), billing_snapshot(), '2026-10-16')
    assert result['status'] == 'calculated' and result['recurring_delta'] == '500.00'
    assert result['prorated_delta'] == '258.06' and result['period_days'] == 31 and result['remaining_days'] == 16
    assert result['invoice_written'] is False


def test_billing_expiry_and_unexpired_commitment_blocks_false_savings(monkeypatch):
    released = record(monkeypatch); billing = billing_snapshot()
    billing['subscriptions'][0]['quantity'] = 3
    billing['commitments'] = [{'id': 'ri-1', 'subscription_id': 'subscription-1', 'quantity': 3, 'starts_at': '2026-01-01', 'expires_at': '2027-01-01'}]
    result = billing_delta.calculate(released, billing, '2026-10-16')
    assert result['status'] == 'blocked' and result['active_commitments'][0]['id'] == 'ri-1'
    billing['commitments'][0]['expires_at'] = '2026-10-10'
    assert billing_delta.calculate(released, billing, '2026-10-16')['status'] == 'calculated'
    billing['subscriptions'][0]['expires_at'] = '2026-10-20'
    result = billing_delta.calculate(released, billing, '2026-10-16')
    assert result['prorated_delta'] == '322.58'
    billing['currency'] = 'USD'
    with pytest.raises(ValueError, match='currency'):
        billing_delta.calculate(released, billing, '2026-10-16')


def identity_inputs():
    issuer = 'https://id.ntt.example'
    claims = {'issuer': issuer, 'subject': 'person-1', 'groups': ['designers'], 'policy_version': 'ntt-1', 'expires_at': __import__('time').time()+1800}
    mappings = {issuer + '|person-1': {'userId': 'u1', 'orgId': 'ntt'}}
    policy = {'issuer': issuer, 'version': 'ntt-1', 'confirmed_by': 'NTT IAM', 'confirmed_at': '2026-10-08', 'groups': {'designers': {'workspace_roles': ['architect']}}}
    return claims, issuer, mappings, policy


def test_sso_intersects_existing_role_never_grants_requested_role():
    claims, issuer, mappings, policy = identity_inputs()
    assert identity.resolve_verified_claims(claims, 'u1', 'ntt', 'architect', issuer, mappings, policy)['role'] == 'architect'
    for role in ('finance', 'demo-admin'):
        with pytest.raises(w.Forbidden):
            identity.resolve_verified_claims(claims, 'u1', 'ntt', role, issuer, mappings, policy)
    for override in ({'issuer': 'https://attacker.test'}, {'subject': 'person-2'}, {'groups': ['finance']}, {'policy_version': 'old'}, {'expires_at': 1}, {'expires_at': __import__('time').time()+7200}):
        with pytest.raises(w.Forbidden):
            identity.resolve_verified_claims({**claims, **override}, 'u1', 'ntt', 'architect', issuer, mappings, policy)
    with pytest.raises(w.Forbidden):
        identity.resolve_verified_claims(claims, 'u1', 'ntt', 'architect', issuer, mappings, {**policy, 'confirmed_by': ''})


def test_sso_proxy_claim_cannot_be_supplied_directly(monkeypatch):
    import base64, json
    from flask import Flask
    claims, issuer, mappings, policy = identity_inputs()
    monkeypatch.setenv('INTERNAL_API_SECRET', 'test-service-secret')
    monkeypatch.setenv('ENTERPRISE_OIDC_ISSUER', issuer)
    monkeypatch.setenv('ENTERPRISE_OIDC_IDENTITIES', json.dumps(mappings))
    monkeypatch.setenv('ENTERPRISE_OIDC_GROUP_POLICY', json.dumps(policy))
    headers = {'X-NTT-Identity': base64.urlsafe_b64encode(json.dumps(claims).encode()).decode()}
    app = Flask(__name__)
    with app.test_request_context(headers=headers), pytest.raises(w.Forbidden, match='proxy'):
        identity.enforce_request('u1', 'ntt', 'architect')
    with app.test_request_context(headers={**headers, 'X-Internal-Secret': 'test-service-secret'}):
        assert identity.enforce_request('u1', 'ntt', 'architect')['role'] == 'architect'


@pytest.mark.skipif(os.getenv('PLATFORM_DB_TEST') != '1', reason='Database opt-in required')
def test_release_outbox_atomic_and_immutable_postgres(monkeypatch):
    import psycopg2
    deal, book = approved(monkeypatch)
    conn = psycopg2.connect(**{k: os.environ[v] for k, v in {'dbname': 'POSTGRES_DB', 'user': 'POSTGRES_USER', 'password': 'POSTGRES_PASSWORD', 'host': 'POSTGRES_HOST', 'port': 'POSTGRES_PORT'}.items()})
    schema = 'release_test_' + uuid.uuid4().hex[:12]; wid = str(uuid.uuid4())
    try:
        with conn.cursor() as cur:
            cur.execute('CREATE SCHEMA "' + schema + '"'); cur.execute('SET LOCAL search_path TO "' + schema + '"')
            cur.execute("CREATE FUNCTION platform_version_immutable() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN RAISE EXCEPTION 'immutable'; END $$")
            cur.execute('CREATE TABLE ntt_deals(org_id TEXT,workspace_id UUID,id UUID,UNIQUE(org_id,workspace_id,id))')
            cur.execute('INSERT INTO ntt_deals VALUES(%s,%s,%s)', ('ntt', wid, deal['id']))
            for statement in release.RELEASE_TABLES.values():
                cur.execute(statement)
            monkeypatch.setattr('services.ntt.service.event', lambda *args: None)
            cur.execute('SAVEPOINT first_release')
            first = release.commit(cur, 'ntt', wid, deal, book, 'sales-user', 'sales', deal['revision'])
            cur.execute('SELECT count(*) FROM ntt_cpq_outbox'); assert cur.fetchone()[0] == 1
            again = release.commit(cur, 'ntt', wid, deal, book, 'sales-user', 'sales', deal['revision'])
            assert again['id'] == first['id'] and again['already_released']
            cur.execute('ROLLBACK TO SAVEPOINT first_release')
            cur.execute('SELECT count(*) FROM ntt_releases'); assert cur.fetchone()[0] == 0
            cur.execute('SELECT count(*) FROM ntt_cpq_outbox'); assert cur.fetchone()[0] == 0
            release.commit(cur, 'ntt', wid, deal, book, 'sales-user', 'sales', deal['revision'])
            cur.execute('SAVEPOINT immutable_check')
            with pytest.raises(psycopg2.Error, match='immutable'):
                cur.execute("UPDATE ntt_releases SET digest='tampered'")
            cur.execute('ROLLBACK TO SAVEPOINT immutable_check')
    finally:
        conn.rollback(); conn.close()


def test_release_runs_drawing_lint_even_if_legacy_checks_pass(monkeypatch):
    from services.ntt import diagram
    deal, book = approved(monkeypatch)
    monkeypatch.setattr(diagram, 'lint', lambda _: [{'key': 'management-empty', 'message': 'Management is empty', 'level': 'blocking'}])
    with pytest.raises(w.Conflict, match='Management is empty'):
        release.prepare(deal, book)


def test_cpq_read_failure_retains_acknowledged_ids_for_idempotent_retry(monkeypatch):
    released = record(monkeypatch); expected = cpq.canonical_request(released, 'same-key')
    def transport(spec, method, path, body=None):
        if method == 'GET':
            raise TimeoutError()
        return response(expected)
    result = cpq.deliver(released, 'same-key', {'endpoint': 'https://cpq.example.test/quotes', 'credential': {'ref': 'ref'}, 'contract': cpq_contract()}, transport)
    assert result['status'] == 'failed' and not result['quote_ready']
    assert result['quote_id'] == 'CPQ-123' and result['line_ids'] == {'vm-app': 'oracle-line-0'} and result['response_version'] == '8'


def test_cpq_tax_must_match_immutable_release(monkeypatch):
    expected = cpq.canonical_request(record(monkeypatch), 'same-tax-key')
    assert expected['monthly_tax'] == '180.00' and expected['tax_rate_percent'] == '18.00'
    actual = response(expected); actual['monthly_tax'] = '120.00'
    assert not cpq.reconcile(expected, actual)['quote_ready']


def test_approved_release_with_real_openshift_graph_reconciles_stub_cpq(monkeypatch):
    from services.ntt import domain, rules, diagram
    from services.ntt.design import compile_solution
    solution = domain.new_solution('Approved release boundary', 'dedicated', '10 VMs with backup and no DR')
    solution['facts']['quote_validity_days'] = 30
    # Explicitly confirm the standard VM size for the complete requested count.
    gaps = {node['id'] for node in solution['nodes'] if node.get('requirement_kind') == 'vm_capacity'}
    solution['nodes'] = [node for node in solution['nodes'] if node['id'] not in gaps]
    next(node for node in solution['nodes'] if node['sku'] == 'vm-m')['quantity'] = 10
    solution['edges'] = [edge for edge in solution['edges'] if edge['source'] not in gaps and edge['target'] not in gaps]
    solution = compile_solution(solution)
    assert not diagram.lint(solution)
    from services.ntt.management import attest_platform, findings as platform_findings
    evidence = [
        ('recovery_objectives', {'rpo_minutes': 60, 'rto_minutes': 120, 'source': 'Customer backup-only recovery requirement'}, 'architect'),
        ('owner', {'service_owner': 'NTT operations', 'source': 'Approved responsibility matrix for this fixture'}, 'architect'),
        ('guest_support', {'certified_guest_source': 'Verified guest support matrix for this test scope'}, 'delivery'),
        ('backup_support', {'platform_version': 'OpenShift 4.18', 'backup_support_source': 'Approved backup support matrix for this test scope'}, 'delivery'),
        ('entitlement', {'edition': 'OpenShift Virtualization Engine', 'contract_reference': 'Approved test-only subscription contract'}, 'product'),
    ]
    for revision, (kind, fields, role) in enumerate(evidence, start=2):
        solution = compile_solution(attest_platform(solution, kind, fields, actor=role+'-reviewer', role=role, revision=revision))
    assert all(record['status'] == 'current' for record in solution['management']['attestations'].values())
    assert not platform_findings(solution)
    # The commercial owner supplies a complete test-only pricebook. Source NTT
    # templates remain unpriced and no real provider is contacted by this test.
    pricing = priced()
    pricing['lines'] = [{'node': n['id'], 'sku': n.get('template_sku') or n['sku'], 'quantity': n['quantity'],
                         'unit': 'resource / month', 'unit_price': 100, 'total': n['quantity'] * 100,
                         'one_time': False, 'commitment_months': 0} for n in solution['nodes']]
    pricing['monthly'] = sum(line['total'] for line in pricing['lines']); pricing['contract'] = pricing['monthly'] * solution['term']
    monkeypatch.setattr(domain, 'price', lambda _: deepcopy(pricing))
    monkeypatch.setattr(domain, 'checks', lambda _: [])
    monkeypatch.setattr(rules, 'evaluate', lambda *_, **context: [])
    book = {'version': 10, 'rules': []}; binding = release.approval_binding(solution, book)
    deal = {'id': str(uuid.uuid4()), 'customer_id': 'acme', 'revision': 12, 'status': 'approved', 'solution': solution,
            'approvals': {role: {'status': 'approved', 'actor': role+'-reviewer', 'decided_at': '2026-10-08T00:00:00Z', **binding} for role in ('architect', 'product', 'delivery')}}
    snapshot = release.prepare(deal, book)
    released = {'id': str(uuid.uuid4()), 'snapshot': snapshot, 'digest': release.signature(snapshot)}
    expected = cpq.canonical_request(released, 'immutable-release-key')
    calls = []
    def transport(spec, method, path, body=None):
        calls.append(method)
        return response(expected)
    result = cpq.deliver(released, 'immutable-release-key', {'endpoint': 'https://cpq.example.test/quotes', 'credential': {'ref': 'test'}, 'contract': cpq_contract()}, transport)
    assert result['quote_ready'] and result['status'] == 'reconciled' and calls == ['POST', 'GET']
    assert len(result['line_ids']) == len(solution['nodes'])


def test_quote_ready_rechecks_price_and_rule_bindings_on_read(monkeypatch):
    from services.ntt import domain, rule_store
    deal, book = approved(monkeypatch); snapshot = release.prepare(deal, book)
    class Cursor:
        def execute(self, *args): pass
        def fetchone(self):
            return (str(uuid.uuid4()), deal['revision'], release.signature(snapshot), datetime.now(timezone.utc), 'reconciled', {'quote_id': 'CPQ-1'}, snapshot)
    monkeypatch.setattr(rule_store, 'current', lambda *args: book)
    assert release.summary(Cursor(), 'org', 'workspace', deal)['quote_ready']
    monkeypatch.setattr(domain, 'price', lambda _: {**priced(), 'monthly': 999})
    assert not release.summary(Cursor(), 'org', 'workspace', deal)['quote_ready']


def test_billing_does_not_ignore_commitments_starting_or_expiring_during_period(monkeypatch):
    released = record(monkeypatch); billing = billing_snapshot()
    billing['commitments'] = [{'id': 'future-ri', 'subscription_id': 'subscription-1', 'quantity': 3,
                               'starts_at': '2026-10-20', 'expires_at': '2027-10-20'}]
    result = billing_delta.calculate(released, billing, '2026-10-16')
    assert result['status'] == 'blocked' and not result['active_commitments'] and result['period_commitments']
    billing['commitments'] = [{'id': 'expiring-ri', 'subscription_id': 'subscription-1', 'quantity': 1,
                               'starts_at': '2025-10-20', 'expires_at': '2026-10-20'}]
    result = billing_delta.calculate(released, billing, '2026-10-16')
    assert result['status'] == 'blocked' and any('post-expiry rate' in message for message in result['blockers'])
