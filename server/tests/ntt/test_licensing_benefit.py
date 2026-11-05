"""The default comparison projects only platform subscriptions, never full TCO."""
from copy import deepcopy
from decimal import Decimal

import pytest

from services.ntt import migration
from services.ntt.intake import estate_fingerprint
from test_migration_economics import assess, baseline, ROWS


def project(solution=None, **settings):
    return assess(solution, comparison_scope='platform_licensing', **settings)


def test_license_projection_uses_only_subscription_costs_with_equal_infrastructure():
    candidate, result = project()
    benefit = result['licensing']['benefit']
    assert benefit['scope'] == 'platform_licensing'
    assert benefit['non_licensing_assumption'] == 'equal'
    assert 'excluded, not zero' in benefit['non_licensing_assumption_note']
    assert benefit['status'] == 'planning_estimate'
    assert result['tco']['status'] == 'not_requested'
    assert result['quote_ready'] is False
    assert candidate['migration']['settings']['comparison_scope'] == 'platform_licensing'
    assert [(line['product'], line['quantity']) for line in benefit['target_components']] == [('ove', 6), ('acm', 6), ('portworx', 6), ('aap', 42)]
    for scenario in benefit['scenarios']:
        assert scenario['target_annual'] == '44400.00'
        assert 'roi_percent' not in scenario and 'payback_months' not in scenario
        source = Decimal(scenario['source_annual']); target = Decimal(scenario['target_annual']); retained = Decimal(scenario['retained_annual'])
        assert Decimal(scenario['savings_annual']) == source - target - retained
        for horizon in scenario['horizons']:
            years = horizon['years']
            assert Decimal(horizon['savings_total']) == Decimal(scenario['savings_annual']) * years
            assert Decimal(horizon['source_total']) - Decimal(horizon['target_plus_retained_total']) == Decimal(horizon['savings_total'])
            assert scenario['yearly'][years - 1]['savings_cumulative'] == horizon['savings_total']
    assert any(row['key'].startswith('fx.') and row['value'] == '1.10000000' for row in benefit['assumption_references'])
    assert any(row['key'] == 'source.retained_licensed_cores' for row in benefit['assumption_references'])


def test_nonlicensing_changes_and_hidden_invalid_inputs_do_not_change_benefit():
    _, normal = project()
    _, changed = project(cost_inputs={'source': {'hardware': {'annual': 'unfinished', 'currency': 'USD'}}},
                         planning_economics={'source_host_annual': -999, 'migration_vm_one_time': 'unfinished'}, years='unfinished')
    assert normal['licensing']['benefit'] == changed['licensing']['benefit']
    assert changed['settings']['cost_inputs']['source']['hardware']['annual'] == 'unfinished'
    assert normal['readiness'] == changed['readiness']


@pytest.mark.parametrize('currency', ['USD', 'EUR', 'INR'])
def test_report_currency_component_sum_matches_annual_headline(currency):
    _, result = project(reporting_currency=currency)
    target = result['licensing']['target']
    benefit = result['licensing']['benefit']
    assert all(row['currency'] == currency and row['native_currency'] == 'USD' for row in benefit['target_components'])
    total = sum(Decimal(row['annual']) for row in benefit['target_components'])
    assert total == Decimal(target['annual'])
    assert sum(Decimal(row['annual']) for row in target['lines']) == total
    assert all(Decimal(s['target_annual']) == total for s in benefit['scenarios'])


def test_quote_discount_does_not_change_list_price_licensing_benefit():
    _, full = project()
    _, discounted = project(baseline(discount=15))
    assert full['licensing']['benefit'] == discounted['licensing']['benefit']


def test_partial_migration_keeps_retained_license_obligations_and_negative_benefit():
    _, result = project(selected_workload_ids=[row['id'] for row in ROWS[:3]])
    for scenario in result['licensing']['benefit']['scenarios']:
        assert scenario['retained_annual'] == scenario['source_annual']
        assert Decimal(scenario['savings_annual']) == -Decimal(scenario['target_annual'])
        assert Decimal(scenario['horizons'][1]['savings_total']) < 0


def test_strict_unknown_fx_and_retention_remain_unknown_without_invoking_tco(monkeypatch):
    monkeypatch.setattr(migration, '_tco', lambda *_: pytest.fail('Full TCO is irrelevant to this comparison'))
    _, result = project(use_planning_defaults=False, cost_inputs='invalid unused TCO input')
    assert result['licensing']['benefit']['status'] == 'incomplete'
    assert all(s['savings_annual'] is None and s['horizons'][0]['savings_total'] is None for s in result['licensing']['benefit']['scenarios'])
    assert result['tco']['status'] == 'not_requested'


def test_unknown_cores_remain_unknown_but_missing_disk_does_not_block_licensing():
    _, unknown = project(baseline(inconsistent=True))
    assert unknown['source']['core_count']['value'] is None
    assert unknown['licensing']['benefit']['status'] == 'incomplete'
    solution = baseline(); source = solution['migration']['source_estate']
    source['workloads'][0]['disk_gib'] = None; source['fingerprint'] = estate_fingerprint(source)
    _, result = project(solution)
    assert result['licensing']['benefit']['status'] == 'planning_estimate'
    assert result['readiness']['status'] != 'ready_for_review'


@pytest.mark.parametrize('target', ['ntt_shared', 'aws', 'azure', 'gcp'])
def test_unmapped_target_subscription_scope_is_not_given_dpc_savings(target):
    _, result = project(target=target)
    benefit = result['licensing']['benefit']
    assert benefit['status'] == 'not_applicable'
    assert benefit['scenarios'] == [] and benefit['target_components'] == []
    assert benefit['issues']


def test_zero_source_subscription_has_no_percentage_or_division_error():
    _, result = project(source_product='vvf', source_rates={'vvf': {'rate': 0, 'currency': 'USD',
        'version': 'customer-1', 'as_of': '2026-10-15', 'evidence': 'No source subscription spend in this scenario.'}})
    scenario = result['licensing']['benefit']['scenarios'][0]
    assert scenario['source_annual'] == '0.00' and scenario['savings_percent'] is None
    assert scenario['savings_annual'] == '-44400.00'


def test_legacy_no_scope_still_computes_full_tco():
    _, result = assess()
    assert result['tco']['mode'] == 'planning_defaults'
    assert result['tco']['status'] == 'planning_estimate'
    assert result['licensing']['benefit']['status'] == 'planning_estimate'
