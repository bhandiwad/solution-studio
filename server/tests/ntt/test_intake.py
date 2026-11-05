"""Intake must preserve requirements without importing the source platform."""
from io import BytesIO
import json
from zipfile import ZIP_DEFLATED, ZipFile

import pytest
from openpyxl import Workbook
from services.ntt.intake import parse_rvtools, normalize_target


def workbook_bytes(rows, disk_rows=None):
    book = Workbook()
    sheet = book.active
    sheet.title = 'vInfo'
    for row in rows:
        sheet.append(row)
    if disk_rows:
        sheet = book.create_sheet('vDisk')
        for row in disk_rows:
            sheet.append(row)
    # A worksheet full of platform objects must not produce any runtime objects.
    sheet = book.create_sheet('vLicense')
    sheet.append(['VMware SKU', 'vCenter', 'NSX', 'Price'])
    sheet.append(['VCF-CORE', 'vc01', 'network-controller', 999])
    stream = BytesIO();book.save(stream)
    return stream.getvalue()


HEAD = ['VM', 'CPUs', 'Memory', 'OS according to the configuration file',
        'Powerstate', 'Datacenter', 'Cluster', 'VMware license', 'Price', 'vCenter',
        'OS according to the VMware Tools']
ROW = ['checkout-01', 4, 16384, 'Red Hat Enterprise Linux 9', 'poweredOn',
       'Mumbai', 'legacy-cluster', 'VCF-CORE', 100, 'vc-prod', 'other reported OS']


def test_generic_inventory_preserves_sizes_and_drops_platform_and_prices():
    raw = workbook_bytes([HEAD, ROW], [['VM', 'Capacity MiB'], ['checkout-01', 102400], ['checkout-01', 51200]])
    result = parse_rvtools(raw, 'OpenShift Virtualization')
    assert result['target'] == 'openshift_virtualization'
    workload = result['workloads'][0]
    assert workload['vcpu'] == 4
    assert workload['ram_gib'] == 16
    assert workload['disk_gib'] == 150
    assert workload['site'] == 'Mumbai'
    assert workload['cluster_label'] == 'legacy-cluster'
    assert workload['guest_os'] == ROW[3]
    assert not result['issues']
    assert not any(k in workload for k in ('sku', 'price', 'license', 'vCenter'))
    assert 'VCF-CORE' not in json.dumps(result)
    assert 'vc-prod' not in json.dumps(result)
    assert result['workloads'] == parse_rvtools(raw, 'openshift')['workloads']


def test_formula_and_missing_values_remain_unknown_not_zero_or_evaluated():
    row = ROW.copy(); row[1] = '=2+2'; row[3] = None
    result = parse_rvtools(workbook_bytes([HEAD, row]), 'aws')
    assert result['workloads'][0]['vcpu'] is None
    assert result['workloads'][0]['disk_gib'] is None
    assert result['summary']['incomplete']
    assert {'vcpu','disk_gib','guest_os'} <= {i['field'] for i in result['issues']}


def test_duplicate_names_do_not_silently_join_disks():
    row = ROW.copy(); row[5] = 'Bangalore'
    result = parse_rvtools(workbook_bytes([HEAD, ROW, row], [['VM','Capacity MiB'],['checkout-01',1024]]), 'azure')
    assert all(w['disk_gib'] is None for w in result['workloads'])
    assert any('Duplicate' in i['message'] for i in result['issues'])


def test_invalid_disk_makes_full_workload_disk_total_unknown():
    result = parse_rvtools(workbook_bytes([HEAD,ROW], [['VM','Capacity MiB'],['checkout-01',1024],['checkout-01','=1024']]), 'gcp')
    assert result['workloads'][0]['disk_gib'] is None


@pytest.mark.parametrize('target',['vmware','vcenter','openshift; vmware','unknown',''])
def test_only_explicit_targets(target):
    with pytest.raises(ValueError, match='out of scope'):
        normalize_target(target)


@pytest.mark.parametrize('value',[True,-1,0,float('inf'),'NaN','4x'])
def test_invalid_cpu_is_unknown(value):
    row=ROW.copy();row[1]=value
    result=parse_rvtools(workbook_bytes([HEAD,row]),'aws')
    assert result['workloads'][0]['vcpu'] is None
    assert result['summary']['incomplete']


def test_not_excel_and_macros_rejected():
    with pytest.raises(ValueError):
        parse_rvtools(b'not a workbook','openshift')
    with pytest.raises(ValueError,match='Only .xlsx'):
        parse_rvtools(workbook_bytes([HEAD,ROW]),'openshift','file.xlsm')
    archive=BytesIO()
    with ZipFile(archive,'w',ZIP_DEFLATED) as z:
        z.writestr('xl/vbaProject.bin',b'macro')
    with pytest.raises(ValueError,match='Macro'):
        parse_rvtools(archive.getvalue(),'openshift')


def test_xml_entity_and_zip_path_rejected():
    for path,body in [('xl/workbook.xml',b'<!DOCTYPE doc><doc/>'),('../file',b'x')]:
        stream=BytesIO()
        with ZipFile(stream,'w') as z:z.writestr(path,body)
        with pytest.raises(ValueError):parse_rvtools(stream.getvalue(),'openshift')


def test_empty_inventory_is_a_validation_error():
    with pytest.raises(ValueError,match='VM or Name'):
        parse_rvtools(workbook_bytes([]),'openshift')

def test_source_limits_are_enforced(monkeypatch):
    from services.ntt import intake
    raw=workbook_bytes([HEAD,ROW])
    monkeypatch.setattr(intake,'MAX_BYTES',20)
    with pytest.raises(ValueError,match='10 MB'):
        parse_rvtools(raw,'openshift')
    monkeypatch.setattr(intake,'MAX_BYTES',10*1024*1024)
    monkeypatch.setattr(intake,'MAX_ROWS',1)
    with pytest.raises(ValueError,match='10,000'):
        parse_rvtools(workbook_bytes([HEAD,ROW,ROW]),'openshift')
