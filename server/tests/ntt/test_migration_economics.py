"""Planning defaults disclose estimates without overriding inventory or quote gates."""
from copy import deepcopy
from decimal import Decimal
import json
from pathlib import Path

import pytest

from services.ntt import domain, migration, migration_design
from services.ntt.intake import estate_fingerprint
from services.ntt.migration_economics import DEFAULTS, VERSION

ROWS = json.loads(Path(__file__).with_name('fixtures').joinpath('rvtools_42_workloads.json').read_text())['workloads']


def baseline(*, inconsistent=False, source_type='vmware', discount=0):
    result = domain.new_solution('Migration economics', 'dedicated', 'Migrate the current estate, no DR')
    result['discount'] = discount
    hosts = [{'id': f'h{i}', 'name': f'Host {i}', 'sockets': 2, 'cores_per_socket': 56 if inconsistent else 28,
              'physical_cores': 112 if inconsistent else 56, 'cpu_model': 'Intel Xeon Gold 6348'} for i in range(6)]
    result['migration'] = {'source_estate': migration.manual_estate(source_type, ROWS, hosts,
                             [{'name': 'Production', 'physical_cores': 336, 'threads': 672}])}
    return result


def assess(solution=None, **settings):
    return migration_design.prepare(solution or baseline(), {'settings': {'use_planning_defaults': True, **settings}},
                                    actor='architect', role='architect', confirmed_at='2026-10-15T12:00:00Z')


def line(result, side, category):
    return next(row for row in result['tco']['lines'] if row['side'] == side and row['category'] == category)


def test_default_tco_reconciles_actual_bom_without_double_counting_subscriptions():
    original = baseline(); snapshot = deepcopy(original)
    candidate, result = assess(original)
    tco = result['tco']; bom = domain.price(candidate)
    assert tco['status'] == 'planning_estimate'
    assert tco['missing_inputs'] == []
    assert tco['target_bom']['complete'] is True
    assert tco['target_bom']['estimated'] is True
    annual = Decimal(str(bom['monthly'])) * 12
    assert Decimal(tco['target_bom']['annual']) == annual
    assert Decimal(tco['target_bom']['annual_non_platform']) + Decimal(tco['target_bom']['annual_platform_subscriptions']) == annual
    assert sum(Decimal(row['annual']) for row in tco['lines'] if row['side'] == 'target') == annual
    assert all(Decimal(scenario['target_annual']) == annual for scenario in tco['scenarios'])
    assert Decimal(line(result, 'target', 'guest_licences')['annual']) > 0
    assert Decimal(line(result, 'target', 'managed_services')['annual']) > 0
    assert len(result['licensing']['scenarios']) == 2
    assert all(s['status'] == 'planning_estimate' for s in result['licensing']['scenarios'])
    assert all(s['target_annual'] == '44400.00' for s in result['licensing']['scenarios'])
    assert result['quote_ready'] is False
    assert original == snapshot
    assert 'fx' not in result['settings'] and 'retained_licensed_cores' not in result['settings']
    assert 'cost_inputs' not in result['settings']


def test_requested_discount_changes_tco_but_not_list_licensing_or_source_baseline():
    _, full = assess()
    candidate, discounted = assess(baseline(discount=10))
    expected = Decimal(str(domain.price(candidate)['monthly'])) * 12
    assert Decimal(discounted['tco']['scenarios'][0]['target_annual']) == expected
    assert discounted['tco']['target_bom']['discount_percent'] == 10
    assert discounted['licensing']['scenarios'] == full['licensing']['scenarios']
    assert discounted['tco']['scenarios'][0]['source_annual'] == full['tco']['scenarios'][0]['source_annual']


def test_year_by_year_totals_match_three_and_five_year_horizons_without_forcing_savings():
    _, result = assess()
    scenarios = result['tco']['scenarios']
    assert any(Decimal(s['savings']) < 0 for s in scenarios)
    for scenario in scenarios:
        assert len(scenario['yearly']) == 5
        for horizon in scenario['horizons']:
            projection = scenario['yearly'][horizon['years'] - 1]
            assert projection['source_cumulative'] == horizon['source_total']
            assert projection['target_cumulative'] == horizon['target_total']
            assert projection['cumulative_savings'] == horizon['savings']
        if Decimal(scenario['annual_savings']) <= 0:
            assert scenario['payback_months'] is None
        assert scenario['yearly'][1]['one_time'] == '0.00'


def test_explicit_category_overrides_take_precedence_including_evidenced_zero():
    inputs = {'source': {'hardware': {'annual': 0, 'currency': 'USD', 'evidence': 'Existing hardware has no remaining annualized cost.'}},
              'target': {'operations': {'annual': 1200, 'currency': 'USD', 'evidence': 'Customer retains infrastructure coordination.'}},
              'migration': {'one_time': 5000, 'currency': 'USD', 'evidence': 'Reviewed delivery estimate.'}}
    _, result = assess(cost_inputs=inputs)
    assert line(result, 'source', 'hardware')['annual'] == '0.00'
    assert line(result, 'source', 'hardware')['provenance'] == 'manual'
    assert result['settings']['cost_inputs'] == inputs
    assert Decimal(result['tco']['scenarios'][0]['target_annual']) == Decimal(result['tco']['target_bom']['annual']) + 1200
    assert result['tco']['migration_one_time'] == '5000.00'


def test_editable_versioned_default_rates_are_reflected_in_formulas_and_provenance():
    _, result = assess(planning_economics={'version': VERSION, 'source_host_annual': 10000, 'migration_vm_one_time': 0})
    assert line(result, 'source', 'hardware')['annual'] == '60000.00'
    assert line(result, 'source', 'hardware')['provenance'] == 'manual'
    assert result['tco']['planning_parameters']['source_host_annual'] == '10000'
    assert result['tco']['assumption_counts']['manual'] >= 2
    assert all(a['version'] and a['formula'] and a['evidence'] for a in result['tco']['assumptions'])


def test_edited_operations_rate_replaces_static_default_in_evidence():
    _, result = assess(planning_economics={'operations_vm_annual': 700, 'source_host_annual': 10000})
    operations = line(result, 'source', 'operations')
    assert operations['annual'] == '29400.00'
    assert 'USD 700 per VM/year' in operations['evidence']
    assert '600' not in operations['evidence']
    assert 'replaces the profile default' in operations['evidence']
    hardware = line(result, 'source', 'hardware')
    assert 'USD 10000 per host/year' in hardware['evidence']
    assert '16,000' not in hardware['evidence'] and '4-year' not in hardware['evidence']
    assumption = next(row for row in result['tco']['assumptions'] if row['key'] == 'source.operations')
    assert assumption['evidence'] == operations['evidence']


def test_exchange_rate_provenance_keeps_precision_separate_from_money():
    _, euros = assess(reporting_currency='EUR')
    rate = next(row for row in euros['tco']['assumptions'] if row['key'] == 'fx.USD.EUR')
    assert rate['value'] == '0.90909091'
    _, dollars = assess(cost_inputs={'source': {'operations': {'annual': 84, 'currency': 'INR', 'evidence': 'Explicit source operating cost estimate.'}}})
    rate = next(row for row in dollars['tco']['assumptions'] if row['key'] == 'fx.INR.USD')
    assert rate['value'] == '0.01190476'
    assert line(dollars, 'source', 'operations')['annual'] == '1.00'


def test_unknown_core_discrepancy_is_not_confirmed_by_planning_defaults():
    source = baseline(inconsistent=True)
    candidate, result = assess(source)
    assert result['source']['core_count']['value'] is None
    assert candidate['migration']['confirmations'] is None
    assert result['tco']['status'] == 'incomplete'
    assert 'source.physical_cores' in result['tco']['missing_inputs']
    assert all(s['source_annual'] is None and s['savings'] is None for s in result['tco']['scenarios'])
    assert all(s['savings_annual'] is None for s in result['licensing']['scenarios'])


def test_partial_migration_retains_entire_source_estate_cost_and_subscriptions():
    _, whole = assess()
    _, partial = assess(selected_workload_ids=[w['id'] for w in ROWS[:3]])
    before = whole['tco']['scenarios'][0]; after = partial['tco']['scenarios'][0]
    assert before['source_annual'] == after['source_annual']
    assert after['source_annual'] == after['retained_annual']
    assert Decimal(after['annual_savings']) < 0
    assert partial['licensing']['scenarios'][0]['retained_licensed_cores'] == 336


def test_unpriced_target_item_is_not_covered_up_by_defaults_or_category_override():
    solution = baseline()
    solution['nodes'].append({'id': 'unknown-service', 'sku': 'custom', 'quantity': 1, 'label': 'Unmapped appliance',
                              'zone': 'Primary', 'position': {'x': 0, 'y': 0}, 'note': 'Product mapping required.'})
    _, result = assess(solution, cost_inputs={'target': {'network_security': {'annual': 1, 'currency': 'USD', 'evidence': 'Planning annual override.'}}})
    assert result['tco']['status'] == 'incomplete'
    assert 'target.unpriced.unknown-service' in result['tco']['missing_inputs']
    assert result['tco']['target_bom']['complete'] is False
    assert all(s['target_annual'] is None for s in result['tco']['scenarios'])


def test_missing_disk_evidence_is_not_invented_for_storage_or_migration_cost():
    source = baseline(); source['migration']['source_estate']['workloads'][0]['disk_gib'] = None
    source['migration']['source_estate']['fingerprint'] = estate_fingerprint(source['migration']['source_estate'])
    _, result = assess(source)
    assert result['tco']['status'] == 'incomplete'
    assert {'source.storage', 'source.backup_dr', 'migration.one_time'} <= set(result['tco']['missing_inputs'])


@pytest.mark.parametrize('provider', ['aws', 'azure', 'gcp'])
def test_cloud_source_does_not_receive_onpremises_default_costs(provider):
    _, result = assess(baseline(source_type=provider))
    assert line(result, 'source', 'hardware')['annual'] is None
    assert line(result, 'source', 'storage')['annual'] is None
    assert result['tco']['status'] == 'incomplete'
    assert 'source.platform_subscription_baseline' in result['tco']['missing_inputs']


@pytest.mark.parametrize('target', ['aws', 'azure', 'gcp'])
def test_compute_only_cloud_snapshot_is_not_a_complete_tco(target):
    _, result = assess(target=target)
    assert result['tco']['status'] == 'incomplete'
    assert result['tco']['target_bom']['complete'] is False
    assert result['target']['cloud_estimate']['cost_scope'] == 'compute_only'
    assert line(result, 'target', 'hardware')['annual'] is None
    assert line(result, 'target', 'hardware')['complete'] is False


def test_legacy_strict_mode_keeps_missing_costs_and_no_default_fx_or_retirement():
    for enabled in (False, None):
        source = baseline()['migration']['source_estate']
        settings = {'use_planning_defaults': enabled} if enabled is not None else {}
        result = migration.assess(source, settings=settings)
        assert result['tco']['status'] == 'incomplete'
        assert len(result['tco']['missing_inputs']) == 15
        assert all(s['savings_annual'] is None for s in result['licensing']['scenarios'])


@pytest.mark.parametrize('settings', [
    {'use_planning_defaults': 'true'}, {'planning_economics': {'source_host_annual': -1}},
    {'planning_economics': {'unexpected': 0}}, {'planning_economics': {'version': 'stale'}},
    {'planning_economics': {'usd_per_eur': 0}},
    {'cost_inputs': {'source': {'hardware': {'annual': 0, 'currency': 'USD', 'evidence': ''}}}},
])
def test_invalid_defaults_and_unevidenced_overrides_fail_closed(settings):
    with pytest.raises(ValueError):
        assess(**settings)
