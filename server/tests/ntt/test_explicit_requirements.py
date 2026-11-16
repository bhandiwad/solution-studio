from services.ntt.domain import new_solution, checks, price
from services.ntt.conversation import apply_proposal
from services.ntt.requirements import reconcile_vm_count
import pytest

pytestmark = pytest.mark.usefixtures('design_provider_boundary')

BRIEF='We run a loan origination platform on 30 VMs with PostgreSQL and Kafka. We need dedicated Palo Alto firewalls in HA, a DMZ, 99.95% uptime, five-year audit logging and DR with RPO under 5 minutes.'

def test_unsized_vm_capacity_and_named_firewall_are_visible_and_unpriced():
    s=new_solution('Loan platform','hybrid',BRIEF)
    vms=[n for n in s['nodes'] if n['sku'] in ('vm-s','vm-m','vm-l','vm-xl') and n['zone']=='Primary' or n.get('requirement_kind')=='vm_capacity']
    assert s['facts']['vm_count']==30 and sum(n['quantity'] for n in vms)==30
    pa=next(n for n in s['nodes'] if 'Palo Alto' in n['label'])
    assert pa['sku']=='custom' and pa['quantity']==1 and 'HA pair' in pa['label']
    assert any(c['key']=='custom-'+pa['id'] and c['level']=='blocking' for c in checks(s))

def test_mapping_pending_capacity_does_not_delete_the_mapped_component():
    s=new_solution('Loan platform','hybrid',BRIEF)
    pending=next(n for n in s['nodes'] if n['sku']=='vm-m')
    pending['sku']='vm-l'
    changed=reconcile_vm_count(s)
    assert pending in changed['nodes']
    assert not any(n['sku']=='custom' and n.get('requirement_kind')=='vm_capacity' for n in changed['nodes'])

def test_proposal_adds_unpriced_vendor_and_services_without_fake_catalog_price():
    s=new_solution('Loan platform','hybrid','')
    p={'answers':{},'facts':{'vm_count':30},'components':[], 'unpriced_components':[
        {'name':'Palo Alto dedicated firewall HA pair','quantity':1,'reason':'Two members, throughput pending','kind':'firewall'},
        {'name':'Partner API DMZ','quantity':1,'reason':'Separate isolated segment','kind':'network'}]}
    changed=apply_proposal(s,p)
    assert len([n for n in changed['nodes'] if n['sku']=='custom' and n['zone']=='Primary'])==2
    assert price(changed)['monthly']==0 and not price(changed)['complete']
    assert sum(n['quantity'] for n in changed['nodes'] if n['sku']=='vm-m' and n['zone']=='Primary')==30
    again=apply_proposal(changed,p)
    assert len(again['nodes'])==len(changed['nodes'])

def test_model_cannot_silently_drop_explicit_vm_total_or_named_firewall(monkeypatch):
    import json
    from types import SimpleNamespace
    from services.ntt.conversation import design
    from chat.backend.agent import providers
    class Model:
        async def ainvoke(self,messages):
            return SimpleNamespace(content=json.dumps({'message':'VM sizing is pending.','proposal':{'answers':{},'facts':{'vm_count':2},'components':[]}}),response_metadata={})
    monkeypatch.setattr(providers,'create_chat_model',lambda *a,**kw:Model())
    s=new_solution('Loan platform','shared','')
    result=design(BRIEF,{'solution':s,'revision':1,'rule_results':[]},[])
    assert result['proposal']['facts']['vm_count']==30
    preview=result['preview_solution']
    assert preview['mode']=='hybrid'
    assert next(n for n in preview['nodes'] if 'Palo Alto' in n['label'])['placement']=='dedicated'
    assert sum(n['quantity'] for n in preview['nodes'] if n['sku'] in ('vm-s','vm-m','vm-l','vm-xl') or n.get('requirement_kind')=='vm_capacity')==30


def test_model_unsized_vm_line_is_not_duplicated_by_capacity_reconciliation():
    s=new_solution('Loan platform','hybrid','')
    p={'answers':{},'facts':{'vm_count':30},'components':[], 'unpriced_components':[
        {'name':'Virtual machines (application tiers) — 30 total, sizes TBD','quantity':30,'reason':'Sizes pending','kind':'service'}]}
    changed=apply_proposal(s,p)
    assert sum(n['quantity'] for n in changed['nodes'] if n['zone']=='Primary' and (n['sku'] in ('vm-s','vm-m','vm-l','vm-xl') or n['sku']=='custom'))==30
    p['region']='Bengaluru';p['recovery_region']='Mumbai'
    changed=apply_proposal(s,p)
    assert changed['region']=='Bengaluru' and changed['recovery_region']=='Mumbai'


@pytest.mark.parametrize('brief,expected',[
    ('10 RHEL 9 VMs, 1 TB storage, backup, no DR',10),
    ('12 Windows Server 2022 VMs',12),
    ('7 Ubuntu 24.04 LTS virtual machines',7),
    ('20 Red Hat Enterprise Linux 9.4 VMs',20),
    ('9 VMs running RHEL 9',9),
    ('RHEL 9 VMs',None),
    ('Windows Server 2022 virtual machines',None),
    ('Ubuntu 24.04 VMs',None),
])
def test_vm_quantities_are_not_guest_os_versions(brief,expected):
    from services.ntt.requirements import capture_explicit
    solution=capture_explicit({'mode':'shared','facts':{},'nodes':[],'edges':[]},brief)
    assert solution['facts'].get('vm_count')==expected
