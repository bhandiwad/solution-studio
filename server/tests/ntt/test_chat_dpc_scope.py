"""Regression from the live Design Together DC/DR qualification brief."""
from copy import deepcopy
import pytest
from services.ntt import domain, design, requirements
from services.ntt.catalog import is_vm

BRIEF=('Provide 12 RHEL 9 application VMs, each 4 vCPU / 16 GiB RAM, with 3 TB block storage '
       'on NTT Dedicated Private Cloud. Mumbai primary and Bengaluru DR for all 12 application VMs. '
       'RPO 15 minutes, RTO 60 minutes. Daily backup, 30-day retention. Fully NTT managed. '
       'HA virtual Palo Alto firewall and F5 load balancers, Pure Storage, Rubrik backup, '
       'separate management and backup zones. No databases requested.')


def test_explicit_workload_count_and_recovery_objectives_reach_priced_dpc_graph():
    solution=domain.new_solution('Live brief regression','dedicated',BRIEF)
    assert solution['facts']['vm_count']==12
    assert solution['facts']['rpo_minutes']==15 and solution['facts']['rto_minutes']==60
    solution.setdefault('management',{})['profile']='ntt_dpc'
    solution['recovery_region']='Bengaluru'
    compiled=design.compile_solution(solution)
    for zone in ('Primary','Recovery'):
        assert sum(n['quantity'] for n in compiled['nodes'] if is_vm(n['sku']) and n['zone']==zone)==12
        assert sum(n['quantity'] for n in compiled['nodes'] if n['sku']=='dpc-palo' and n['zone']==zone)==2
    assert not any(n['sku']=='custom' and n.get('requirement_kind')=='firewall' for n in compiled['nodes'])
    assert domain.price(compiled)['complete']
    assert compiled['facts']['replication_interval_minutes']<=15
    assert compiled['facts']['restart_minutes']<60
    assert not any(n['sku']=='db' for n in compiled['nodes'])
    repeated=design.compile_solution(deepcopy(compiled))
    assert repeated==compiled, {key:([v for v in repeated[key] if v not in compiled[key]],[v for v in compiled[key] if v not in repeated[key]]) for key in ('nodes','edges') if repeated[key]!=compiled[key]}
    primary=next(n for n in compiled['nodes'] if is_vm(n['sku']) and n['zone']=='Primary')
    compiled['recovery_plan'][primary['id']]={'decision':'exclude','mode':'unknown','note':'Explicit customer exclusion.'}
    excluded=design.compile_solution(compiled)
    assert not any(n.get('recovery_of')==primary['id'] for n in excluded['nodes'])


@pytest.mark.parametrize('text,expected',[
    ('30 RHEL 9 application VMs',30),('12 application VMs running RHEL 9',12),
    ('RHEL 9 application VMs',None),('Windows Server 2022 VMs',None),
    ('22 Windows Server 2022 production VMs',22),('12 app VMs and 12 app VMs in DR',12),
    ('10 production VMs and 5 development VMs',None),
])
def test_vm_quantity_is_not_an_os_version_or_ambiguous_group(text,expected):
    solution=requirements.capture_explicit({'mode':'dedicated','nodes':[],'edges':[],'facts':{}},text)
    assert solution['facts'].get('vm_count')==expected


def test_additional_physical_firewall_is_not_hidden_by_the_dpc_bundle():
    solution=domain.new_solution('Distinct firewall','dedicated',BRIEF+' Additional physical Palo Alto PA-5410 required.')
    assert any(n['sku']=='custom' and n.get('requirement_kind')=='firewall' for n in solution['nodes'])



def test_explicit_chat_os_dr_journals_and_backup_objectives_are_priced_and_checked():
    from services.ntt import rule_infrastructure as infra
    from services.ntt.rule_context import Context
    source=domain.new_solution('Explicit guest scope','dedicated',BRIEF)
    source.setdefault('management',{})['profile']='ntt_dpc'
    source['recovery_region']='Bengaluru'
    source['answers']['network']='Private applications, not internet-facing.'
    compiled=design.compile_solution(source)
    assert not compiled.get('workloads'), 'Chat facts must not become fabricated RVTools evidence'
    for zone in ('Primary','Recovery'):
        assert sum(n['quantity'] for n in compiled['nodes'] if n['sku']=='linux' and n['zone']==zone)==12
    assert Context(compiled).os('rhel').value is True
    assert Context(compiled).os('windows').value is False
    assert Context(compiled).engines({'postgresql','oracle','sqlserver'}).value is False
    assert compiled['facts']['internet_facing'] is False
    assert compiled['facts']['rpo_minutes']==15
    assert compiled['facts']['backup_rpo_minutes']==1440
    assert infra.backup_frequency({'id':'BKP-002'},compiled,{})['status']=='satisfied'
    assert infra.recovery_storage({'id':'DR-005'},compiled,{})['status']=='satisfied'
    copy=next(n for n in compiled['nodes'] if n['sku']=='block' and n['zone']=='Recovery')
    assert copy['quantity']==4
    copy['quantity']=2
    changed=design.compile_solution(compiled)
    assert infra.recovery_storage({'id':'DR-005'},changed,{})['status']=='violated'


@pytest.mark.parametrize('brief',[
    '12 application VMs running a mix of RHEL and Windows.',
    '12 application VMs. 6 RHEL 9 VMs and 6 Windows Server 2022 VMs.',
    'Do not use 12 RHEL 9 application VMs.',
    'No 12 RHEL 9 application VMs.',
])
def test_ambiguous_or_negated_chat_os_never_invents_guest_inventory(brief):
    from services.ntt.guest_inventory import records
    s=domain.new_solution('OS scope','dedicated','12 application VMs')
    s['brief']=brief
    assert records(s)=={}


def test_explicit_sites_are_preserved_and_missing_dr_location_blocks_review():
    s=domain.new_solution('Explicit sites','dedicated',BRIEF)
    assert s['region']=='Mumbai' and s['recovery_region']=='Bengaluru'
    s.setdefault('management',{})['profile']='ntt_dpc'
    s=design.compile_solution(s)
    s['recovery_region']=''
    assert any(c['key']=='dr-location' for c in domain.checks(s))
