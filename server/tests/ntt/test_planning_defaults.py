from services.ntt.domain import new_solution, checks
from services.ntt.conversation import apply_proposal
from services.ntt.topology import plan, role
from services.ntt.design_contract import dr_requested


def test_simple_vm_request_has_exact_capacity_no_database_no_dr():
    s=new_solution('VM hosting','shared','I need 10 VMs, 1TB storage, Backup and no DR')
    assert sum(n['quantity'] for n in s['nodes'] if n['sku']=='vm-m')==10
    assert next(n for n in s['nodes'] if n['sku']=='block')['quantity']==1
    assert next(n for n in s['nodes'] if n['sku']=='managed-24')['quantity']==10
    assert s['platform']=='openshift_virtualization' and s['facts']['management_model']=='managed'
    assert not any(n['sku'] in ('db','dr') or n['zone']=='Recovery' for n in s['nodes'])
    assert not dr_requested(s)
    built=plan(s)
    assert 'recovery_plan' not in built and not any(n['zone']=='Recovery' for n in built['nodes'])
    assert not any('database' in c['key'] or 'dr-' in c['key'] for c in checks(s))


def test_default_can_be_resized_without_readding_medium_vms():
    s=new_solution('VM hosting','shared','10 VMs, 1TB storage, Backup and no DR')
    vm=next(n for n in s['nodes'] if n['sku']=='vm-m')
    p={'answers':{},'facts':{},'remove_components':[vm['id']],'components':[{'sku':'vm-l','quantity':10,'zone':'Primary','reason':'Customer selected 8 vCPU and 32 GB RAM'}]}
    result=apply_proposal(s,p)
    assert sum(n['quantity'] for n in result['nodes'] if n['sku']=='vm-l')==10
    assert not any(n['sku']=='vm-m' for n in result['nodes'])


def test_dr_network_is_automatic_but_workload_modes_need_confirmation():
    s=new_solution('Recovery','shared','10 VMs with PostgreSQL, 1TB storage, backup and DR')
    s=plan(s)
    for n in s['nodes']:
        if n['zone']!='Primary':continue
        if role(n) in ('internet','firewall','load_balancer'):
            assert s['recovery_plan'][n['id']]['decision']=='include'
            assert s['recovery_plan'][n['id']]['mode']=='hot'
            assert next(t for t in s['nodes'] if t.get('recovery_of')==n['id'])['sku']==n['sku']
        if role(n) in ('app','database'):
            assert s['recovery_plan'][n['id']]['mode']=='unknown'
    assert not any(c['key'].startswith(('dr-scope-initial-internet','dr-mode-initial-firewall','dr-mode-initial-lb')) for c in checks(s))


def test_explicit_no_dr_removes_proposed_recovery_and_stays_off():
    s=plan(new_solution('Recovery','shared','10 VMs with backup and DR'))
    changed=apply_proposal(s,{'answers':{'dr_scope':'No DR requested.'},'facts':{},'components':[]})
    assert not dr_requested(changed)
    assert not any(n['zone']=='Recovery' for n in plan(changed)['nodes'])


def test_backup_is_retained_when_removing_legacy_recovery_site():
    s=new_solution('Backup','shared','10 VMs, 1TB of storage, backup')
    next(n for n in s['nodes'] if n['sku']=='backup')['zone']='Recovery'
    changed=apply_proposal(s,{'answers':{'dr_scope':'No DR'},'facts':{},'components':[]})
    assert next(n for n in changed['nodes'] if n['sku']=='backup')['zone']=='Primary'
    assert changed['facts']['block_tb']==1


def test_unsolicited_database_proposal_is_rejected_before_application(monkeypatch):
    import json
    import pytest
    from types import SimpleNamespace
    from services.ntt.conversation import design
    from services.platform.workspaces import Conflict
    from chat.backend.agent import providers
    class Model:
        async def ainvoke(self,messages):
            return SimpleNamespace(content=json.dumps({'message':'Add a database.', 'proposal':{'answers':{},'facts':{},'components':[{'sku':'db','quantity':1,'zone':'Primary','reason':'Unrequested database'}]}}),response_metadata={})
    monkeypatch.setattr(providers,'create_chat_model',lambda *args,**kw:Model())
    s=new_solution('VM hosting','shared','10 VMs, 1TB storage, Backup and no DR')
    with pytest.raises(Conflict):design('Review my VM requirement',{'solution':s,'revision':1,'rule_results':[]},[])
    assert not any(n['sku']=='db' for n in s['nodes'])
