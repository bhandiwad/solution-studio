"""Real-workbook intake to target graph, plus model-authority regressions."""
from copy import deepcopy
from io import BytesIO

import pytest
from openpyxl import Workbook

from services.ntt.catalog import ACTIVE_BY_ID, is_vm
from services.ntt.conversation import apply_proposal, validate_proposal
from services.ntt.design import apply_intake, compile_solution
from services.ntt.domain import new_solution, checks, price, validate
from services.ntt.intake import parse_rvtools
from services.ntt.targets import TARGETS, executable_rule, forbidden_product


def inventory(target='openshift_virtualization', unknown=False):
    book=Workbook();sheet=book.active;sheet.title='vInfo'
    sheet.append(['VM','CPUs','Memory','Disk GiB','Guest OS','Powerstate','Datacenter','Cluster','VMware license','Price'])
    sheet.append(['app-linux',4,16384,100,'Red Hat Enterprise Linux 9','poweredOn','Mumbai','source-cluster','VCF-CORE',15])
    sheet.append(['app-windows',2,None if unknown else 8192,50,'Windows Server 2022','poweredOn','Mumbai','source-cluster','NSX-SKU',20])
    book.create_sheet('vCenter').append(['vc-prod','vSAN','vSphere'])
    data=BytesIO();book.save(data)
    return parse_rvtools(data.getvalue(),target)


@pytest.mark.parametrize('target',TARGETS)
def test_real_xlsx_to_production_graph_keeps_workloads_and_drops_source_platform(target):
    source=new_solution('Inventory migration','shared','Inventory migration to a supported cloud.')
    original=deepcopy(source)
    preview=inventory(target)
    result=apply_intake(source,preview)
    assert source==original
    assert result['platform']==target
    assert result['workloads']==preview['workloads']
    assert result['facts']['vm_count']==2
    assert [n['label'] for n in result['nodes'] if n['id'].startswith('intake-')]==['app-linux','app-windows']
    assert not any(forbidden_product(n) for n in result['nodes'])
    assert all(not any(token in n['sku'].lower() for token in ('vmware','vcf','nsx','vsan')) for n in result['nodes'])
    assert result['management']['nodes']
    assert not price(result)['complete']
    assert compile_solution(result)==result


def test_cloud_windows_mapping_is_unknown_and_linux_uses_its_pinned_snapshot():
    source=new_solution('Cloud migration','shared','Cloud workload inventory.')
    result=apply_intake(source,inventory('aws'))
    nodes={n['id']:n for n in result['nodes']}
    assert nodes['intake-1']['sku']=='cloud:aws:ap-south-1:m6i.xlarge'
    assert nodes['intake-2']['sku']=='custom'
    assert 'Linux' in nodes['intake-2']['note'] or 'Windows' in nodes['intake-2']['note']
    assert result['cloud_snapshot']['provider']=='aws'
    assert any(c['level']=='blocking' for c in checks(result))


def test_unknown_inventory_ram_is_not_a_default_vm_or_successful_host_fit():
    source=new_solution('Missing inventory sizing','shared','Review supplied inventory.')
    result=apply_intake(source,inventory(unknown=True))
    before={n['id']:n for n in result['nodes']}
    assert before['intake-2']['sku']=='custom'
    assert result['workloads'][1]['ram_gib'] is None
    assert result['management']['placement']['Primary']['status']=='unknown'
    assert any(c['level']=='blocking' for c in checks(result))
    followup=apply_proposal(result,{'answers':{'backup_scope':'All imported workloads'}})
    assert sum(n['quantity'] for n in followup['nodes'] if is_vm(n['sku']) and n['zone']=='Primary')==1
    assert next(n for n in followup['nodes'] if n['id']=='intake-2')['sku']=='custom'


@pytest.mark.parametrize('field',['price','discount','role','approval','approvals','diagram','shape','pricebook','cloud_snapshot','management'])
def test_model_cannot_propose_authority_prices_or_rendering(field):
    with pytest.raises(ValueError):validate_proposal({field:'injected'})


@pytest.mark.parametrize('field',['price','floor','role','approval','shape','position'])
def test_model_component_schema_does_not_grant_price_or_shape_authority(field):
    proposal={'components':[{'sku':'vm-m','quantity':1,'zone':'Primary','reason':'requested',field:'injected'}]}
    with pytest.raises(ValueError):validate_proposal(proposal)


def test_vmware_cannot_enter_target_catalog_or_executable_pack():
    assert not any(forbidden_product(item) for item in ACTIVE_BY_ID.values())
    assert not executable_rule({'id':'VMW-001','category':'VMware licensing','definition':{'then':'Count physical cores'}})
    assert executable_rule({'id':'OCP-001','category':'OpenShift','definition':{'then':'Use physical cores'}})
    source=new_solution('Targets','shared','Cloud environment')
    with pytest.raises(ValueError):validate({**source,'platform':'vmware'})
    with pytest.raises(ValueError):validate_proposal({'platform':'vmware'})
    ident=source['nodes'][0]['id']
    with pytest.raises(ValueError):apply_proposal(source,{'node_updates':[{'id':ident,'platform':'vmware'}]})
    with pytest.raises(ValueError):validate_proposal({'components':[{'sku':'hypervisor','quantity':64,'zone':'Primary','reason':'source inventory licence'}]})


def test_oversized_intake_apply_is_rejected_without_partial_mutation():
    source=new_solution('Large migration','shared','Inventory migration')
    before=deepcopy(source);preview=inventory()
    preview['workloads']=preview['workloads']*76
    with pytest.raises(ValueError,match='at most 150'):
        apply_intake(source,preview)
    assert source==before
