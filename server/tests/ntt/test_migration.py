"""Migration estimates preserve evidence and never turn unknowns into savings."""
from copy import deepcopy
from decimal import Decimal
from io import BytesIO

import pytest
from openpyxl import Workbook

from services.ntt.intake import parse_rvtools
from services.ntt.migration import (assess, confirm_core_counts, from_solution,
                                    manual_estate, TCO_CATEGORIES)


def estate(count=2, inconsistent=False):
    rows = [{'id': f'w{i}', 'name': f'VM {i}', 'vcpu': 4, 'ram_gib': 16,
             'disk_gib': 100, 'guest_os': 'Ubuntu Linux',
             'power_state': 'poweredOff' if i == 1 else 'poweredOn', 'site': 'Mumbai'} for i in range(count)]
    hosts = [{'id': f'h{i}', 'name': f'Host {i}', 'sockets': 2,
              'cores_per_socket': 56 if inconsistent else 28,
              'physical_cores': 112 if inconsistent else 56, 'cpu_model': 'Intel Xeon Gold 6348'} for i in range(6)]
    return manual_estate('vmware', rows, hosts, [{'name': 'Cluster', 'physical_cores': 336, 'threads': 672}])


def confirmation(source):
    return confirm_core_counts(source, [{'host_id': h['id'], 'physical_cores_per_cpu': 28} for h in source['hosts']],
                               actor='provisioned-architect', role='architect', confirmed_at='2026-10-15T12:00:00Z')


def settings(**updates):
    return {'target': 'ntt_dpc', 'reporting_currency': 'USD',
            'node_counts': {'primary': {'worker': 3, 'management_host': 2, 'control_plane': 3, 'infra': 3},
                            'dr': {'worker': 0, 'management_host': 0, 'control_plane': 0, 'infra': 0}},
            'fx': {'from_currency': 'EUR', 'to_currency': 'USD', 'rate': '1.1',
                   'as_of': '2026-10-15', 'version': 'planning-fx-1', 'evidence': 'Explicit planning FX assumption'},
            'retained_licensed_cores': 0, 'retention_evidence': 'All source hosts retire at renewal; no surviving commitment.',
            **updates}


def test_source_core_conflict_is_unknown_until_audited_confirmation():
    source = estate(inconsistent=True)
    original = deepcopy(source)
    before = assess(source, settings=settings())
    assert before['source']['core_count']['value'] is None
    assert before['source']['core_count']['reported_value'] == 672
    assert before['source']['core_count']['proposed_value'] == 336
    assert before['source']['core_count']['cluster_reported_value'] == 336
    assert all(s['savings_annual'] is None for s in before['licensing']['scenarios'])
    record = confirmation(source)
    after = assess(source, settings=settings(), confirmations=[record])
    assert after['source']['core_count']['value'] == 336
    assert after['source']['core_count']['status'] == 'confirmed'
    assert record['corrections'][0]['original_physical_cores'] == 112
    assert source == original
    assert after['quote_ready'] is False


def test_confirmation_is_scoped_to_inventory_and_authority():
    source = estate(inconsistent=True)
    with pytest.raises(PermissionError):
        confirm_core_counts(source, [{'host_id': 'h0', 'physical_cores_per_cpu': 28}],
                            actor='customer', role='customer', confirmed_at='2026-10-15')
    record = confirmation(source)
    other = estate(count=3, inconsistent=True)
    result = assess(other, settings=settings(), confirmations=[record])
    assert result['source']['core_count']['value'] is None
    assert any('different source' in message for message in result['issues'])
    source['hosts'][0]['physical_cores'] = 56
    with pytest.raises(ValueError, match='immutable'):
        assess(source)


def test_fx_and_retained_licences_never_default_to_free():
    no_fx = assess(estate(), settings=settings(fx=None,source_rates={p:{'rate':200,'currency':'EUR','evidence':'Customer quote','version':'1','as_of':'2026-10-17'} for p in ('vvf','vcf')}))
    assert all(s['source_annual'] is None and s['savings_annual'] is None for s in no_fx['licensing']['scenarios'])
    no_retention = assess(estate(), settings=settings(retained_licensed_cores=None))
    assert all(s['source_annual'] is not None and s['savings_annual'] is None for s in no_retention['licensing']['scenarios'])
    assert no_retention['tco']['status'] == 'incomplete'
    assert all(s['roi_percent'] is None for s in no_retention['tco']['scenarios'])


def test_vvf_vcf_are_alternatives_with_exact_currency_and_scope():
    result = assess(estate(count=42), settings=settings())
    scenarios = result['licensing']['scenarios']
    assert [s['product'] for s in scenarios] == ['vvf', 'vcf']
    assert scenarios[0]['source_annual'] == '71240.40'
    assert scenarios[1]['source_annual'] == '133883.90'
    assert result['target']['licensing']['annual'] == '38400.00'
    assert scenarios[0]['savings_annual'] == '32840.40'
    assert all(s['scope'] == 'software_licensing_only' for s in scenarios)
    assert all(s['reference']['status'] == 'planning_reference' for s in scenarios)
    assert result['tco']['status'] == 'incomplete'


def test_graph_authority_counts_every_platform_node_including_dr_and_aap_only_guests():
    from services.ntt.licensing import dpc
    graph = {'platform': 'openshift_virtualization', 'nodes': [], 'management': {'profile': 'ntt_dpc', 'nodes': {}, 'licensing': {}}}
    for zone in ('Primary', 'Recovery'):
        graph['management']['licensing'][zone] = dpc(3, 2, 42)
        for role in ('worker', 'management_host', 'control_plane', 'infra'):
            ident = zone + role
            graph['nodes'].append({'id': ident, 'zone': zone, 'quantity': 2 if role == 'management_host' else 3})
            graph['management']['nodes'][ident] = {'role': role}
    result = assess(estate(42), graph, settings())
    target = result['target']['licensing']
    assert target['licensed_nodes'] == 10
    assert target['aap_guest_vms'] == 84
    assert target['annual'] == '76800.00'
    assert target['node_count_basis'] == 'solution_graph'


def test_excluded_vms_remain_in_baseline_and_do_not_release_host_licences():
    result = assess(estate(), settings=settings(include_powered_off=False, retained_licensed_cores=None))
    assert result['source']['summary']['workloads'] == 2
    assert result['source']['selected_summary']['workloads'] == 1
    assert len(result['workloads']) == 2
    assert result['target']['licensing']['aap_guest_vms'] == 1
    assert result['source']['core_count']['value'] == 336
    assert all(s['retained_annual'] is None for s in result['licensing']['scenarios'])


def test_missing_source_capacity_is_not_zero_or_a_compatibility_pass():
    source = manual_estate('private_cloud', [{'name': 'Unknown VM', 'vcpu': None, 'ram_gib': 16, 'disk_gib': None}])
    result = assess(source, settings=settings())
    assert result['source']['summary']['vcpu'] is None
    assert result['source']['summary']['vcpu_known_subtotal'] == 0
    assert result['source']['core_count']['value'] is None
    assert result['workloads'][0]['capacity']['status'] == 'unknown'
    assert result['workloads'][0]['compatibility']['status'] == 'unknown'
    assert result['readiness']['status'] == 'needs_evidence'


@pytest.mark.parametrize('value', [True, -1, float('nan'), float('inf'), 'NaN'])
def test_invalid_cost_inputs_fail_closed(value):
    with pytest.raises(ValueError):
        assess(estate(), settings=settings(target_rates={'ove': value}))


def test_source_inventory_is_allowlisted_and_vmware_cannot_be_target():
    source = manual_estate('vmware', [{'name': 'App', 'vcpu': 2, 'ram_gib': 4, 'sku': 'VMWARE', 'price': 10, 'role': 'admin'}])
    assert not {'sku', 'price', 'role'} & set(source['workloads'][0])
    with pytest.raises(ValueError, match='source only'):
        assess(source, settings={'target': 'vmware'})
    with pytest.raises(ValueError):
        manual_estate('other', [{'name': 'App'}])


@pytest.mark.parametrize('target', ['ntt_shared', 'ntt_dpc', 'aws', 'azure', 'gcp'])
def test_supported_target_paths_have_truthful_incomplete_tco(target):
    result = assess(estate(), settings=settings(target=target))
    assert result['target']['target'] == target
    assert not result['quote_ready']
    assert result['tco']['status'] == 'incomplete'
    if target in ('aws', 'azure', 'gcp'):
        assert result['target']['cloud_estimate']['cost_scope'] == 'compute_only'
        assert result['target']['cloud_estimate']['snapshot_sha256']
        assert all(s['savings_annual'] is None for s in result['licensing']['scenarios'])


def test_source_cloud_requires_exact_inventory_dimensions():
    source = manual_estate('aws', [{'name': 'Cloud VM', 'vcpu': 2, 'ram_gib': 4}])
    result = assess(source, settings=settings(target='azure'))
    assert result['source']['cloud_estimate']['annual'] is None
    assert not result['source']['cloud_estimate']['complete']
    assert result['source']['cloud_estimate']['lines'][0]['status'] == 'unpriced'


def test_explicit_tco_zero_requires_evidence_and_partial_tco_remains_unknown():
    costs = {side: {category: {'annual': 0, 'currency': 'USD', 'evidence': 'No incremental cost in this reviewed scenario.'}
                    for category in TCO_CATEGORIES} for side in ('source', 'target')}
    costs['migration'] = {'one_time': 10000, 'currency': 'USD', 'evidence': 'Implementation estimate v1'}
    result = assess(estate(), settings=settings(cost_inputs=costs))
    assert result['tco']['status'] == 'planning_estimate'
    assert result['tco']['scenarios'][0]['roi_percent'] is not None
    costs['source'].pop('operations')
    result = assess(estate(), settings=settings(cost_inputs=costs))
    assert result['tco']['status'] == 'incomplete'
    assert result['tco']['scenarios'][0]['roi_percent'] is None
    costs['target']['operations'].pop('evidence')
    with pytest.raises(ValueError, match='evidence'):
        assess(estate(), settings=settings(cost_inputs=costs))


def test_rvtools_physical_inventory_is_separate_and_formula_is_not_evaluated():
    book = Workbook(); sheet = book.active; sheet.title = 'vInfo'
    sheet.append(['VM', 'CPUs', 'Memory', 'Disk GiB', 'Guest OS', 'Powerstate', 'Datacenter', 'Cluster', 'Host'])
    sheet.append(['App', 4, 16384, 100, 'Ubuntu Linux', 'poweredOn', 'Mumbai', 'Legacy', 'host-1'])
    sheet = book.create_sheet('vHost')
    sheet.append(['Host', '# CPU', 'Cores per CPU', '# Cores', 'CPU Model', 'vCenter', 'VMware price', 'Licence key'])
    sheet.append(['host-1', 2, 56, 112, 'Intel Xeon Gold 6348', 'secret-vcenter', 500, 'secret-key'])
    sheet.append(['host-2', 2, '=28*2', 112, 'Intel Xeon Gold 6348'])
    sheet = book.create_sheet('vCluster'); sheet.append(['Name', 'Num Cores', 'Num Threads'])
    sheet.append(['Legacy', 112, 224])
    stream = BytesIO(); book.save(stream)
    preview = parse_rvtools(stream.getvalue(), 'aws')
    source = preview['source_estate']
    assert source['hosts'][0]['physical_cores'] == 112
    assert source['hosts'][1]['cores_per_socket'] is None
    assert source['issues'][0]['field'] == 'cores_per_socket'
    assert source['workloads'][0]['source_host_label'] == 'host-1'
    assert 'source_host_label' not in preview['workloads'][0]
    assert 'target' not in source['workloads'][0]
    assert 'secret-' not in str(source)
    assert preview['workloads'][0]['target'] == 'aws'


def test_from_solution_preserves_individual_imports_without_inventing_source_hosts():
    source = estate()
    result = from_solution({'workloads': source['workloads']}, 'vmware')
    assert result['summary']['workloads'] == 2
    assert result['hosts'] == []
    assert assess(result)['source']['core_count']['value'] is None


def test_from_solution_expands_conversation_vm_quantities_and_no_host_inference():
    result = from_solution({'nodes': [{'id': 'app', 'sku': 'vm-m', 'label': 'Application', 'quantity': 10, 'zone': 'Primary'}]})
    assert result['summary']['workloads'] == 10
    assert len({row['id'] for row in result['workloads']}) == 10
    assert result['hosts'] == []


def test_dpc_estimate_cannot_disagree_with_governed_candidate_prices():
    from services.ntt.licensing import dpc
    graph = {'platform': 'openshift_virtualization', 'nodes': [{'id': 'physical', 'quantity': 5, 'zone': 'Primary'}],
             'management': {'profile': 'ntt_dpc', 'nodes': {'physical': {'role': 'worker'}}, 'licensing': {'Primary': dpc(3, 2, 2)}}}
    with pytest.raises(ValueError, match='governed pricebook'):
        assess(estate(), graph, settings(target_rates={'ove': 1}))


def test_rvtools_host_physical_cores_override_model_labels_and_cluster_summaries():
    from services.ntt.intake import estate_fingerprint
    source=estate(inconsistent=True)
    source['input_format']='rvtools';source['fingerprint']=estate_fingerprint(source)
    result=assess(source,settings=settings())
    assert result['source']['core_count']['value']==672
    assert result['source']['core_count']['status']=='reported'
    assert all(h['proposed_cores_per_socket'] is None for h in result['source']['hosts'])
    assert not any('CPU model' in i for i in result['issues'])
    assert all(s['source_annual'] is not None for s in result['licensing']['scenarios'])


def test_reference_rates_default_to_usd_and_explicit_currency_is_preserved():
    from services.ntt.migration import _source_rate
    usd=_source_rate('vvf',{})
    assert usd['currency']=='USD' and usd['rate']=='212.0250'
    custom={'rate':200,'currency':'EUR','evidence':'Customer renewal quote','version':'1','as_of':'2026-10-17'}
    assert _source_rate('vvf',{'source_rates':{'vvf':custom}})['currency']=='EUR'
