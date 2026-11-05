from copy import deepcopy
from decimal import Decimal

import pytest

from services.ntt import builder, catalog, domain, dpc, management, rule_commercial as commercial


def solution():
    raw = domain.new_solution('Governed commercial calculation', 'dedicated', '4 VMs, 1 TB storage, backup, no DR')
    template = deepcopy(next(node for node in raw['nodes'] if catalog.is_vm(node['sku'])))
    raw['nodes'] = [node for node in raw['nodes'] if not catalog.is_vm(node['sku'])]
    raw['workloads'] = []
    for index in range(4):
        raw['nodes'].append({**deepcopy(template), 'id': f'intake-{index + 1}', 'quantity': 1})
        raw['workloads'].append({'id': f'workload-{index + 1}', 'name': f'App {index + 1}', 'vcpu': 4, 'ram_gib': 16,
                                 'disk_gib': 100, 'source_row': index + 2, 'guest_os': 'Red Hat Enterprise Linux 9 (64-bit)',
                                 'environment': 'production', 'environment_status': 'reported', 'cluster_label': 'Primary'})
    raw['intake'] = {'source': 'RVTools'}
    return dpc.activate(raw)


def run(ident, value, **parameters):
    rule = next(rule for rule in builder.imported_rules() if rule['id'] == ident)
    effective = {spec['key']: spec['default'] for spec in commercial.PARAMETER_SCHEMAS.get(ident, [])}
    return commercial.REGISTRY[ident](rule, value, {**effective, **parameters})


def role_nodes(value, role):
    return [node for node in value['nodes'] if value['management']['nodes'].get(node['id'], {}).get('role') == role]


def test_origin_is_recorded_by_compiler_and_survives_deterministic_recompile():
    value = solution()
    before = deepcopy(value)
    assert value == dpc.materialize(value)
    assert run('GOV-007', value)['status'] == 'satisfied'
    result = run('COM-003', value)
    assert result['status'] == 'satisfied'
    assert all(row['required'] == row['purchased'] and row['leftover'] == 0 for row in result['calculation']['lines'])
    assert value == before
    price_with_origins = domain.price(value)
    for entry in value['management']['nodes'].values():
        entry.pop('origin', None)
    assert domain.price(value) == price_with_origins
    assert run('GOV-007', value)['status'] == 'unknown'
    assert all('origin' not in entry for entry in value['management']['nodes'].values())


def test_lineage_context_tracks_commercial_identity_but_not_canvas_position():
    value = solution()
    host = role_nodes(value, 'worker')[0]
    host['position'] = {'x': 100, 'y': 100}
    assert run('GOV-007', value)['status'] == 'satisfied'
    host['quantity'] = 2
    result = run('GOV-007', value)
    assert result['status'] == 'unknown' and 'server_origin:' + host['id'] in result['missing']
    assert not result['reviewable_missing']


def test_custom_unsourced_line_never_gets_posthoc_trace_from_evaluator():
    value = solution()
    value['nodes'].append({'id': 'new-extra', 'sku': 'custom', 'quantity': 1, 'zone': 'Primary', 'label': 'Unmapped'})
    before = deepcopy(value)
    assert 'server_origin:new-extra' in run('GOV-007', value)['missing']
    assert value == before


def test_buyable_unit_check_reruns_actual_host_failure_placement():
    value = solution()
    for host in role_nodes(value, 'worker')[1:]:
        value['nodes'].remove(host)
    result = run('COM-003', value)
    assert result['status'] == 'violated'
    assert 'post_rounding_placement' in result['calculation']['failures']


def test_global_service_values_require_scope_confirmation_or_individual_profiles():
    value = solution()
    value['facts'].pop('uniform_service_scope',None)
    value['facts'].update(business_service='Loan origination', service_owner='Application owner', criticality_tier='T2')
    result = run('GOV-001', value)
    assert result['status'] == 'unknown' and 'uniform_service_scope' in result['missing']
    value['facts']['uniform_service_scope'] = True
    assert run('GOV-001', value)['status'] == 'satisfied'
    value['facts'].pop('uniform_service_scope')
    value['workload_inputs'] = {f'intake-{i+1}': {'business_service': 'Loan origination', 'service_owner': 'App owner', 'criticality_tier': 'T2'} for i in range(4)}
    assert run('GOV-001', value)['status'] == 'satisfied'


def test_rehost_assumption_is_not_applied_and_retired_workload_cannot_be_quoted():
    value = solution()
    before = deepcopy(value)
    result = run('GOV-003', value)
    assert result['calculation']['workloads'][0]['default_status'] == 'assumed_not_applied'
    assert value == before
    value['facts'].update(migration_approach='retire', uniform_migration_approach=True)
    assert run('GOV-003', value)['status'] == 'violated'
    value['facts']['migration_approach'] = 'rehost'
    assert run('GOV-003', value)['status'] == 'satisfied'


def test_rvtools_allocations_are_not_measured_demand():
    value = solution()
    result = run('GOV-004', value)
    assert {row['evidence_type'] for row in result['calculation']['workloads']} == {'allocated'}
    assert result['missing'] == ['uniform_sizing_evidence']
    value['intake']['source'] = 'migration_inventory'
    value['migration'] = {'source_estate': {'input_format': 'rvtools'}}
    assert {row['evidence_type'] for row in run('GOV-004', value)['calculation']['workloads']} == {'allocated'}
    value['facts'].update(uniform_sizing_evidence=True, sizing_evidence_type='allocated')
    assert run('GOV-004', value)['status'] == 'satisfied'


def test_measurement_duration_and_peak_are_computed_not_merely_acknowledged():
    value = solution()
    value['intake'] = {}
    value['facts'].update(uniform_sizing_evidence=True, sizing_evidence_type='measured', measurement_days=14, measurement_includes_peak=True)
    assert run('GOV-004', value)['status'] == 'violated'
    assert run('GOV-004', value, min_measurement_days=7)['status'] == 'satisfied'
    value['facts'].pop('measurement_includes_peak')
    assert run('GOV-004', value, min_measurement_days=7)['status'] == 'unknown'


def test_zero_rpo_is_valid_and_does_not_return_to_question_queue():
    value = solution()
    value['facts'].update(criticality_tier='T1', rpo_minutes=0, rto_minutes=60)
    assert run('GOV-005', value)['status'] == 'satisfied'
    result = run('GOV-010', value, questions_per_turn=10)
    assert all(row['field'] != 'rpo_minutes' for row in result['calculation']['proposed_next_questions'])
    assert len(run('GOV-010', value, questions_per_turn=2)['calculation']['proposed_next_questions']) == 2


def test_catalog_availability_not_inferred_from_region_label_or_confirmation():
    value = solution()
    value['facts'].update(target_region_confirmed=True, data_residency='India', residency_scope_confirmed=True)
    result = run('GOV-002', value)
    assert result['status'] == 'unknown' and any(key.startswith('catalog_region:') for key in result['missing'])
    assert result['reviewable_missing'] == result['missing']
    value['facts'].pop('target_region_confirmed')
    result = run('GOV-002', value)
    assert 'target_region_confirmed' in result['missing']
    assert 'target_region_confirmed' not in result['reviewable_missing']
    value['nodes'] = []
    assert 'customer_bom' in run('GOV-002', value)['missing']


def test_known_catalog_region_mismatch_cannot_be_reviewed_away(monkeypatch):
    value = solution()
    value['facts'].update(target_region_confirmed=True, data_residency='India', residency_scope_confirmed=True)
    items = deepcopy(catalog.items_for(value['pricebook']))
    for item in items.values():
        item['regions'] = ['Chennai']
    monkeypatch.setattr(catalog, 'items_for', lambda _: items)
    from services.ntt.rules import evaluate
    policy = next(rule for rule in builder.imported_rules() if rule['id'] == 'GOV-002')
    result = evaluate(value, [policy])[0]
    assert result['status'] == 'violated'
    assert result['review_ready'] is False
    assert result['calculation']['unavailable']


@pytest.mark.parametrize('ident', ['GOV-006', 'COM-008', 'COM-009'])
def test_client_release_or_approval_claims_cannot_satisfy_authoritative_context(ident):
    value = solution()
    value.update(quote_ready=True, release_state='released', approvals={'finance': True})
    result = run(ident, value)
    assert result['status'] == 'unknown' and not result['reviewable_missing']


def test_finance_tax_confirmation_requires_scoped_review_not_boolean():
    value = solution()
    value['facts'].update(billing_country='IN', billing_tax_confirmed=True)
    result = run('COM-007', value)
    assert result['status'] == 'unknown'
    assert result['missing'] == result['reviewable_missing'] == ['finance_billing_tax_policy']
    assert Decimal(result['calculation']['monthly']['gst']) == (Decimal(str(domain.price(value)['monthly'])) * Decimal('.18')).quantize(Decimal('.01'))
    value['facts']['billing_country'] = 'US'
    assert run('COM-007', value)['status'] == 'unknown'
    assert not run('COM-007', value)['reviewable_missing']


def test_unpriced_lines_are_not_resolved_by_finance_tax_review():
    value = solution()
    value['facts']['billing_country'] = 'IN'
    value['nodes'].append({'id': 'unpriced', 'sku': 'custom', 'quantity': 1, 'zone': 'Primary', 'label': 'Unpriced'})
    result = run('COM-007', value)
    assert 'complete_ex_tax_pricing' in result['missing'] and 'complete_ex_tax_pricing' not in result['reviewable_missing']


def test_margin_needs_approved_cost_not_selling_floor(monkeypatch):
    value = solution()
    assert run('COM-006', value)['status'] == 'unknown'
    book = deepcopy(catalog.items_for(value['pricebook']))
    for item in book.values():
        if item.get('price') is not None:
            item.update(cost_price=item['price'] * .8, cost_status='approved', cost_currency='USD')
    monkeypatch.setattr(catalog, 'items_for', lambda *_: book)
    assert 'finance_margin_threshold' in run('COM-006', value)['missing']
    assert run('COM-006', value, min_margin_pct=10)['status'] == 'satisfied'
    result = run('COM-006', value, min_margin_pct=25)
    assert result['status'] == 'violated' and result['calculation']['approval_required'] is True
    assert not result['reviewable_missing']


def test_budget_parameter_changes_outcome_without_removing_requirements():
    value = solution()
    monthly = domain.price(value)['monthly']
    value['facts'].update(budget_monthly=monthly / 1.03, budget_currency='USD')
    before = deepcopy(value)
    assert run('COM-012', value, budget_tolerance_pct=5)['status'] == 'not_applicable'
    result = run('COM-012', value, budget_tolerance_pct=1)
    assert result['status'] == 'unknown' and result['calculation']['over_tolerance'] is True
    assert value == before
    value['facts']['budget_currency'] = 'INR'
    assert run('COM-012', value)['missing'] == ['budget_fx_rate']


def test_missing_commitment_catalog_does_not_invent_term_discount():
    result = run('COM-005', solution())
    assert result['status'] == 'not_applicable' and result['calculation']['options'] == []


def test_lifecycle_month_end_and_known_expiry_are_not_waived_by_review():
    value = solution()
    value['facts']['go_live_date'] = '2028-02-29'
    value['term'] = 12
    value['workloads'][0]['guest_os'] = 'Microsoft Windows Server 2016 (64-bit)'
    result = run('GOV-013', value)
    assert result['calculation']['contract_end'] == '2029-02-28'
    assert result['status'] == 'violated' and 'intake-1' in result['calculation']['support_ends_in_term']


def test_claims_compare_fresh_calculations_not_cached_baseline(monkeypatch):
    value = solution()
    value['facts'].update(savings_claim_scope='platform_licensing', savings_claim_product='vvf', savings_claim_percent=30)
    monkeypatch.setattr(commercial, '_comparison', lambda _: {'licensing': {'benefit': {'scenarios': [{'product': 'vvf', 'savings_percent': '20.00'}]}}})
    assert run('COM-011', value)['status'] == 'violated'
    value['facts']['savings_claim_percent'] = 20
    result = run('COM-011', value)
    assert result['status'] == 'unknown' and result['reviewable_missing'] == ['proposal_improvement_trace_and_claim_scope']
    assert run('COM-010', value)['missing'] == ['target_alternative_boms']


def test_current_cost_scope_never_becomes_an_unsupported_savings_claim():
    value = solution()
    value['facts'].update(annual_current_cost_inr=42000000, current_cost_currency='INR', current_cost_categories=['hardware', 'operations'])
    assert run('COM-013', value)['status'] == 'unknown'
    value['facts']['current_cost_scope_confirmed'] = True
    result = run('COM-013', value)
    assert result['status'] == 'satisfied'
    assert result['calculation']['comparison_status'] == 'not_yet_like_for_like' and result['calculation']['savings_claim'] is None


def test_cost_increase_is_verified_as_signed_savings_without_hiding_it(monkeypatch):
    from services.ntt.rules import validate_facts
    value = solution()
    value['facts'].update(validate_facts({'savings_claim_scope': 'platform_licensing',
                                         'savings_claim_product': 'vvf', 'savings_claim_percent': -14.54}))
    monkeypatch.setattr(commercial, '_comparison', lambda _: {'licensing': {'benefit': {
        'scenarios': [{'product': 'vvf', 'savings_percent': '-14.54'}]}}})
    result = run('COM-011', value)
    assert result['status'] == 'unknown'
    assert result['missing'] == ['proposal_improvement_trace_and_claim_scope']
    assert result['calculation']['claimed_percent'] == -14.54
    value['facts']['savings_claim_percent'] = 14.54
    assert run('COM-011', value)['status'] == 'violated'
    with pytest.raises(ValueError):
        validate_facts({'vm_count': -1})
    with pytest.raises(ValueError):
        validate_facts({'savings_claim_percent': 101})


def test_bundle_dependencies_never_double_charge_included_child(monkeypatch):
    value = solution()
    parent, child = role_nodes(value, 'firewall')[0], role_nodes(value, 'api_load_balancer')[0]
    value['management']['nodes'][child['id']]['cost_treatment'] = 'catalog'
    book = deepcopy(catalog.items_for(value['pricebook']))
    book[parent['sku']]['requires'] = [book[child['sku']]['sku']]
    book[parent['sku']]['includes'] = [book[child['sku']]['sku']]
    value['edges'].append({'id': 'explicit-bundle', 'source': parent['id'], 'target': child['id']})
    monkeypatch.setattr(catalog, 'items_for', lambda *_: book)
    result = run('COM-002', value)
    assert result['status'] == 'violated' and child['id'] in result['calculation']['double_charged']
    value['management']['nodes'][child['id']]['cost_treatment'] = 'included'
    assert child['id'] not in run('COM-002', value)['calculation']['double_charged']
