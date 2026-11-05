from sample_estate import sample_estate as new_solution
import copy
import pytest
pytestmark = pytest.mark.usefixtures('design_provider_boundary')
from services.ntt.domain import  checks, validate
from services.ntt.conversation import apply_proposal
from services.ntt.rules import evaluate
from services.ntt.review import prepare
from services.ntt.rules import SEED

BRIEF="We're moving our e-commerce platform from two on-prem DCs to cloud, Mumbai as primary and Bangalore for DR. We need about 22 VMs (Linux and a couple of Windows), 20 TB block storage, 150 TB object storage, PostgreSQL, MySQL, MongoDB, Kafka, RabbitMQ and a Redis cache, all private and PCI-DSS compliant. Checkout must stay up at 99.95% with RPO 15 mins and RTO 1 hour, and handle 8x traffic during sale season. We want to go live before October and cut our current ₹4.2 Cr annual run cost by at least 30%."


def test_brief_counts_as_workload_and_is_preserved_in_full():
    s=new_solution('E-commerce','hybrid',BRIEF)
    assert s['brief']==BRIEF and s['answers']['workload']==BRIEF
    assert not any(c['key']=='question-workload' for c in checks(s))
    assert next(r for r in evaluate(s) if r['id']=='B01')['status']=='satisfied'
    assert prepare(s,{'version':1,'rules':SEED})['token']


def test_hybrid_preserves_shared_nodes_when_adding_dedicated_gpu():
    s=new_solution('Mixed','shared','')
    p={'mode':'hybrid','components':[{'sku':'gpu','placement':'dedicated','zone':'Primary','quantity':2,'reason':'Dedicated GPU tier'}]}
    changed=apply_proposal(s,p)
    assert changed['mode']=='hybrid' and all(n in changed['nodes'] for n in s['nodes'])
    assert not any(c['key'].startswith('tenancy-') for c in checks(changed))
    assert next(n for n in changed['nodes'] if n['sku']=='gpu')['placement']=='dedicated'
    with pytest.raises(ValueError):apply_proposal(s,{**p,'components':[{**p['components'][0],'placement':'shared'}]})


def test_same_sku_in_two_placements_does_not_overwrite_quantities():
    s=new_solution('Mixed','hybrid','')
    before=next(n['quantity'] for n in s['nodes'] if n['sku']=='block')
    changed=apply_proposal(s,{'components':[{'sku':'block','placement':'dedicated','zone':'Primary','quantity':20,'reason':'Dedicated volume tier'}]})
    assert sorted((n['placement'],n['quantity']) for n in changed['nodes'] if n['sku']=='block')==[('dedicated',20),('shared',before)]
    with pytest.raises(ValueError):apply_proposal(s,{'components':[{'sku':'block','zone':'Primary','quantity':20,'reason':'Placement missing'}]})


def test_hybrid_rules_cover_both_scopes_and_placement_violations_block():
    s=new_solution('Mixed','hybrid','')
    s=apply_proposal(s,{'components':[{'sku':'host','placement':'dedicated','zone':'Primary','quantity':2,'reason':'Private tier'}]})
    assert next(r for r in evaluate(s) if r['id']=='C05')['status']=='unknown'
    next(n for n in s['nodes'] if n['sku']=='host')['placement']='shared'
    assert any(c['key'].startswith('tenancy-') for c in checks(s))
    s['nodes'][0]['placement']='invented'
    with pytest.raises(ValueError):validate(s)


def test_legacy_nodes_are_normalized_before_hybrid_matching():
    s=new_solution('Mixed','shared','')
    for node in s['nodes']:node.pop('placement')
    updated=apply_proposal(s,{'mode':'hybrid','components':[{'sku':'block','placement':'dedicated','zone':'Primary','quantity':20,'reason':'Dedicated storage'}]})
    assert len([n for n in updated['nodes'] if n['sku']=='block'])==2


def test_managed_services_cover_each_placement_independently():
    s=new_solution('Mixed','hybrid','')
    s=apply_proposal(s,{'facts':{'management_model':'managed','management_tier':'24x7'},'components':[
        {'sku':'gpu','placement':'dedicated','zone':'Primary','quantity':2,'reason':'GPU tier'},
        {'sku':'managed-24','placement':'shared','zone':'Primary','quantity':4,'reason':'Shared operations'}]})
    assert next(r for r in evaluate(s) if r['id']=='M01')['status']=='violated'
    s=apply_proposal(s,{'components':[{'sku':'managed-24','placement':'dedicated','zone':'Primary','quantity':2,'reason':'GPU operations'}]})
    assert next(r for r in evaluate(s) if r['id']=='M01')['status']=='satisfied'


def test_exact_brief_reaches_model_with_extended_contract(monkeypatch):
    from chat.backend.agent import providers
    from services.ntt.conversation import design
    from types import SimpleNamespace
    import json
    captured=[]
    class Model:
        async def ainvoke(self,messages):
            captured.append(json.loads(messages[1][1]))
            return SimpleNamespace(content=json.dumps({'message':'Which VM tiers need dedicated placement, and which October year is the deadline?', 'proposal':{'answers':{'catalog_requests':'MySQL, MongoDB, Kafka, RabbitMQ, Redis','locations':'Mumbai primary; Bengaluru DR','compliance':'PCI-DSS required; not yet validated'},'facts':{'vm_count':22,'block_tb':20,'object_tb':150,'rpo_minutes':15,'rto_minutes':60,'peak_multiplier':8,'availability_percent':99.95,'annual_current_cost_inr':42000000,'cost_reduction_percent':30},'components':[]}}),response_metadata={})
    monkeypatch.setattr(providers,'create_chat_model',lambda *args,**kwargs:Model())
    s=new_solution('Commerce','hybrid',BRIEF)
    result=design('Analyze customer brief',{'solution':s,'revision':1,'rule_results':evaluate(s)},[])
    assert captured[0]['current_solution']['brief']==BRIEF
    assert captured[0]['current_date']
    assert result['proposal']['facts']['annual_current_cost_inr']*(1-result['proposal']['facts']['cost_reduction_percent']/100)==pytest.approx(29400000)
    updated=apply_proposal(s,result['proposal'])
    assert any(c['key']=='catalog-requests' for c in checks(updated))
