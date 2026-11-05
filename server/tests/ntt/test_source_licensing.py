"""Imported entitlements must not become invented renewals or target VMware SKUs."""
from copy import deepcopy
from decimal import Decimal
import json
from pathlib import Path

import pytest

from services.ntt import cost_explorer, domain, migration_design
from services.ntt.intake import estate_fingerprint
from services.ntt.source_licensing import build_bom, baseline as resolve_baseline, renewal_retention
from test_migration_economics import baseline

FIXTURES = Path(__file__).with_name('fixtures')


def source_design(name='rvtools_42_workloads.json'):
    fixture = json.loads((FIXTURES / name).read_text())
    result = baseline()
    if 'source_estate' in fixture:
        source = fixture['source_estate']
    else:
        source = result['migration']['source_estate']
        source['license_inventory'] = fixture['license_inventory']
        source['fingerprint'] = estate_fingerprint(source)
    result['migration']['source_estate'] = source
    return result


def calculate(design=None, **settings):
    return migration_design.prepare(design or source_design(), {'settings': {
        'target': 'ntt_dpc', 'comparison_scope': 'platform_licensing',
        'source_product': 'imported', 'use_planning_defaults': True, **settings}},
        actor='architect', role='architect', confirmed_at='2026-10-16T12:00:00Z')


def test_legacy_export_keeps_inventory_context_but_compares_future_renewal_alternatives():
    original = source_design(); before = deepcopy(original)
    candidate, result = calculate(original)
    scenario = result['licensing']['scenarios'][0]
    bom = result['licensing']['source_inventory_bom']
    assert [row['product'] for row in result['licensing']['scenarios']] == ['vvf', 'vcf']
    assert result['licensing']['baseline']['kind'] == 'legacy_renewal'
    assert result['settings']['source_product'] == 'imported'
    assert scenario['product'] == 'vvf' and scenario['status'] == 'planning_estimate'
    assert scenario['basis'] == 'forward_renewal'
    assert bom['purpose'] == 'source_evidence' and bom['included_in_future_costs'] is False
    sphere, center = bom['lines']
    assert [sphere['product'], center['product']] == ['vsphere_enterprise_plus', 'vcenter_standard']
    assert sphere['reported_total'] == sphere['quantity'] == 16 and sphere['reported_used'] == 12
    assert sphere['unit'] == 'CPU licence (up to 32 cores)'
    assert sphere['annual'] == '15808.00' and sphere['replacement_value'] == '63200.00'
    assert center['quantity'] == 1 and center['annual_rate_currency'] == 'EUR'
    assert center['annual'] == '1689.91' and center['replacement_value'] == '6175.00'
    assert bom['annual'] == '17497.91'
    assert scenario['source_annual'] == '71240.40'
    assert result['licensing']['scenarios'][1]['source_annual'] == '133883.90'
    assert bom['replacement_value'] == '69375.00'
    benefit = result['licensing']['benefit']['scenarios'][0]
    assert benefit['source_inventory_bom'] == bom
    assert benefit['horizons'][0]['source_total'] == '213721.20'
    assert benefit['savings_annual'] == '26840.40'
    assert original == before
    assert all('vmware' not in str(node.get('sku', '')).lower() for node in candidate['nodes'])
    assert all(line.get('product') not in ('vvf', 'vcf') for line in result['target']['licensing']['lines'])


def test_unknown_legacy_setting_resolves_renewals_and_explicit_selection_stays_selected():
    _, result = calculate(source_product='unknown')
    assert [row['product'] for row in result['licensing']['scenarios']] == ['vvf', 'vcf']
    _, renewed = calculate(source_product='vvf')
    assert [row['product'] for row in renewed['licensing']['scenarios']] == ['vvf']
    assert 'source_bom' not in renewed['licensing']['scenarios'][0]
    _, both = calculate(source_product='renewals')
    assert [row['product'] for row in both['licensing']['scenarios']] == ['vvf', 'vcf']


def test_strict_imported_retirement_accepts_explicit_evidence_and_rates_stay_scenario_scoped():
    _, result = calculate(use_planning_defaults=False, source_retention='none', retention_evidence='Confirmed contract retirement.',
        fx={'from_currency': 'EUR', 'to_currency': 'USD', 'rate': '1.1', 'as_of': '2026-10-16', 'version': '1', 'evidence': 'Planning FX'})
    assert result['licensing']['scenarios'][0]['retained_annual'] == '0.00'
    assert result['licensing']['scenarios'][0]['source_annual'] == '71240.40'
    _, modern = calculate(source_design('rvtools_85_workloads.json'), source_rates={'vvf': {'rate': ''}})
    assert modern['licensing']['scenarios'][0]['source_bom']['lines'][0]['annual'] == '61063.20'


def test_new_85_vm_export_prices_lines_without_claiming_overlapping_inventory_savings():
    original = source_design('rvtools_85_workloads.json'); before = deepcopy(original)
    candidate, result = calculate(original)
    scenario = result['licensing']['scenarios'][0]; bom = scenario['source_bom']
    assert result['source']['summary']['workloads'] == 85
    assert result['source']['selected_summary']['vcpu'] == 348
    assert [r['product'] for r in bom['lines']] == ['vvf', 'vcf', 'vsan', 'vcenter_standard']
    assert [r['quantity'] for r in bom['lines'][:2]] == [288, 224]
    assert bom['lines'][1]['reported_used'] == 168
    assert bom['lines'][0]['annual'] == '61063.20'
    assert bom['lines'][1]['annual'] == '89255.94'
    assert bom['lines'][2]['quantity'] is None and bom['lines'][2]['annual'] == '0.00'
    assert bom['lines'][3]['annual'] == '0.00'
    assert bom['priced_subtotal'] == '150319.14'
    assert bom['status'] == 'incomplete' and bom['annual'] is None
    assert scenario['source_annual'] is None and scenario['savings_annual'] is None
    assert 'separately maintained' in ' '.join(bom['issues'])
    assert original == before
    assert candidate['facts']['vm_count'] == 85
    assert result['quote_ready'] is False


def test_clean_110_vm_export_uses_disjoint_cluster_allocations_without_manual_override():
    original = source_design('rvtools_110_workloads.json'); before = deepcopy(original)
    candidate, result = calculate(original, consolidate_clusters=False)
    scenario = result['licensing']['scenarios'][0]; bom = scenario['source_bom']
    assert result['source']['selected_summary']['workloads'] == 110
    assert result['source']['selected_summary']['vcpu'] == 516
    assert bom['allocation']['status'] == 'reported_disjoint'
    assert {(r['cluster'], r['product'], r['physical_cores']) for r in bom['allocation']['rows']} == {
        ('CL-Prod', 'vcf', 240), ('CL-NonProd', 'vvf', 96)}
    assert bom['issues'] == [] and bom['annual'] == '115985.76'
    assert scenario['status'] == 'planning_estimate'
    assert result['target']['licensing']['node_counts']['primary']['worker'] == 6
    assert result['target']['licensing']['node_counts']['primary']['management_host'] == 3
    assert scenario['target_annual'] == '76000.00'
    assert scenario['savings_annual'] == '39985.76'
    assert result['licensing']['benefit']['scenarios'][0]['horizons'][0]['savings_total'] == '119957.28'
    assert result['source']['core_count']['value'] == 336
    assert result['source']['core_count']['status'] == 'reported'
    assert not result['source']['discrepancies']
    assert 'source_inventory_evidence' not in result['settings']
    assert original == before and result['quote_ready'] is False
    assert candidate['facts']['vm_count'] == 110
    assert cost_explorer.calculate(candidate)['platform_licensing']['source_annual'] == '115985.76'
    _, consolidated = calculate(original, consolidate_clusters=True)
    assert consolidated['target']['licensing']['node_counts']['primary']['worker'] == 4
    assert consolidated['licensing']['scenarios'][0]['target_annual'] == '64000.00'
    assert consolidated['licensing']['scenarios'][0]['savings_annual'] == '51985.76'
    assert consolidated['licensing']['benefit']['scenarios'][0]['horizons'][0]['savings_total'] == '155957.28'


def test_quantity_confirmation_allows_planning_total_without_rewriting_source_or_approving_quote():
    source = source_design('rvtools_85_workloads.json')
    original = deepcopy(source['migration']['source_estate'])
    _, result = calculate(source, source_inventory_evidence='Commercial inventory review: both subscription pools are separately paid, including spare entitlement.')
    scenario = result['licensing']['scenarios'][0]
    assert scenario['source_annual'] == '150319.14'
    assert scenario['status'] == 'planning_estimate'
    assert source['migration']['source_estate'] == original
    assert result['source']['core_count']['value'] == 288
    assert result['source']['core_count']['status'] == 'reported'
    assert not result['source']['discrepancies']  # RVTools numeric columns are authoritative.
    assert result['quote_ready'] is False


def test_partial_migration_retains_all_renewal_cores_not_a_fraction_of_vms():
    design = source_design()
    _, result = calculate(design, selected_workload_ids=[design['migration']['source_estate']['workloads'][0]['id']])
    for row in result['licensing']['scenarios']:
        assert row['retained_licensed_cores'] == 336
        assert row['retained_annual'] == row['source_annual']
        assert Decimal(row['savings_annual']) == -Decimal(row['target_annual'])


def test_explicit_retained_commitments_are_never_replaced_by_zero():
    for settings in ({'source_retention': 'all'}, {'retained_licensed_cores': 336}):
        _, result = calculate(**settings, retention_evidence='Existing source commitment continues.')
        row = result['licensing']['scenarios'][0]
        assert row['retained_annual'] == row['source_annual']
    _, retired = calculate(source_retention='none', retention_evidence='Entire source contract retires at renewal.')
    assert retired['licensing']['scenarios'][0]['retained_annual'] == '0.00'
    with pytest.raises(ValueError):
        calculate(source_retention='none')


@pytest.mark.parametrize('patch', [
    {'source_retention': 'none', 'retained_licensed_cores': 336},
    {'source_retention': 'all', 'retained_licensed_cores': 0},
    {'source_retention': 'all', 'retained_licensed_cores': 32},
    {'retained_licensed_cores': 1}, {'retained_licensed_cores': 15},
])
def test_renewal_retention_rejects_conflicting_or_subminimum_commitments(patch):
    with pytest.raises(ValueError, match='disagree|at least 16'):
        renewal_retention({'value': 336}, {**patch, 'retention_evidence': 'Saved commitment scope'}, planning=True)


@pytest.mark.parametrize('patch,expected', [
    ({'source_retention': 'none', 'retained_licensed_cores': 0}, 0),
    ({'source_retention': 'all', 'retained_licensed_cores': 336}, 336),
    ({'retained_licensed_cores': 16}, 16),
])
def test_renewal_retention_accepts_consistent_scope_and_processor_minimum(patch, expected):
    value, provenance, _ = renewal_retention({'value': 336}, {**patch, 'retention_evidence': 'Reviewed commitment scope'})
    assert value == expected and provenance == 'manual'


def test_separately_maintained_vcenter_has_incremental_support_only_when_selected():
    _, result = calculate(source_design('rvtools_85_workloads.json'), source_vcenter_separate=True,
                          source_inventory_evidence='Separate subscription pools and standalone vCenter maintenance.')
    bom = result['licensing']['scenarios'][0]['source_bom']
    assert bom['lines'][-1]['cost_basis'] == 'legacy_support'
    assert bom['lines'][-1]['annual'] == '1689.91'
    assert bom['annual'] == '152009.05'


def test_cost_explorer_normalizes_legacy_imported_to_vvf_and_never_adds_historical_support():
    candidate, assessment = calculate()
    before = domain.price(candidate)
    result = cost_explorer.calculate(candidate)
    assert result['inputs']['source_product'] == 'vvf'
    assert result['platform_licensing']['source_annual'] == '71240.40'
    assert Decimal(result['summary']['savings_total'])+Decimal(result['summary']['target_one_time']) == Decimal(assessment['licensing']['benefit']['scenarios'][0]['horizons'][0]['savings_total'])
    assert domain.price(candidate) == before
    selected = cost_explorer.calculate(candidate, {'source_product': 'vcf'})
    assert selected['inputs']['source_product'] == 'vcf'
    assert selected['platform_licensing']['source_annual'] == '133883.90'


@pytest.mark.parametrize('patch', [
    {'name': 'VMware vSphere 8 Standard'}, {'metric': 'cpuCore'}, {'name': 'Unknown hypervisor'},
])
def test_nonmatching_source_inventory_does_not_silently_become_epl_renewals(patch):
    source = source_design()['migration']['source_estate']
    source['license_inventory']['licenses'][0].update(patch)
    assert resolve_baseline(source, {'source_product': 'imported'})['kind'] == 'imported_inventory'


def test_automatic_renewal_requires_vmware_source_and_both_legacy_products():
    source = source_design()['migration']['source_estate']
    source['source_type'] = 'private_cloud'
    assert resolve_baseline(source, {'source_product': 'imported'})['kind'] == 'imported_inventory'
    source['source_type'] = 'vmware'
    source['license_inventory']['licenses'] = source['license_inventory']['licenses'][:1]
    assert resolve_baseline(source, {'source_product': 'imported'})['kind'] == 'imported_inventory'


def test_legacy_core_discrepancy_keeps_future_cost_unknown_and_source_inventory_unchanged():
    design = source_design()
    source = design['migration']['source_estate']
    for host in source['hosts']:
        host.update(cores_per_socket=56, physical_cores=112)
    source['fingerprint'] = estate_fingerprint(source)
    original = deepcopy(source)
    _, result = calculate(design)
    assert result['source']['core_count']['value'] is None
    assert result['source']['core_count']['reported_value'] == 672
    assert result['source']['core_count']['proposed_value'] == 336
    assert all(row['source_annual'] is None and row['savings_annual'] is None for row in result['licensing']['scenarios'])
    assert result['licensing']['source_inventory_bom']['annual'] == '17497.91'
    assert source == original
    assert 'enabled core count' in ' '.join(result['source']['discrepancies'])


def test_full_tco_uses_future_renewal_once_and_custom_renewal_rate_is_respected():
    _, result = calculate(comparison_scope='full_tco', source_product='vcf', source_rates={
        'vcf': {'rate': '300', 'currency': 'USD', 'evidence': 'Customer renewal estimate', 'version': 'quote-1', 'as_of': '2026-10-16'}})
    assert result['licensing']['scenarios'][0]['source_annual'] == '100800.00'
    assert result['tco']['scenarios'][0]['source_platform_annual'] == '100800.00'
    source_categories = sum(Decimal(row['annual']) for row in result['tco']['lines'] if row['side'] == 'source')
    assert Decimal(result['tco']['scenarios'][0]['source_annual']) == source_categories + Decimal('100800.00')
    assert result['licensing']['source_inventory_bom']['annual'] == '17497.91'


@pytest.mark.parametrize('patch', [
    {'name': 'Unknown proprietary licence'}, {'metric': 'vm'}, {'total': None}, {'total': 2.5}, {'used': 17},
])
def test_unknown_products_wrong_metrics_and_invalid_quantities_do_not_become_zero(patch):
    source = source_design()['migration']['source_estate']
    source['license_inventory']['licenses'][0].update(patch)
    result = build_bom(source, {'reporting_currency': 'USD'}, lambda amount, currency: amount)
    assert result['annual'] is None and result['status'] == 'incomplete'


def test_absent_inventory_requires_explicit_renewal_and_quantity_evidence_is_not_freeform_control():
    _, result = calculate(baseline())
    assert result['licensing']['scenarios'][0]['source_annual'] is None
    assert 'No source licences' in ' '.join(result['licensing']['scenarios'][0]['issues'])
    for evidence in ('', 'bad\nvalue', True):
        with pytest.raises(ValueError):
            calculate(source_inventory_evidence=evidence)
