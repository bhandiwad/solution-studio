"""Exercise the complete pure migration candidate pipeline without a saved deal."""
from copy import deepcopy
from decimal import Decimal, ROUND_CEILING
import json
from pathlib import Path

import pytest

from services.ntt import catalog, domain, migration, migration_design
from services.ntt.design import compile_solution

FIXTURE = json.loads(Path(__file__).with_name('fixtures').joinpath('rvtools_42_workloads.json').read_text())


def solution(brief='Migrate the current estate; no DR'):
    result = domain.new_solution('Migration validation', 'dedicated', brief)
    hosts = [{'id': f'h{i}', 'name': f'host-{i}', 'sockets': 2, 'cores_per_socket': 56,
              'physical_cores': 112, 'cpu_model': 'Intel Xeon Gold 6348', 'site': 'DC-Mumbai'} for i in range(6)]
    source = migration.manual_estate('vmware', FIXTURE['workloads'], hosts,
                                    [{'name': 'CL-Prod', 'physical_cores': 224, 'threads': 448},
                                     {'name': 'CL-NonProd', 'physical_cores': 112, 'threads': 224}])
    result['migration'] = {'intent': 'migration', 'source_type': 'vmware', 'source_estate': source}
    return result


def prepare(original=None, **settings):
    return migration_design.prepare(original or solution(), {'settings': settings},
                                    actor='architect-user', role='architect', confirmed_at='2026-10-15T12:00:00Z')


def guest_nodes(candidate, zone):
    return [node for node in candidate['nodes'] if node['zone'] == zone and
            (catalog.is_vm(node['sku']) or node.get('requirement_kind') == 'vm_capacity')]


def test_42_workload_candidate_preserves_inventory_and_canonical_licensing():
    original = solution(); before = deepcopy(original)
    candidate, assessment = prepare(original, target='ntt_dpc')
    assert original == before
    assert len(candidate['workloads']) == 42
    assert sum(w['vcpu'] for w in candidate['workloads']) == 170
    assert sum(w['ram_gib'] for w in candidate['workloads']) == 420
    assert sum(w['disk_gib'] for w in candidate['workloads']) == 15164
    assert [w['name'] for w in candidate['workloads']] == [w['name'] for w in FIXTURE['workloads']]
    assert [n['label'] for n in guest_nodes(candidate, 'Primary')] == [w['name'] for w in FIXTURE['workloads']]
    assert len(guest_nodes(candidate, 'Primary')) == 42
    assert not guest_nodes(candidate, 'Recovery')
    assert candidate['intake']['storage_plan']['planning_tb'] == 17
    assert assessment['source']['core_count']['value'] is None
    assert assessment['source']['core_count']['proposed_value'] == 336
    plans = candidate['management']['licensing']['Primary']
    assert assessment['target']['licensing']['annual'] == f"{sum(plans[k]['annual_total'] for k in ('openshift','acm','portworx','aap')):.2f}"
    assert assessment['target']['licensing']['annual'] == '44400.00'
    assert assessment['tco']['status'] == 'incomplete'
    assert compile_solution(candidate) == candidate


@pytest.mark.parametrize('scope,count', [('all', 42), ('selected', 3)])
def test_dr_scope_copies_only_selected_guests_and_valid_location(scope, count):
    original = solution()
    selected = [w['id'] for w in original['migration']['source_estate']['workloads'][:3]]
    candidate, assessment = prepare(original, target='ntt_dpc', dr_scope=scope,
                                     dr_workload_ids=selected if scope == 'selected' else [])
    assert candidate['recovery_region'] == 'Bengaluru'
    assert 'No DR' not in candidate['answers']['dr_scope']
    primary = {node['id']: node for node in guest_nodes(candidate, 'Primary')}
    recovery = guest_nodes(candidate, 'Recovery')
    assert len(primary) == 42 and len(recovery) == count
    assert len({node['recovery_of'] for node in recovery}) == count
    for node in recovery:
        before = primary[node['recovery_of']]
        assert (node['sku'], node['quantity']) == (before['sku'], before['quantity'])
        assert node['label'] == 'DR · ' + before['label']
        assert any(edge['source'] == before['id'] and edge['target'] == node['id'] for edge in candidate['edges'])
    assert assessment['target']['licensing']['aap_guest_vms'] == 42 + count
    assert assessment['target']['licensing']['licensed_nodes'] == 12
    assert compile_solution(candidate) == candidate


def test_no_dr_after_a_prior_dr_assessment_removes_the_recovery_scope():
    prior, _ = prepare(target='ntt_dpc', dr_scope='all')
    candidate, _ = prepare(prior, target='ntt_dpc', dr_scope='none')
    assert not guest_nodes(candidate, 'Recovery')
    assert not candidate.get('recovery_region')
    assert not candidate.get('recovery_plan')
    assert 'No DR' in candidate['answers']['dr_scope']
    assert len(guest_nodes(candidate, 'Primary')) == 42


def test_cluster_consolidation_changes_pools_not_source_identity():
    consolidated, estimate = prepare(target='ntt_dpc', consolidate_clusters=True)
    separate, separate_estimate = prepare(target='ntt_dpc', consolidate_clusters=False)
    assert consolidated['workloads'] == separate['workloads']
    assert consolidated['migration']['source_estate'] == separate['migration']['source_estate']
    assert consolidated['management']['placement']['Primary']['host_count'] == 3
    assert separate['management']['placement']['Primary']['host_count'] == 6
    assert set(separate['management']['placement']['Primary']['pools']) == {'CL-Prod', 'CL-NonProd'}
    assert estimate['target']['licensing']['annual'] == '44400.00'
    assert separate_estimate['target']['licensing']['annual'] == '62400.00'


def test_empty_migration_entry_and_legacy_default_vm_seed_are_not_source_inventory():
    empty = domain.new_solution('Start migration', 'shared', 'Assess the current environment')
    empty['migration'] = {'intent': 'migration', 'source_type': 'vmware'}
    with pytest.raises(ValueError, match='source workload count'):
        prepare(empty)
    seeded = domain.new_solution('Legacy starter', 'shared', 'VMs')
    next(n for n in seeded['nodes'] if catalog.is_vm(n['sku']))['quantity'] = 2
    seeded['migration'] = {'intent': 'migration', 'source_type': 'vmware'}
    assert 'vm_count' not in seeded['facts']
    with pytest.raises(ValueError, match='source workload count'):
        prepare(seeded)


def test_explicit_conversation_count_becomes_generic_source_without_invented_hosts():
    candidate, assessment = prepare(domain.new_solution('VM migration', 'dedicated', '10 VMs, storage and backup, no DR'))
    assert len(candidate['workloads']) == 10
    assert assessment['source']['core_count']['value'] is None
    assert assessment['source']['hosts'] == []
    assert assessment['source']['source_type'] == 'onprem'


@pytest.mark.parametrize('target', ['ntt_shared', 'aws', 'azure', 'gcp'])
def test_other_target_candidates_keep_source_and_unknown_commercial_coverage(target):
    candidate, assessment = prepare(target=target)
    assert len(candidate['workloads']) == 42
    assert candidate['mode'] == 'shared'
    assert assessment['source']['fingerprint'] == candidate['migration']['source_estate']['fingerprint']
    assert candidate['platform'] == ('openshift_virtualization' if target == 'ntt_shared' else target)
    assert assessment['tco']['status'] == 'incomplete'
    if target != 'ntt_shared':
        assert candidate['pricebook'].startswith('cloud/' + target + '/')
        assert candidate['cloud_snapshot']['region'] == assessment['settings']['region']
        assert candidate['cloud_snapshot']['id'] == assessment['target']['cloud_estimate']['snapshot_id']


def test_invalid_scope_and_price_parameters_fail_before_applying():
    for settings in ({'dr_scope': 'selected', 'dr_workload_ids': []},
                     {'dr_scope': 'selected', 'dr_workload_ids': ['not-in-inventory']},
                     {'target': 'vmware'}, {'target_rates': {'ove': 1}},
                     {'target_rates': {'ove': None}}, {'residency': 'anywhere'},
                     {'target': 'aws', 'region': 'us-east-1'}):
        with pytest.raises(ValueError):
            prepare(**settings)


def test_core_confirmation_is_recorded_separately_and_unchecked_changes_do_not_apply():
    original = solution()
    source = original['migration']['source_estate']
    options = {'settings': {'target': 'ntt_dpc'},
               'corrections': [{'host_id': host['id'], 'physical_cores_per_cpu': 28} for host in source['hosts']]}
    before, assessment = migration_design.prepare(original, options, actor='a', role='architect', confirmed_at='2026-10-15')
    assert assessment['source']['core_count']['value'] is None
    options['confirm_core_corrections'] = True
    after, assessment = migration_design.prepare(original, options, actor='a', role='architect', confirmed_at='2026-10-15')
    assert assessment['source']['core_count']['value'] == 336
    assert after['migration']['source_estate'] == source
    assert after['migration']['confirmations']['actor'] == 'a'
    assert before['migration']['source_estate'] == source


@pytest.mark.parametrize('target', ['ntt_dpc', 'ntt_shared', 'aws'])
def test_selected_dr_storage_tracks_selected_disk_allocation_and_dependencies(target):
    original = solution()
    rows = original['migration']['source_estate']['workloads'][:3]
    candidate, _ = prepare(original, target=target, dr_scope='selected',
                           dr_workload_ids=[row['id'] for row in rows])
    disks = sum(Decimal(str(row['disk_gib'])) for row in rows)
    expected = int((disks * Decimal(1024 ** 3) / Decimal(10 ** 12)).to_integral_value(rounding=ROUND_CEILING))
    plan = candidate['intake']['recovery_storage_plan']
    storage = next(node for node in candidate['nodes'] if node['id'] == 'migration-recovery-storage')
    assert plan['source_allocated_gib'] == float(disks)
    assert plan['planning_tb'] == storage['quantity'] == expected
    assert plan['total_workloads'] == plan['known_workloads'] == 3
    assert plan['status'] == 'assumed'
    assert storage['sku'] == ('custom' if target == 'aws' else 'block')
    for guest in [n for n in candidate['nodes'] if n['zone'] == 'Recovery' and n.get('recovery_of', '').startswith('intake-')]:
        assert any(edge['source'] == guest['id'] and edge['target'] == storage['id'] for edge in candidate['edges'])
    assert any(edge['source'] == storage['recovery_of'] and edge['target'] == storage['id']
               and edge['kind'] == 'replication' for edge in candidate['edges'])
    assert compile_solution(candidate) == candidate


def test_missing_dr_disks_are_an_unpriced_scope_item_not_complete_capacity():
    original = solution()
    rows = deepcopy(FIXTURE['workloads'][:2])
    rows[0]['disk_gib'] = None
    original['migration']['source_estate'] = migration.manual_estate('onprem', rows)
    candidate, _ = prepare(original, target='ntt_shared', dr_scope='all')
    plan = candidate['intake']['recovery_storage_plan']
    storage = next(node for node in candidate['nodes'] if node['id'] == 'migration-recovery-storage')
    assert plan['status'] == 'incomplete'
    assert plan['known_workloads'] == 1 and plan['total_workloads'] == 2
    assert storage['sku'] == 'custom' and storage['quantity'] == 1
    assert 'not complete recovery capacity' in storage['note']


def test_oversized_dr_scope_fails_with_an_actionable_batch_limit():
    original = solution()
    rows = [{**FIXTURE['workloads'][0], 'id': f'source-{i}', 'name': f'Workload {i}'} for i in range(151)]
    original['migration']['source_estate'] = migration.manual_estate('onprem', rows)
    with pytest.raises(ValueError, match='at most 150'):
        prepare(original, dr_scope='all')


@pytest.mark.parametrize('scope,expected', [('all', 150), ('selected', 120)])
def test_full_import_batch_can_add_dr_without_dropping_workloads(scope, expected):
    original = solution()
    rows = [{**FIXTURE['workloads'][0], 'id': f'source-{i}', 'name': f'Workload {i}'} for i in range(150)]
    original['migration']['source_estate'] = migration.manual_estate('onprem', rows)
    candidate, assessment = prepare(original, target='ntt_dpc', dr_scope=scope,
                                    dr_workload_ids=[w['id'] for w in rows[:120]] if scope == 'selected' else [])
    assert len(guest_nodes(candidate, 'Primary')) == 150
    assert len(guest_nodes(candidate, 'Recovery')) == expected
    assert sum(key.startswith('intake-') for key in candidate['recovery_plan']) == 150
    assert assessment['target']['licensing']['aap_guest_vms'] == 150 + expected
    assert compile_solution(candidate) == candidate
