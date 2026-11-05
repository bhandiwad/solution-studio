from copy import deepcopy

import pytest

from services.ntt.migration_readiness import assess_workloads, summarize


def source(count=42):
    return {'workloads': [{'id': f'w{i}', 'name': f'Application {i}', 'vcpu': 4, 'ram_gib': 16,
                          'disk_gib': 100, 'power_state': 'poweredOn', 'site': 'Mumbai'} for i in range(count)]}


def mapped(estate):
    return {'workloads': deepcopy(estate['workloads']),
            'nodes': [{'id': f'intake-{i + 1}', 'label': w['name'], 'zone': 'Primary'} for i, w in enumerate(estate['workloads'])],
            'management': {'placement': {'Primary': {
                'placements': [{'workloads': [{'id': f'intake-{i + 1}'} for i in range(len(estate['workloads']))]}],
                'unplaced': []}}}}


def evidence(*, recovery_scope=None):
    result = {kind: {'status': 'confirmed', 'reference': 'Reviewed workload evidence reference 123'} for kind in
              ('guest_support', 'application_support', 'migration_method', 'data_residency', 'recovery')}
    if recovery_scope:
        result['recovery']['scope'] = recovery_scope
    return result


def test_42_mapped_workloads_are_grouped_into_five_reviews_not_technical_passes():
    estate = source()
    rows = assess_workloads({w['id'] for w in estate['workloads']}, estate, mapped(estate), {'dr_scope': 'none'})
    summary = summarize(rows, [])
    assert summary['capacity_mapped'] == summary['review_pending'] == summary['needs_evidence'] == 42
    assert summary['status'] == 'needs_evidence'
    assert summary['ready_for_review'] == summary['blocked'] == summary['capacity_pending'] == 0
    assert len(summary['review_groups']) == 5
    assert all(g['workload_count'] == g['pending_count'] == 42 for g in summary['review_groups'])
    assert {g['owner_role'] for g in summary['review_groups']} == {'architect', 'delivery'}
    assert rows[0]['presentation_status'] == 'review_pending'
    assert rows[0]['capacity']['vcpu'] == 4 and rows[0]['capacity']['ram_gib'] == 16
    assert 'Backup and restore' in rows[0]['evidence_gaps']
    assert not any('DR' in task['label'] for row in rows for task in row['review_tasks'])


def test_selected_dr_only_creates_dr_tasks_for_protected_workloads():
    estate = source(3)
    rows = assess_workloads({'w0', 'w1'}, estate, mapped(estate), {'dr_scope': 'selected', 'dr_workload_ids': ['w0']})
    groups = {g['id']: g for g in summarize(rows, [])['review_groups']}
    assert groups['recovery-disaster_recovery']['workload_ids'] == ['w0']
    assert groups['recovery-backup_restore']['workload_ids'] == ['w1']
    assert all('w2' not in group['workload_ids'] for group in groups.values())
    assert rows[2]['presentation_status'] == 'excluded' and not rows[2]['review_pending']


def test_cost_assumptions_do_not_confirm_compatibility_or_erase_capacity_failures():
    estate = source(3)
    graph = mapped(estate)
    graph['management']['placement']['Primary']['unplaced'] = [{'id': 'intake-1'}]
    estate['workloads'][1]['ram_gib'] = None
    settings = {'planning_defaults': True, 'cost_inputs': {'source': {'hardware': {'annual': 0}}},
                'workload_evidence': {'w0': evidence(), 'w2': {'guest_support': {'status': 'unsupported', 'reference': 'Unsupported guest version'}}}}
    rows = assess_workloads({'w0', 'w1', 'w2'}, estate, graph, settings)
    summary = summarize(rows, [])
    assert summary['status'] == 'blocked' and summary['blocked'] == 2
    assert summary['capacity_pending'] == summary['capacity_blocked'] == 1
    assert rows[0]['presentation_status'] == 'capacity_blocked'
    assert rows[1]['presentation_status'] == 'capacity_pending'
    assert rows[1]['capacity']['missing_fields'] == ['ram_gib']
    assert any('memory sizing' in task['action'] for task in rows[1]['review_tasks'])
    assert rows[2]['capacity_mapped'] and rows[2]['status'] == 'blocked'


def test_restore_confirmation_does_not_become_dr_confirmation_after_scope_change():
    estate = source(1)
    settings = {'workload_evidence': {'w0': evidence()}}
    restored = assess_workloads({'w0'}, estate, mapped(estate), settings)
    assert restored[0]['status'] == 'ready_for_review'
    protected = assess_workloads({'w0'}, estate, mapped(estate), {**settings, 'dr_scope': 'all'})
    assert protected[0]['status'] == 'needs_evidence'
    assert [task['id'] for task in protected[0]['review_tasks']] == ['recovery-disaster_recovery']
    settings['workload_evidence']['w0'] = evidence(recovery_scope='disaster_recovery')
    approved = assess_workloads({'w0'}, estate, mapped(estate), {**settings, 'dr_scope': 'all'})
    assert approved[0]['status'] == 'ready_for_review'
    assert summarize(approved, [])['review_groups'] == []


def test_platform_review_stays_pending_when_all_workload_checks_are_confirmed():
    estate = source(1)
    rows = assess_workloads({'w0'}, estate, mapped(estate), {'workload_evidence': {'w0': evidence()}})
    finding = {'zone': 'Primary', 'status': 'unknown', 'finding': 'Confirm management quorum and failure domains.'}
    summary = summarize(rows, [finding])
    assert summary['status'] == 'needs_evidence' and summary['ready_for_review'] == 1
    assert summary['review_groups'][0]['scope'] == 'platform'
    assert summary['review_groups'][0]['findings'] == [finding]


@pytest.mark.parametrize('entry', [{'status': 'confirmed'}, {'status': 'confirmed', 'reference': ' '},
                                 {'status': 'passed'}, {'status': 'confirmed', 'reference': 'x', 'scope': 'all'}])
def test_invalid_recovery_evidence_never_passes(entry):
    estate = source(1)
    with pytest.raises(ValueError):
        assess_workloads({'w0'}, estate, mapped(estate), {'workload_evidence': {'w0': {'recovery': entry}}})


def test_duplicate_workload_names_do_not_establish_capacity_mapping_without_identity():
    estate = source(1)
    graph = mapped(estate)
    graph['workloads'] = []
    graph['nodes'].append({'id': 'different-workload', 'label': estate['workloads'][0]['name'], 'zone': 'Primary'})
    rows = assess_workloads({'w0'}, estate, graph, {})
    assert not rows[0]['capacity_mapped'] and rows[0]['capacity']['status'] == 'unknown'
