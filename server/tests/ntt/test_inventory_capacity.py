"""Regression estate extracted through the RVTools intake column allow-list."""
import json
from io import BytesIO
from pathlib import Path

from openpyxl import Workbook

from services.ntt.assumptions import collect
from services.ntt.catalog import is_vm
from services.ntt.design import apply_intake, compile_solution
from services.ntt.domain import new_solution, price
from services.ntt.intake import parse_rvtools


def sample_preview():
    fixture=json.loads(Path(__file__).with_name('fixtures').joinpath('rvtools_42_workloads.json').read_text())
    book=Workbook();sheet=book.active;sheet.title='vInfo'
    sheet.append(['VM','CPUs','Memory','Total disk capacity MiB','OS according to the configuration file','Powerstate','Datacenter','Cluster'])
    for w in fixture['workloads']:
        sheet.append([w['name'],w['vcpu'],w['ram_gib']*1024,w['disk_gib']*1024,w['guest_os'],w['power_state'],w['site'],w['cluster_label']])
    out=BytesIO();book.save(out)
    return parse_rvtools(out.getvalue(),'openshift_virtualization')


def test_42_workload_estate_has_exact_capacity_management_and_storage():
    preview=sample_preview()
    assert preview['summary']=={'workloads':42,'vcpu':170,'ram_gib':420,'disk_gib':15164,'incomplete':False,'environments':{'production':30,'nonproduction':12},'networks':{}}
    result=apply_intake(new_solution('Inventory estate','dedicated','Migration inventory'),preview)
    imported=[n for n in result['nodes'] if n['id'].startswith('intake-')]
    assert len(imported)==42 and all(is_vm(n['sku']) and n['quantity']==1 for n in imported)
    assert {n['label'] for n in imported}=={w['name'] for w in preview['workloads']}
    roles=[n['role'] for n in result['management']['nodes'].values()]
    assert roles.count('control_plane')==3 and roles.count('infra')==3 and roles.count('worker')==4
    storage=next(n for n in result['nodes'] if n['id']=='inventory-storage')
    assert storage['quantity']==17
    assert result['intake']['storage_plan']['status']=='assumed'
    assert sum(n['quantity'] for n in result['nodes'] if n['sku']=='managed-24')==42
    assert 'storage' not in result['answers']
    assert next(a for a in collect(result) if a['id']=='inventory-storage')['status']=='assumed'
    assert not price(result)['complete']
    assert compile_solution(result)==result
    reapplied=apply_intake(result,preview)
    assert len([n for n in reapplied['nodes'] if n['id']=='inventory-storage'])==1
    assert next(n for n in reapplied['nodes'] if n['id']=='inventory-storage')['quantity']==17
    from services.ntt.topology import wire, primary_services
    rewired=wire(result)
    platform=result['management']['nodes']
    assert all(not (e['kind']=='traffic' and e['id'].startswith('flow-') and (e['source'] in platform or e['target'] in platform)) for e in rewired['edges'])
    assert not any(n['id'] in platform for n in primary_services(result))
    assert len([e for e in rewired['edges'] if e['label']=='NTT-managed OS operations'])==42


def test_unknown_disk_does_not_claim_complete_storage():
    preview=sample_preview();preview['workloads'][0]['disk_gib']=None
    result=apply_intake(new_solution('Incomplete estate','dedicated','Migration inventory'),preview)
    assert result['intake']['storage_plan']['status']=='incomplete'
    assert result['intake']['storage_plan']['known_workloads']==41
    assert 'block_tb' not in result['facts']


def test_inventory_does_not_shrink_explicit_larger_storage():
    source=new_solution('Larger storage estate','shared','Need 30 TB storage')
    result=apply_intake(source,sample_preview())
    assert sum(n['quantity'] for n in result['nodes'] if n['sku']=='block' and n['zone']=='Primary')==30


def test_followup_compilation_wires_backup_as_protection_not_live_app_storage():
    from services.ntt.conversation import apply_proposal
    result=apply_intake(new_solution('Protection estate','dedicated','Migration inventory'),sample_preview())
    result=compile_solution(apply_proposal(result,{'answers':{'backup_scope':'All 42 imported workloads'},'components':[
        {'sku':'backup-repo','quantity':17,'zone':'Primary','placement':'dedicated','reason':'One full copy planning baseline; retention not confirmed.'},
        {'sku':'NTT-BKP-CV-LIC-VM','quantity':42,'zone':'Primary','placement':'dedicated','reason':'Protection for imported workloads.'},
        {'sku':'NTT-MS-BKP','quantity':1,'zone':'Primary','placement':'dedicated','reason':'Backup operations.'},
    ]}))
    repo=next(n for n in result['nodes'] if n['sku']=='backup-repo')
    links=[e for e in result['edges'] if e['target']==repo['id']]
    assert len([e for e in links if e['source'].startswith('intake-') and e['kind']=='backup'])==42
    assert not any(e['label']=='App volumes' for e in links)
    assert any(e['source']==repo['id'] and e['label']=='Managed backup operations' for e in result['edges'])
