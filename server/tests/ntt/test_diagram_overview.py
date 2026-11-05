from copy import deepcopy
import json
from pathlib import Path
import shutil
import xml.etree.ElementTree as ET

import pytest

from services.ntt import diagram, diagram_overview, domain, migration, migration_design


def candidate():
    workloads = json.loads(Path(__file__).with_name('fixtures').joinpath('rvtools_42_workloads.json').read_text())['workloads']
    for index, workload in enumerate(workloads):
        workload['environment'] = 'production' if index < 28 else 'nonproduction' if index < 40 else 'template'
    solution = domain.new_solution('Proposal architecture', 'dedicated', 'Migrate 42 VMs; no DR')
    solution['migration'] = {'source_estate': migration.manual_estate('vmware', workloads, [])}
    return migration_design.prepare(solution, {'settings': {'target': 'ntt_dpc'}},
                                    actor='architect', role='architect', confirmed_at='2026-10-16')[0]


def test_overview_partitions_all_42_workloads_and_management_without_mutating_design():
    solution = candidate(); before = deepcopy(solution)
    overview = diagram_overview.project(solution)
    assert solution == before
    ids = [ident for group in overview['groups'] for ident in group['member_ids']]
    assert len(ids) == len(set(ids)) == len(solution['nodes'])
    assert set(ids) == {node['id'] for node in solution['nodes']}
    counts = {group['environment']: group['workload_count'] for group in overview['groups'] if group['role'] == 'workloads'}
    assert counts == {'production': 28, 'nonproduction': 12, 'template': 2}
    assert 10 <= len(overview['groups']) <= 16
    management = next(group for group in overview['groups'] if group['role'] == 'management')
    roles = {solution['management']['nodes'][ident]['role'] for ident in management['member_ids']}
    assert {'control_plane', 'infra', 'dns', 'bastion', 'monitoring', 'logging', 'management_host'} <= roles
    details = ' '.join(group['details'] for group in overview['groups'])
    assert all(vendor in details for vendor in ('Palo Alto', 'F5', 'Pure Storage', 'Rubrik', 'Portworx'))


def test_every_rendered_arrow_has_original_direction_and_all_edges_have_provenance():
    solution = candidate(); overview = diagram_overview.project(solution)
    source = {edge['id']: edge for edge in solution['edges']}
    membership = {ident: group['id'] for group in overview['groups'] for ident in group['member_ids']}
    represented = [ident for group in overview['groups'] for ident in group['internal_edge_ids']]
    for link in overview['relationships']:
        assert link['edge_ids']
        for ident in link['edge_ids']:
            assert membership[source[ident]['source']] == link['source']
            assert membership[source[ident]['target']] == link['target']
        represented.extend(link['edge_ids'])
    assert len(represented) == len(set(represented)) == len(source)
    coverage = overview['coverage']
    assert coverage['edges'] == coverage['internal_edges'] + coverage['displayed_edges'] + coverage['detail_edges']
    assert coverage['displayed_relationships'] < coverage['relationships']
    assert diagram_overview.to_d2(overview).count(' -> ') == coverage['displayed_relationships']


def test_management_vm_sku_mapping_does_not_inflate_application_count():
    solution = candidate()
    control = [node for node in solution['nodes'] if solution['management']['nodes'].get(node['id'], {}).get('role') in ('control_plane', 'infra')]
    assert len(control) == 6
    for node in control:
        node['sku'] = 'vm-m'
    overview = diagram_overview.project(solution)
    assert sum(group['workload_count'] or 0 for group in overview['groups']) == 42
    management = next(group for group in overview['groups'] if group['role'] == 'management')
    assert {node['id'] for node in control} <= set(management['member_ids'])


def test_overview_is_deterministic_and_digest_binds_source_classifications():
    solution = candidate(); before = diagram_overview.project(solution)
    reverse = deepcopy(solution); reverse['nodes'].reverse(); reverse['edges'].reverse()
    assert diagram_overview.project(reverse) == before
    assert diagram_overview.to_d2(before) == diagram_overview.to_d2(diagram_overview.project(reverse))
    solution['workloads'][0]['environment'] = 'nonproduction'
    assert diagram_overview.project(solution)['graph_sha256'] != before['graph_sha256']


def test_recovery_and_unknown_classifications_are_separate_not_guessed():
    solution = candidate(); solution['workloads'][0].pop('environment')
    primary = next(node for node in solution['nodes'] if node['id'] == 'intake-1')
    solution['nodes'].append({**deepcopy(primary), 'id': 'recovery-workload', 'zone': 'Recovery', 'recovery_of': primary['id']})
    solution['edges'].append({'id': 'source-recovery', 'source': primary['id'], 'target': 'recovery-workload', 'kind': 'replication', 'label': 'Replication'})
    # Add no invented recovery platform: use the canonical compiler to materialize its graph.
    from services.ntt.design import compile_solution
    solution['recovery_region'] = 'Bengaluru'
    solution = compile_solution(solution)
    overview = diagram_overview.project(solution)
    unknown = [group for group in overview['groups'] if group['environment'] == 'unknown']
    assert {group['site'] for group in unknown} == {'Primary', 'Recovery'}
    assert all(group['workload_count'] == 1 for group in unknown)
    assert any('source-recovery' in link['edge_ids'] and link['displayed'] for link in overview['relationships'])


@pytest.mark.skipif(not shutil.which('d2'), reason='Pinned open-source D2 CLI required')
def test_real_compact_svg_is_deterministic_bounded_and_not_a_quote():
    solution = candidate()
    artifact = diagram_overview.export(solution)
    assert artifact['svg'] == diagram_overview.export(solution)['svg']
    assert artifact['is_quote'] is False and artifact['released'] is False
    assert artifact['layout'] == 'dagre'
    svg = ET.fromstring(artifact['svg'])
    _, _, width, height = map(float, svg.attrib['viewBox'].split())
    assert width < 2200 and height < 1800
    assert len(artifact['svg'].encode()) < 500_000
    assert '<script' not in artifact['svg']
    assert not diagram.lint(solution)
