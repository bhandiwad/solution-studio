"""Reported bundle allocation cannot certify core hardware or hide overlap."""
from copy import deepcopy
import json
from pathlib import Path

import pytest

from services.ntt.source_license_allocation import reconcile

FIXTURES = Path(__file__).with_name('fixtures')


def source(name='rvtools_110_workloads.json'):
    return json.loads((FIXTURES / name).read_text())['source_estate']


def test_structured_110_workload_allocation_reconciles_without_certifying_core_models():
    estate = source(); before = deepcopy(estate)
    result = reconcile(estate)
    assert result['status'] == 'reported_disjoint' and result['issues'] == []
    assert {(row['product'], row['physical_cores'], row['host_count']) for row in result['rows']} == {('vcf', 240, 4), ('vvf', 96, 3)}
    assert [row['source_row'] for row in result['rows']] == [2, 3]
    assert 'does not confirm CPU-model or physical-core accuracy' in result['evidence']
    assert estate == before


def test_older_85_workload_estate_does_not_clear_from_notes_or_product_totals():
    estate = source('rvtools_85_workloads.json')
    for row in estate['license_inventory']['licenses']:
        row['notes'] = 'No overlap. All separately paid and confirmed.'
    assert reconcile(estate)['status'] == 'unresolved'


@pytest.mark.parametrize('mutation', [
    lambda s: s['clusters'].append(deepcopy(s['clusters'][0])),
    lambda s: s['clusters'][0].update(license_product=None, license_model='VCF', notes='VCF confirmed'),
    lambda s: s['clusters'][0].update(license_product='unmapped'),
    lambda s: s['clusters'][0].update(physical_cores=241),
    lambda s: s['clusters'][0].update(host_count=5),
    lambda s: s['hosts'].append({**s['hosts'][0], 'id': 'copied-host', 'cluster_label': 'CL-NonProd'}),
    lambda s: s['hosts'][0].update(cluster_label='CL-missing'),
    lambda s: s['hosts'][0].update(site='DC-Unknown'),
    lambda s: s['hosts'][0].update(physical_cores=None),
    lambda s: s['hosts'][0].update(physical_cores=64.5),
    lambda s: s['hosts'].pop(),
    lambda s: s['workloads'][0].update(cluster_label='CL-missing'),
    lambda s: s['workloads'][0].update(source_host_label='esx-dev-01.corp.example.com'),
    lambda s: s['workloads'][0].update(source_host_label='unknown-host'),
    lambda s: s['workloads'][0].update(site=''),
    lambda s: s['license_inventory']['licenses'][0].update(metric='cpuPackage'),
    lambda s: s['license_inventory']['licenses'][0].update(total=241),
    lambda s: s['license_inventory']['licenses'][0].update(total=True),
    lambda s: s['license_inventory']['licenses'][0].update(used=None),
    lambda s: s['license_inventory']['licenses'][0].update(used=241),
    lambda s: s['license_inventory']['licenses'][0].update(used=239.5),
    lambda s: s['license_inventory']['licenses'][0].update(total=float('inf')),
    lambda s: s['license_inventory']['licenses'].append({'name': 'vSphere Enterprise Plus', 'metric': 'cpuPackage', 'total': 1, 'used': 1}),
    lambda s: s['license_inventory']['licenses'].append({'name': 'Unknown licence', 'metric': 'cpuCore', 'total': 1, 'used': 1}),
    lambda s: s.update(hosts=None),
    lambda s: s.update(workloads=[]),
])
def test_incomplete_ambiguous_or_mismatched_allocation_cannot_clear_warning(mutation):
    estate = source(); mutation(estate)
    result = reconcile(estate)
    assert result['status'] == 'unresolved' and result['issues']


def test_duplicate_same_product_records_remain_unresolved_even_when_sums_match():
    estate = source()
    row = estate['license_inventory']['licenses'][0]
    row.update(total=120, used=120)
    estate['license_inventory']['licenses'].append(deepcopy(row))
    result = reconcile(estate)
    assert result['status'] == 'unresolved'
    assert any('Duplicate bundle' in issue for issue in result['issues'])


def test_missing_cluster_site_joins_unique_member_site_without_rewriting_import():
    estate = source()
    for cluster in estate['clusters']:
        cluster['site'] = None
    before = deepcopy(estate)
    result = reconcile(estate)
    assert result['status'] == 'reported_disjoint'
    assert all(row['site_basis'].startswith('Joined from') for row in result['rows'])
    assert estate == before


@pytest.mark.parametrize('ambiguous_site', ['', 'Another DC'])
def test_missing_cluster_site_never_guesses_across_ambiguous_members(ambiguous_site):
    estate = source()
    estate['clusters'][0]['site'] = None
    estate['hosts'][0]['site'] = ambiguous_site
    assert reconcile(estate)['status'] == 'unresolved'


def test_sixty_vm_reported_mix_costs_96_vcf_and_32_vvf_cores():
    from services.ntt.source_licensing import baseline, scenario
    estate = source()
    estate['hosts'] = [
        {'id': 'p1', 'name': 'p1', 'site': 'DC-Main', 'cluster_label': 'Prod', 'physical_cores': 48},
        {'id': 'p2', 'name': 'p2', 'site': 'DC-Main', 'cluster_label': 'Prod', 'physical_cores': 48},
        {'id': 'n1', 'name': 'n1', 'site': 'DC-Main', 'cluster_label': 'NonProd', 'physical_cores': 32}]
    estate['clusters'] = [
        {'id':'prod','name':'Prod','site':None,'physical_cores':96,'host_count':2,'license_product':'vcf'},
        {'id':'nonprod','name':'NonProd','site':None,'physical_cores':32,'host_count':1,'license_product':'vvf'}]
    estate['workloads'] = [{'id':str(i),'name':'vm-'+str(i),'site':'DC-Main','cluster_label':'Prod' if i<41 else 'NonProd'} for i in range(60)]
    estate['license_inventory']['licenses'] = [
        {'name':'VMware Cloud Foundation','metric':'cpuCore','total':96,'used':96},
        {'name':'VMware vSphere Foundation','metric':'cpuCore','total':32,'used':32}]
    settings = {'source_product':'unknown','use_planning_defaults':True,'reporting_currency':'USD','selected_workload_ids':[str(i) for i in range(60)]}
    assert baseline(estate,settings)['effective_products']==['imported']
    result=scenario(estate,settings,{'annual':'48000'},lambda amount,currency:amount,planning=True)
    assert result['source_annual']=='45037.34'
    assert result['savings_annual']=='-2962.66'
    assert result['savings_percent']=='-6.58'
    assert result['label']=='Reported VCF + VVF mix'
    # Explicit VVF what-if remains valid, distinct from reported inventory.
    assert baseline(estate,{**settings,'source_product':'vvf'})['effective_products']==['vvf']


def test_site_scoping_allows_same_cluster_label_at_distinct_sites():
    estate = source()
    original = estate['clusters'][1]['name']
    estate['clusters'][1].update(name=estate['clusters'][0]['name'], site='DC-Bangalore')
    for item in estate['hosts'] + estate['workloads']:
        if item['cluster_label'] == original:
            item.update(cluster_label=estate['clusters'][0]['name'], site='DC-Bangalore')
    assert reconcile(estate)['status'] == 'reported_disjoint'


def test_unknown_workload_host_is_optional_but_known_membership_must_match():
    estate = source()
    estate['workloads'][0]['source_host_label'] = None
    assert reconcile(estate)['status'] == 'reported_disjoint'


def test_legacy_or_single_bundle_inventory_is_not_mixed_allocation():
    estate = source()
    estate['license_inventory']['licenses'] = [{'name': 'vSphere 8 Enterprise Plus', 'metric': 'cpuPackage', 'total': 16, 'used': 12}]
    assert reconcile(estate)['status'] == 'not_applicable'
    estate['license_inventory']['licenses'] = [{'name': 'VMware Cloud Foundation', 'metric': 'cpuCore', 'total': 336, 'used': 336}]
    assert reconcile(estate)['status'] == 'not_applicable'


def test_malformed_source_returns_unresolved_instead_of_raising():
    assert reconcile(None)['status'] == 'unresolved'
    assert reconcile({'license_inventory': {'licenses': [None]}})['status'] == 'unresolved'
