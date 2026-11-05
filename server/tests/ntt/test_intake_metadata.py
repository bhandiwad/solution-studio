from collections import Counter
from io import BytesIO
import json
from pathlib import Path

import pytest
from openpyxl import Workbook, load_workbook

from services.ntt.intake import parse_rvtools, estate_fingerprint
from services.ntt.migration import manual_estate


def inventory(*, formula=False, duplicate=False):
    book = Workbook()
    sheet = book.active
    sheet.title = 'vInfo'
    sheet.append(['VM', 'CPUs', 'Memory', 'Disk GiB', 'Guest OS', 'Powerstate', 'Datacenter', 'Cluster', 'Annotation', 'Folder', 'Network #1'])
    sheet.append(['app', 4, 8192, 100, 'RHEL 9', 'poweredOn', 'Mumbai', 'CL-Prod', 'Owner:team | Env: DEV', '/Production', 'VLAN100-Fallback'])
    sheet.append(['template', 2, 4096, 20, 'Windows Server 2022', 'poweredOff', 'Mumbai', 'CL-Prod', 'Env: TPL', '/Templates', None])
    if duplicate:
        sheet.append(['app', 4, 8192, 100, 'RHEL 9', 'poweredOn', 'Bangalore', 'CL-Prod', 'Env: PRD'])
    sheet = book.create_sheet('vNetwork')
    sheet.append(['VM', 'NIC label', 'Network', 'VLAN ID', 'Connected', 'Datacenter', 'Cluster', 'VM UUID'])
    sheet.append(['app', 'NIC 1', 'VLAN110-App', 125, True, 'Mumbai', 'CL-Prod', 'source-object-not-allowed'])
    sheet.append(['app', 'NIC 2', 'VLAN120-DB', None, False, 'Mumbai', 'CL-Prod'])
    if formula:
        sheet.append(['template', 'NIC 1', '=HYPERLINK("https://invalid.example")', '=100+20', True, 'Mumbai', 'CL-Prod'])
    sheet = book.create_sheet('vDatastore')
    sheet.append(['Name', 'Capacity MiB', 'Provisioned MiB', 'In Use MiB', 'Free MiB', '# VMs', 'Datacenter'])
    sheet.append(['shared-store', 1024000, 122880, 81920, 942080, 2, 'Mumbai'])
    sheet = book.create_sheet('vDisk')
    sheet.append(['VM', 'Disk', 'Capacity MiB', 'Path', 'Datacenter', 'Cluster'])
    sheet.append(['app', 'Disk 1', 102400, '[shared-store] app/disk.vmdk', 'Mumbai', 'CL-Prod'])
    sheet.append(['template', 'Disk 1', 20480, '[shared-store] template/disk.vmdk', 'Mumbai', 'CL-Prod'])
    sheet = book.create_sheet('vLicense')
    sheet.append(['Name', 'Key', 'Cost Unit', 'Total', 'Used', 'Expiration Date'])
    sheet.append(['VMware vSphere 8 Enterprise Plus', 'MUST-NEVER-APPEAR-KEY', 'cpuPackage', 16, 12, 'Never'])
    out = BytesIO(); book.save(out)
    return out.getvalue()


def test_environment_and_multiple_networks_keep_source_provenance():
    parsed = parse_rvtools(inventory(), 'openshift_virtualization')
    app, template = parsed['workloads']
    assert app['environment'] == 'nonproduction' and app['environment_source'] == 'annotation'
    assert template['environment'] == 'template' and template['cluster_label'] == 'CL-Prod'
    first, second = app['networks']
    assert first['vlan_id'] == '125' and first['vlan_hint'] == '110'
    assert first['vlan_source'] == 'explicit_column' and first['vlan_status'] == 'reported'
    assert second['vlan_id'] == '120' and second['vlan_status'] == 'assumed' and second['connected'] is False
    assert first['name'] == 'VLAN110-App' and first['source'] == 'vNetwork'
    assert 'source-object-not-allowed' not in json.dumps(parsed)
    assert not any('firewall' in key or 'sku' in key for key in app)


def test_shared_storage_is_counted_once_and_links_do_not_change_disk_allocations():
    parsed = parse_rvtools(inventory(), 'openshift_virtualization')
    storage = parsed['storage_inventory']
    assert storage['summary']['capacity_gib'] == 1000
    assert storage['summary']['provisioned_gib'] == 120
    assert storage['summary']['used_gib'] == 80 and storage['summary']['free_gib'] == 920
    assert sum(w['disk_gib'] for w in parsed['workloads']) == 120
    assert len({w['storage'][0]['datastore_id'] for w in parsed['workloads']}) == 1
    assert parsed['source_estate']['storage_inventory'] == storage
    assert estate_fingerprint(parsed['source_estate']) == parsed['source_estate']['fingerprint']


def test_source_licences_never_import_keys_or_claim_modern_subscription_rights():
    parsed = parse_rvtools(inventory(), 'openshift_virtualization')
    licensed = parsed['license_inventory']
    assert licensed['source_product'] == 'unknown'
    assert licensed['licenses'][0]['metric'] == 'cpuPackage'
    assert licensed['licenses'][0]['total'] == 16
    assert 'MUST-NEVER-APPEAR-KEY' not in json.dumps(parsed)
    assert all('VMware' not in json.dumps(w) for w in parsed['workloads'])


def test_mixed_bundle_inventory_preserves_textual_entitlements_without_inventing_quantities():
    book = load_workbook(BytesIO(inventory()))
    del book['vLicense']
    sheet = book.create_sheet('vLicense')
    sheet.append(['Name', 'Key', 'Cost Unit', 'Total', 'Used', 'Expiration Date', 'Notes'])
    sheet.append(['VMware vSphere Foundation (VVF)', 'NEVER-IMPORT', 'cpuCore', 288, 288, '2027-06-30', 'Reported coverage'])
    sheet.append(['VMware Cloud Foundation (VCF)', 'NEVER-IMPORT', 'cpuCore', 224, 168, '2026-12-31', 'Partial production coverage'])
    sheet.append(['vSAN Enterprise (entitlement)', 'NEVER-IMPORT', 'capacity', '1 TiB per core', 'N/A', '2026-12-31', 'Included with VCF core licenses.'])
    sheet.append(['VMware vCenter Server 8 Standard', 'NEVER-IMPORT', 'server', 1, 1, '2027-06-30', 'Copied key ABCDE-12345-ABCDE-12345-ABCDE'])
    out = BytesIO(); book.save(out)
    result = parse_rvtools(out.getvalue(), 'openshift_virtualization')
    licenses = result['license_inventory']
    assert licenses['source_product'] == 'unknown'
    assert licenses['detected_products'] == ['vcf', 'vvf'] and licenses['composition'] == 'mixed'
    assert [e['total'] for e in licenses['licenses']] == [288, 224, None, 1]
    entitlement = licenses['licenses'][2]
    assert entitlement['total_text'] == '1 TiB per core' and entitlement['used_text'] == 'N/A'
    assert entitlement['capacity_status'] == {'total': 'textual', 'used': 'missing'}
    assert entitlement['notes'] == 'Included with VCF core licenses.'
    assert not any(i['sheet'] == 'vLicense' for i in result['issues'])
    assert 'NEVER-IMPORT' not in json.dumps(result) and 'ABCDE-12345' not in json.dumps(result)
    assert result['source_estate']['license_inventory'] == licenses
    assert estate_fingerprint(result['source_estate']) == result['source_estate']['fingerprint']
    assert not any('sku' in w or 'price' in w for w in result['workloads'])


@pytest.mark.parametrize('value', ['NaN', '-1', 'unlimited', '=2+2'])
def test_invalid_core_quantities_do_not_become_textual_entitlements(value):
    book = load_workbook(BytesIO(inventory()))
    sheet = book['vLicense']
    sheet['D2'] = value
    sheet['C2'] = 'cpuCore'
    out = BytesIO(); book.save(out)
    result = parse_rvtools(out.getvalue(), 'aws')
    assert result['license_inventory']['licenses'][0]['total'] is None
    assert any(i['sheet'] == 'vLicense' and i['field'] == 'total' for i in result['issues'])


def test_formula_metadata_is_not_executed_and_duplicate_vm_networks_do_not_cross_sites():
    parsed = parse_rvtools(inventory(formula=True, duplicate=True), 'aws')
    assert any(i['sheet'] == 'vNetwork' and i['field'] == 'network_name' for i in parsed['issues'])
    template = parsed['workloads'][1]
    assert template['networks'][0]['name'] is None and template['networks'][0]['vlan_id'] is None
    assert len(parsed['workloads'][0]['networks']) == 2
    assert len(parsed['workloads'][2]['networks']) == 0


def test_manual_baseline_preserves_generic_metadata_but_cannot_add_prices_or_roles():
    row = parse_rvtools(inventory(), 'openshift_virtualization')['workloads'][0]
    estate = manual_estate('vmware', [{**row, 'role': 'admin', 'price': 1}])
    saved = estate['workloads'][0]
    assert saved['networks'] == row['networks'] and saved['storage'] == row['storage']
    assert saved['environment'] == 'nonproduction'
    assert 'role' not in saved and 'price' not in saved
    with pytest.raises(ValueError):
        manual_estate('vmware', [{**row, 'networks': [{'connected': 'yes'}]}])
    with pytest.raises(ValueError, match='numeric'):
        manual_estate('vmware', [{**row, 'storage': [{'allocated_gib': 'bad'}]}])


def test_original_42_workload_fixture_retains_exact_scope_and_source_totals():
    fixture = json.loads((Path(__file__).parent / 'fixtures/rvtools_42_workloads.json').read_text())
    workloads = fixture['workloads']
    assert Counter(w['environment'] for w in workloads) == {'production': 28, 'nonproduction': 12, 'template': 2}
    assert sum(w['vcpu'] for w in workloads) == 170 and sum(w['ram_gib'] for w in workloads) == 420
    assert sum(w['disk_gib'] for w in workloads) == 15164
    assert len([n for w in workloads for n in w['networks']]) == 42
    assert len({n['vlan_id'] for w in workloads for n in w['networks']}) == 6
    assert all(n['vlan_status'] == 'assumed' for w in workloads for n in w['networks'])
    assert len([d for w in workloads for d in w['storage']]) == 69
    assert fixture['storage_inventory']['summary']['capacity_gib'] == 45056
    assert fixture['storage_inventory']['summary']['provisioned_gib'] == 15584
    assert fixture['storage_inventory']['summary']['used_gib'] == 9656.865234375
    assert fixture['license_inventory']['source_product'] == 'unknown'


def test_85_workload_export_preserves_mixed_licences_and_unresolved_source_scope():
    fixture = json.loads((Path(__file__).parent / 'fixtures/rvtools_85_workloads.json').read_text())
    workloads, source = fixture['workloads'], fixture['source_estate']
    assert len(workloads) == 85
    assert sum(w['vcpu'] for w in workloads) == 348
    assert sum(w['ram_gib'] for w in workloads) == 1140
    assert sum(w['disk_gib'] for w in workloads) == 26340
    assert Counter(w['power_state'] for w in workloads) == {'poweredOn': 80, 'poweredOff': 5}
    assert Counter(w['environment'] for w in workloads) == {'production': 59, 'nonproduction': 26}
    assert {w['site'] for w in workloads} == {'DC-Mumbai'}
    assert len(source['hosts']) == 6 and sum(h['sockets'] for h in source['hosts']) == 12
    # Preserve inconsistent source counts; the model string is not authority to silently rewrite them.
    assert sum(h['physical_cores'] for h in source['hosts']) == 288
    assert sum(c['physical_cores'] for c in source['clusters']) == 288
    assert {h['cores_per_socket'] for h in source['hosts']} == {16, 24, 32}
    assert all('6348' in h['cpu_model'] and h['threads'] is None for h in source['hosts'])
    assert all(w['networks'] == [] and w['storage'] == [] for w in workloads)
    storage = source['storage_inventory']['summary']
    assert storage['capacity_gib'] == 45056
    assert storage['provisioned_gib'] == 11669.921875
    assert storage['used_gib'] == 7636.71875
    # Source datastore measures must not replace or be multiplied by VM allocations.
    assert storage['provisioned_gib'] < sum(w['disk_gib'] for w in workloads)
    licenses = source['license_inventory']
    assert licenses['composition'] == 'mixed' and licenses['source_product'] == 'unknown'
    assert licenses['detected_products'] == ['vcf', 'vvf']
    assert [(e['metric'], e['total'], e['used']) for e in licenses['licenses']] == [
        ('cpuCore', 288, 288), ('cpuCore', 224, 168), ('capacity', None, None), ('server', 1, 1)]
    assert source['fingerprint'] == estate_fingerprint(source)
    assert not any('sku' in w or 'price' in w for w in workloads)


def test_cluster_licence_model_is_source_evidence_only_and_never_evaluates_formulas():
    book = load_workbook(BytesIO(inventory()))
    sheet = book.create_sheet('vCluster')
    sheet.append(['Name', 'Datacenter', 'NumHosts', 'Num Cores', 'License Model', 'License Key'])
    sheet.append(['CL-Prod', 'Mumbai', 4, 240, 'VCF', 'NEVER-IMPORT'])
    sheet.append(['CL-NonProd', 'Mumbai', 3, 96, 'VMware vSphere Foundation', 'NEVER-IMPORT'])
    sheet.append(['Unresolved', 'Mumbai', 1, 32, '=VCF', 'NEVER-IMPORT'])
    sheet.append(['Unrecognized', 'Mumbai', 1, 32, 'ABCDE-12345-ABCDE-12345-ABCDE', 'NEVER-IMPORT'])
    out = BytesIO(); book.save(out)
    result = parse_rvtools(out.getvalue(), 'openshift_virtualization')
    clusters = result['source_estate']['clusters']
    assert [c['license_product'] for c in clusters] == ['vcf', 'vvf', 'unknown', 'unknown']
    assert clusters[0]['license_model'] == 'VCF' and clusters[0]['source_row'] == 2
    assert clusters[2]['license_model'] is None
    assert any(i['field'] == 'license_model' for i in result['source_estate']['issues'])
    assert 'NEVER-IMPORT' not in json.dumps(result) and 'ABCDE-12345' not in json.dumps(result)
    assert all('license_model' not in w and 'license_product' not in w and 'sku' not in w for w in result['workloads'])
    assert estate_fingerprint(result['source_estate']) == result['source_estate']['fingerprint']


def test_110_workload_export_retains_reported_disjoint_cluster_licence_allocations():
    fixture = json.loads((Path(__file__).parent / 'fixtures/rvtools_110_workloads.json').read_text())
    workloads, source = fixture['workloads'], fixture['source_estate']
    assert len(workloads) == 110
    assert sum(w['vcpu'] for w in workloads) == 516
    assert sum(w['ram_gib'] for w in workloads) == 1720
    assert sum(w['disk_gib'] for w in workloads) == 20290
    assert Counter(w['power_state'] for w in workloads) == {'poweredOn': 100, 'poweredOff': 10}
    assert Counter(w['environment'] for w in workloads) == {'production': 75, 'nonproduction': 35}
    assert len(source['hosts']) == 7 and sum(h['sockets'] for h in source['hosts']) == 14
    assert sum(h['physical_cores'] for h in source['hosts']) == 336
    assert sum(h['ram_gib'] for h in source['hosts']) == 3968
    clusters = {c['name']: c for c in source['clusters']}
    assert clusters['CL-Prod']['license_product'] == 'vcf' and clusters['CL-Prod']['physical_cores'] == 240
    assert clusters['CL-NonProd']['license_product'] == 'vvf' and clusters['CL-NonProd']['physical_cores'] == 96
    for name, cluster in clusters.items():
        hosts = [h for h in source['hosts'] if h['cluster_label'] == name and h['site'] == cluster['site']]
        assert len(hosts) == cluster['host_count']
        assert sum(h['physical_cores'] for h in hosts) == cluster['physical_cores']
        assert all(w['source_host_label'] in {h['name'] for h in hosts} for w in source['workloads'] if w['cluster_label'] == name)
    assert [e['total'] for e in source['license_inventory']['licenses']] == [240, 96, 1]
    # Raw model/count conflict and absence of NIC/disk detail remain visible, not corrected by licence matching.
    assert {h['cores_per_socket'] for h in source['hosts']} == {16, 24, 32}
    assert all('6348' in h['cpu_model'] for h in source['hosts'])
    assert all(w['networks'] == [] and w['storage'] == [] for w in workloads)
    assert source['storage_inventory']['summary']['capacity_gib'] == 45056
    assert source['storage_inventory']['summary']['provisioned_gib'] == 13281.25
    assert source['storage_inventory']['summary']['used_gib'] == 8496.09375
    assert source['fingerprint'] == estate_fingerprint(source)
