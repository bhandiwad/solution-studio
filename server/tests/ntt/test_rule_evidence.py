from copy import deepcopy
from datetime import date

import pytest

from services.ntt.builder import imported_rules
from services.ntt import rule_evidence, rule_references
from services.ntt.rules import evaluate


TODAY = date(2026, 10, 16)
GUEST_OS = 'Red Hat Enterprise Linux 9 (64-bit)'


def solution():
    return {'name': 'Scoped evidence', 'brief': 'Two application VMs', 'mode': 'dedicated',
            'platform': 'openshift_virtualization', 'region': 'Mumbai', 'term': 36, 'discount': 0,
            'pricebook': 'NTT-DPC-PLANNING-2026-10-15', 'answers': {}, 'evidence': {},
            'facts': {'vm_count': 2, 'platform_version': '4.18.3', 'backup_version': '9.2.1'},
            'workloads': [{'id': 'source-a', 'guest_os': GUEST_OS, 'vcpu': 2, 'ram_gib': 8},
                          {'id': 'source-b', 'guest_os': GUEST_OS, 'vcpu': 2, 'ram_gib': 8}],
            'nodes': [
                {'id': 'intake-1', 'sku': 'vm-s', 'quantity': 1, 'zone': 'Primary', 'position': {'x': 0, 'y': 0}},
                {'id': 'intake-2', 'sku': 'vm-s', 'quantity': 1, 'zone': 'Primary', 'position': {'x': 5, 'y': 5}},
                {'id': 'workers', 'sku': 'dpc-host', 'quantity': 3, 'zone': 'Primary'},
                {'id': 'backup', 'sku': 'dpc-rubrik', 'quantity': 1, 'zone': 'Primary'},
            ], 'edges': [{'id': 'backup-edge', 'source': 'intake-1', 'target': 'backup', 'kind': 'backup', 'label': 'Protect'}],
            'management': {'profile': 'ntt_dpc', 'production': True,
                           'nodes': {'workers': {'role': 'worker'}, 'backup': {'role': 'backup'}},
                           'attestations': {}}}


def published(ident):
    rule = deepcopy(next(rule for rule in imported_rules() if rule['id'] == ident))
    rule.update(owner='Platform policy owner', review_due='2027-01-01', review_note='Reviewed policy source and approved contractual scope.')
    return rule


def reference(ident):
    scope = {'target': 'openshift_virtualization', 'profile': 'ntt_dpc', 'regions': ['Mumbai'],
             'platform_version': '4.18.3', 'max_hosts': 3, 'max_vms': 2}
    if ident == 'OCV-003':
        scope['guest_os'] = [GUEST_OS]
    else:
        scope.update(backup_product='rubrik', backup_version='9.2.1')
    return {'id': 'support-reference-1', 'source': 'Policy test fixture support matrix revision 1',
            'reviewed_on': '2026-10-01', 'expires_on': '2026-12-31', 'scope': scope}


def review(rule, design, **overrides):
    result = {'actor': 'reviewer-1', 'role': __import__('services.ntt.review_tasks', fromlist=['owner']).owner(rule), 'status': 'satisfied',
              'note': 'Reviewed exact selected products and versions against the recorded source.',
              'valid_until': '2026-12-31', 'binding': rule_evidence.binding(rule, design)}
    result.update(overrides)
    return result


def test_evidence_survives_display_rename_layout_and_array_order_only():
    rule, design = published('OCV-003'), solution()
    record = review(rule, design)
    changed = deepcopy(design)
    changed['name'] = 'Renamed opportunity'
    changed['nodes'].reverse()
    changed['nodes'][-1]['position'] = {'x': 700, 'y': 300}
    changed['evidence']['another-rule'] = {'note': 'Unrelated review record'}
    assert rule_evidence.inspect(record, rule, changed, as_of=TODAY)['status'] == 'current'


@pytest.mark.parametrize('change', [
    lambda s: s['nodes'][0].update(quantity=2),
    lambda s: s['facts'].update(platform_version='4.19.0'),
    lambda s: s['workloads'][0].update(guest_os='Windows Server 2022'),
    lambda s: s.update(region='Bangalore'),
    lambda s: s['edges'][0].update(kind='traffic'),
])
def test_evidence_is_stale_after_technical_inputs_change(change):
    rule, design = published('OCV-003'), solution()
    record = review(rule, design)
    change(design)
    assert rule_evidence.inspect(record, rule, design, as_of=TODAY)['status'] == 'stale'


def test_evidence_expires_and_rule_changes_invalidate_it():
    rule, design = published('OCV-003'), solution()
    record = review(rule, design, valid_until='2026-10-15')
    assert rule_evidence.inspect(record, rule, design, as_of=TODAY)['status'] == 'expired'
    record['valid_until'] = TODAY.isoformat()
    assert rule_evidence.inspect(record, rule, design, as_of=TODAY)['status'] == 'current'
    rule['review_note'] = 'A changed approved policy source.'
    assert rule_evidence.inspect(record, rule, design, as_of=TODAY)['status'] == 'stale'


def test_unknown_applicability_cannot_be_turned_into_a_pass_by_evidence():
    rule, design = published('LIC-003'), solution()
    design['evidence'][rule['id']] = review(rule, design)
    result = evaluate(design, [rule], as_of=TODAY)[0]
    assert result['applicability']['status'] == 'unknown'
    assert result['status'] == result['gate_status'] == 'unknown'
    assert 'application_inventory_complete' in result['missing']


@pytest.mark.parametrize('ident', ['OCV-003', 'OCV-009'])
def test_exact_published_compatibility_reference_is_reusable(ident):
    rule, design = published(ident), solution()
    rule['reference_records'] = [reference(ident)]
    assert rule_references.match(rule, design, as_of=TODAY)['id'] == 'support-reference-1'
    result = evaluate(design, [rule], as_of=TODAY)[0]
    assert result['status'] == result['gate_status'] == 'satisfied'
    assert result['assurance']['reference']['id'] == 'support-reference-1'


@pytest.mark.parametrize('ident', ['OCV-003', 'OCV-009'])
@pytest.mark.parametrize('change', [
    lambda s: s.update(platform='aws'),
    lambda s: s.update(region='Bangalore'),
    lambda s: s['facts'].update(platform_version='4.19.0'),
    lambda s: s['nodes'][2].update(quantity=4),
    lambda s: s['nodes'][0].update(quantity=2),
    lambda s: s['management'].update(profile='unreviewed_profile'),
])
def test_reference_rejects_design_outside_recorded_scope(ident, change):
    rule, design = published(ident), solution()
    rule['reference_records'] = [reference(ident)]
    change(design)
    assert rule_references.match(rule, design, as_of=TODAY) is None


@pytest.mark.parametrize('ident', ['OCV-003', 'OCV-009'])
def test_reference_expiry_and_future_review_are_not_current(ident):
    rule, design = published(ident), solution()
    item = reference(ident)
    rule['reference_records'] = [item]
    item['expires_on'] = '2026-10-15'
    assert rule_references.match(rule, design, as_of=TODAY) is None
    item.update(reviewed_on='2026-10-17', expires_on='2026-12-31')
    assert rule_references.match(rule, design, as_of=TODAY) is None


def test_guest_reference_needs_exact_guest_versions_and_complete_inventory():
    rule, design = published('OCV-003'), solution()
    rule['reference_records'] = [reference('OCV-003')]
    design['workloads'][0]['guest_os'] = 'Red Hat Enterprise Linux 8 (64-bit)'
    assert rule_references.match(rule, design, as_of=TODAY) is None
    design = solution()
    design['workloads'].pop()
    assert rule_references.match(rule, design, as_of=TODAY) is None


def test_backup_reference_needs_exact_product_and_version():
    rule, design = published('OCV-009'), solution()
    rule['reference_records'] = [reference('OCV-009')]
    design['facts']['backup_version'] = '9.3.0'
    assert rule_references.match(rule, design, as_of=TODAY) is None
    design = solution()
    design['nodes'][3]['sku'] = 'backup'
    assert rule_references.match(rule, design, as_of=TODAY) is None


@pytest.mark.parametrize('extra', [
    {'sku': 'backup'},
    {'sku': 'custom', 'template_sku': 'NTT-BKP-CV-LIC-FET'},
    {'sku': 'NTT-BKP-CV-LIC-FET'},
])
def test_single_product_reference_does_not_certify_mixed_backup_products(extra):
    rule, design = published('OCV-009'), solution()
    rule['reference_records'] = [reference('OCV-009')]
    design['nodes'].append({'id': 'another-backup', 'quantity': 1, 'zone': 'Primary', **extra})
    assert rule_references.match(rule, design, as_of=TODAY) is None


def test_stale_platform_attestation_cannot_supply_reference_version():
    rule, design = published('OCV-009'), solution()
    rule['reference_records'] = [reference('OCV-009')]
    design['facts'].pop('platform_version')
    design['management']['attestations']['backup_support'] = {
        'status': 'stale', 'scope_fingerprint': 'old', 'fields': {'platform_version': '4.18.3'}}
    assert rule_references.match(rule, design, as_of=TODAY) is None


@pytest.mark.parametrize('ident', ['LIC-003', 'LIC-005', 'LIC-006', 'ORA-001', 'OCP-005'])
def test_guest_or_backup_reference_cannot_certify_unrelated_licensing(ident):
    rule, design = published(ident), solution()
    rule['reference_records'] = [reference('OCV-003'), {**reference('OCV-009'), 'id': 'backup-reference'}]
    assert rule_references.match(rule, design, as_of=TODAY) is None


def test_reference_does_not_publish_an_unowned_policy():
    rule, design = published('OCV-003'), solution()
    rule['owner'] = ''
    rule['reference_records'] = [reference('OCV-003')]
    result = evaluate(design, [rule], as_of=TODAY)[0]
    assert result['gate_status'] == 'unknown'
    assert any(issue['kind'] == 'policy' for issue in result['assurance']['issues'])
