"""The conversational proposer is constrained to the selected pinned target."""
from copy import deepcopy
import json
from types import SimpleNamespace

import pytest

pytestmark = pytest.mark.usefixtures("design_provider_boundary")
from services.ntt import conversation
from services.ntt.catalog import items_for
from services.ntt.design import compile_solution
from services.ntt.domain import new_solution
from services.ntt.targets import TARGETS


def solution_for(target):
    result=new_solution('Target design','shared','Two application workloads; backup and no DR.')
    result['platform']=target
    return compile_solution(result)


@pytest.mark.parametrize('target',TARGETS)
def test_schema_and_validation_use_the_pinned_target_catalog(target):
    solution=solution_for(target)
    expected=items_for(solution['pricebook'])
    schema=conversation.response_schema(solution)['properties']['proposal']['properties']
    assert set(schema['components']['items']['properties']['sku']['enum'])==set(expected)
    item=next(row for row in expected.values() if row.get('family')=='compute_vm')
    proposed={'components':[{'sku':item['id'],'quantity':2,'zone':'Primary','reason':'Requested workload capacity'}]}
    assert conversation.validate_proposal(proposed,solution)['components'][0]['sku']==item['id']
    if target!='openshift_virtualization':
        assert all(row.get('provider')==target for row in expected.values())
        bad={'components':[{'sku':'vm-m','quantity':2,'zone':'Primary','reason':'Wrong target'}]}
        with pytest.raises(ValueError,match='catalog'):conversation.validate_proposal(bad,solution)
        with pytest.raises(ValueError,match='catalog'):conversation.apply_proposal(solution,bad)
    managed={key for key,value in solution['management']['nodes'].items() if value.get('generated')}
    assert not managed & set(schema['node_updates']['items']['properties']['id']['enum'])
    assert not managed & set(schema['remove_components']['items']['enum'])
    with pytest.raises(ValueError,match='server owns'):
        conversation.validate_proposal({'remove_components':[next(iter(managed))]},solution)


@pytest.mark.parametrize('target',TARGETS)
def test_model_context_matches_schema_and_does_not_leak_other_target_templates(target,monkeypatch):
    from chat.backend.agent import providers
    solution=solution_for(target);before=deepcopy(solution);seen={}
    class Model:
        async def ainvoke(self,messages):
            context=json.loads(messages[1][1]);seen['context']=context
            assert 'cloud cost' not in messages[0][1].lower() or 'commercial approval' in messages[0][1]
            return SimpleNamespace(content=json.dumps({'message':'Please confirm the application requirements.','proposal':{'answers':{},'facts':{},'components':[]}}),response_metadata={})
    def factory(*args,**kwargs):seen['schema']=kwargs['model_kwargs']['response_format']['json_schema']['schema'];return Model()
    monkeypatch.setattr(providers,'create_chat_model',factory)
    result=conversation.design('Keep the selected target and confirm the workload.',{'solution':solution,'revision':3,'rule_results':[]},[])
    assert result['solution_revision']==3 and result['proposal']['platform']==target
    assert solution==before
    catalog_ids={row['id'] for row in seen['context']['catalog']}
    schema_ids=set(seen['schema']['properties']['proposal']['properties']['components']['items']['properties']['sku']['enum'])
    assert catalog_ids==schema_ids==set(items_for(solution['pricebook']))
    assert seen['context']['catalog_version']==solution['pricebook']
    assert not any('vmware' in str(row).lower() or 'ntt-vmw' in str(row).lower() for row in seen['context']['sku_templates'])
    if target!='openshift_virtualization':assert seen['context']['sku_templates']==[]


@pytest.mark.parametrize('target',TARGETS)
@pytest.mark.parametrize('field',['price','role','approvals','shape','diagram'])
def test_target_context_cannot_expand_proposal_authority(target,field):
    solution=solution_for(target)
    with pytest.raises(ValueError):conversation.validate_proposal({field:'injected'},solution)


def test_mismatched_cloud_pricebook_fails_closed():
    solution=solution_for('aws');solution['platform']='azure'
    with pytest.raises(ValueError,match='pin'):conversation.response_schema(solution)
    with pytest.raises(ValueError,match='pin'):conversation.validate_proposal({'components':[]},solution)


@pytest.mark.parametrize('label',['VMs','Linux VMs','Windows VMs','Windows Server virtual machines','RHEL VMs','Ubuntu VMs','Rocky Linux VMs'])
def test_explicit_vm_count_accepts_known_os_labels(label):
    from services.ntt.requirements import capture_explicit
    solution={'mode':'shared','facts':{},'nodes':[],'edges':[]}
    assert capture_explicit(solution,'Need 10 '+label)['facts']['vm_count']==10


def test_mixed_or_unknown_workload_adjectives_do_not_invent_a_total():
    from services.ntt.requirements import capture_explicit
    for text in ('Need 10 special VMs','10 Linux VMs and 2 Windows VMs','Version 10 Linux supports VMs'):
        assert 'vm_count' not in capture_explicit({'mode':'shared','facts':{},'nodes':[],'edges':[]},text)['facts']


def test_dedicated_openshift_brief_keeps_all_ten_workloads_and_accepts_proposal(monkeypatch):
    from chat.backend.agent import providers
    brief='Need 10 Linux VMs, 4 vCPU and 16 GiB each, 1 TB storage and backup on dedicated OpenShift Virtualization in Mumbai. No DR.'
    solution=compile_solution(new_solution('Dedicated workload','dedicated',brief))
    assert solution['facts']['vm_count']==10
    assert sum(n['quantity'] for n in solution['nodes'] if n['sku']=='vm-m')==10
    assert not any(n.get('requirement_kind')=='vm_capacity' for n in solution['nodes'])
    proposed={'facts':{'vm_count':10},'components':[{'sku':'vm-m','quantity':10,'zone':'Primary','placement':'dedicated','reason':'Requested 10 Linux workloads, each 4 vCPU and 16 GiB.'}]}
    class Model:
        async def ainvoke(self,messages):
            return SimpleNamespace(content=json.dumps({'message':'I have captured the workload and no-DR requirement. Please confirm backup retention.','proposal':proposed}),response_metadata={})
    monkeypatch.setattr(providers,'create_chat_model',lambda *args,**kwargs:Model())
    result=conversation.design(brief,{'solution':solution,'revision':1,'rule_results':[]},[])
    preview=result['preview_solution']
    assert preview['mode']=='dedicated' and preview['facts']['vm_count']==10
    assert sum(n['quantity'] for n in preview['nodes'] if n['sku']=='vm-m')==10
    assert not any(n['zone']=='Recovery' or n['sku']=='db' for n in preview['nodes'])


def test_environment_switch_uses_active_catalog_tenancy():
    solution=solution_for('openshift_virtualization')
    updated=conversation.apply_proposal(solution,{'mode':'dedicated'})
    assert updated['mode']=='dedicated'
    assert all(n['placement']=='dedicated' for n in updated['nodes'])


def test_validation_logging_reports_bounded_local_reason_not_response(monkeypatch,caplog):
    from chat.backend.agent import providers
    solution=solution_for('openshift_virtualization')
    secret='PRIVATE MODEL PAYLOAD MUST NOT APPEAR'
    class Model:
        calls=0
        async def ainvoke(self,messages):
            self.calls+=1
            proposal={'components':[{'sku':secret,'quantity':2,'zone':'Primary','reason':secret}]} if self.calls==1 else {'components':[]}
            return SimpleNamespace(content=json.dumps({'message':secret,'proposal':proposal}),response_metadata={})
    model=Model()
    monkeypatch.setattr(providers,'create_chat_model',lambda *args,**kwargs:model)
    conversation.design('Confirm the workload.',{'solution':solution,'revision':1,'rule_results':[]},[])
    assert 'issue=Unsupported catalog proposal.' in caplog.text
    assert secret not in caplog.text
    assert len(conversation.validation_issue(ValueError('a'*1000)))==300
    assert secret not in conversation.validation_issue(KeyError(secret))
    assert secret not in conversation.validation_issue(json.JSONDecodeError('Invalid JSON',secret,0))


@pytest.mark.parametrize('pending_count',[9,10])
@pytest.mark.parametrize('model_total',[None,1,10])
def test_explicit_count_precedes_pending_capacity_validation_on_stale_estate(monkeypatch,pending_count,model_total):
    from chat.backend.agent import providers
    brief='Need 10 Linux VMs, 4 vCPU and 16 GiB each, 1 TB storage and backup on dedicated OpenShift Virtualization in Mumbai. No DR.'
    solution=compile_solution(new_solution('Older dedicated estate','dedicated','Need VMs, storage and backup. No DR.'))
    solution['brief']=brief
    assert sum(n['quantity'] for n in solution['nodes'] if n['sku']=='vm-m')==1
    proposed={'facts':{'vm_count':model_total},'components':[],'unpriced_components':[{'kind':'vm_capacity','name':'VMs awaiting allocation','quantity':pending_count,'reason':'Outstanding workload capacity.'}]}
    class Model:
        async def ainvoke(self,messages):
            return SimpleNamespace(content=json.dumps({'message':'Please confirm backup retention.','proposal':proposed}),response_metadata={})
    monkeypatch.setattr(providers,'create_chat_model',lambda *args,**kwargs:Model())
    result=conversation.design(brief,{'solution':solution,'revision':1,'rule_results':[]},[])
    assert result['proposal']['facts']['vm_count']==10
    assert not result['proposal'].get('unpriced_components')
    assert sum(n['quantity'] for n in result['preview_solution']['nodes'] if n['sku']=='vm-m')==10
    assert not any(n.get('requirement_kind')=='vm_capacity' for n in result['preview_solution']['nodes'])
    assert sum(n['quantity'] for n in solution['nodes'] if n['sku']=='vm-m')==1


def test_catalog_sku_proposals_cannot_update_generated_load_balancers():
    solution=solution_for('openshift_virtualization')
    # No application LB remains, so the matching SKU exists only in the platform stencil.
    generated={ident for ident,meta in solution['management']['nodes'].items() if meta.get('generated')}
    removed={n['id'] for n in solution['nodes'] if n['sku']=='lb' and n['id'] not in generated}
    solution['nodes']=[n for n in solution['nodes'] if n['id'] not in removed]
    solution['edges']=[e for e in solution['edges'] if e['source'] not in removed and e['target'] not in removed]
    before={n['id']:deepcopy(n) for n in solution['nodes'] if n['id'] in generated}
    changed=conversation.apply_proposal(solution,{'components':[{'sku':'lb','quantity':2,'zone':'Primary','reason':'Dedicated application traffic balancing.'}]})
    for node in changed['nodes']:
        if node['id'] in before:assert node==before[node['id']]
    application=[n for n in changed['nodes'] if n['sku']=='lb' and n['id'] not in generated]
    assert len(application)==1 and application[0]['quantity']==2


@pytest.mark.parametrize('target',TARGETS)
def test_unpriced_target_catalog_exposes_no_reserved_instance_choices(target):
    solution=solution_for(target);solution['term']=36
    schema=conversation.response_schema(solution)['properties']['proposal']['properties']['node_updates']['items']
    assert schema['properties']['commitment_months']['enum']==[0,None]
    node=next(n for n in solution['nodes'] if n['id'] in conversation._editable_node_ids(solution))
    for commitment in (12,36,True):
        with pytest.raises(ValueError,match='eligible reservation'):
            conversation.validate_proposal({'node_updates':[{'id':node['id'],'commitment_months':commitment}]},solution)
    assert conversation.validate_proposal({'node_updates':[{'id':node['id'],'commitment_months':None}]},solution)
    assert conversation.validate_proposal({'node_updates':[{'id':node['id'],'commitment_months':0}]},solution)


def test_reserved_choice_schema_matches_each_sku_and_contract_length():
    from sample_estate import sample_estate
    solution=sample_estate('Existing priced reservation','shared','')
    solution['term']=12
    schema=conversation.response_schema(solution)['properties']['proposal']['properties']['node_updates']['items']
    assert len(schema['anyOf'])==2
    actual={ident:variant['properties']['commitment_months']['enum'] for variant in schema['anyOf'] for ident in variant['properties']['id']['enum']}
    vm=next(n for n in solution['nodes'] if n['sku']=='vm-m')
    storage=next(n for n in solution['nodes'] if n['sku']=='block')
    assert actual[vm['id']]==[0,12,None]
    assert actual[storage['id']]==[0,None]
    conversation.validate_proposal({'node_updates':[{'id':vm['id'],'commitment_months':12}]},solution)
    with pytest.raises(ValueError,match='eligible reservation'):
        conversation.validate_proposal({'node_updates':[{'id':vm['id'],'commitment_months':36}]},solution)
    with pytest.raises(ValueError,match='eligible reservation'):
        conversation.validate_proposal({'node_updates':[{'id':storage['id'],'commitment_months':12}]},solution)


def test_model_sees_purchase_eligibility_separate_from_contract(monkeypatch):
    from chat.backend.agent import providers
    solution=solution_for('openshift_virtualization');solution['term']=36
    class Model:
        async def ainvoke(self,messages):
            assert 'Never infer a 12- or 36-month reservation from the opportunity contract term.' in messages[0][1]
            context=json.loads(messages[1][1])
            assert context['current_solution']['term']==36
            assert context['purchase_options']==[]
            assert 'only 0 (on-demand)' in context['other_purchase_options']
            return SimpleNamespace(content=json.dumps({'message':'Please confirm the backup retention.','proposal':{'components':[]}}),response_metadata={})
    monkeypatch.setattr(providers,'create_chat_model',lambda *args,**kwargs:Model())
    result=conversation.design('Need VMs and backup.',{'solution':solution,'revision':1,'rule_results':[]},[])
    assert not result['proposal'].get('node_updates')


def test_inventory_backed_chat_keeps_every_workload_and_cannot_collapse_allocations(monkeypatch):
    from chat.backend.agent import providers
    from services.ntt.design import apply_intake
    from services.ntt.catalog import is_vm
    workloads=[{'id':f'w-{i}','name':f'app-{i}','vcpu':2 if i%2 else 4,'ram_gib':4 if i%2 else 16,'disk_gib':100,'guest_os':'Linux','power_state':'poweredOff' if i<3 else 'poweredOn','site':'Mumbai','cluster_label':'source-only'} for i in range(42)]
    preview={'source':'RVTools','source_sha256':'a'*64,'target':'openshift_virtualization','workloads':workloads,'issues':[],'summary':{'workloads':42,'vcpu':126,'ram_gib':420,'disk_gib':4200,'incomplete':False}}
    solution=apply_intake(new_solution('Imported application estate','dedicated','Review imported workloads'),preview)
    before=deepcopy(solution)
    class Model:
        async def ainvoke(self,messages):
            context=json.loads(messages[1][1])
            assert len(context['current_solution']['workloads'])==42
            assert context['current_solution']['workloads'][-1]['name']=='app-41'
            assert 'contextual checkbox choices' in messages[0][1]
            assert 'ask at most two' not in messages[0][1].lower()
            return SimpleNamespace(content=json.dumps({'message':'Backup coverage can include every imported workload. Retention remains a decision to confirm.','proposal':{'answers':{'backup_scope':'All imported workloads'},'components':[]}}),response_metadata={})
    monkeypatch.setattr(providers,'create_chat_model',lambda *args,**kwargs:Model())
    result=conversation.design('Propose backup for all 42 imported workloads.',{'solution':solution,'revision':2,'rule_results':[]},[])
    assert solution==before
    assert result['preview_solution']['workloads']==workloads
    assert {n['id']:n['quantity'] for n in result['preview_solution']['nodes'] if n['id'].startswith('intake-')}=={f'intake-{i+1}':1 for i in range(42)}
    schema=conversation.response_schema(solution)['properties']['proposal']['properties']
    assert 'vm_count' not in {branch['properties']['key']['enum'][0] for branch in schema['facts']['items']['anyOf']}
    assert any(is_vm(sku) for sku in schema['components']['items']['properties']['sku']['enum'])
    assert not any(ident.startswith('intake-') for ident in schema['remove_components']['items'].get('enum',[]))
    for proposal in ({'facts':{'vm_count':1}}, {'remove_components':['intake-1']}):
        with pytest.raises(ValueError,match='[Ii]mported'):
            conversation.apply_proposal(solution,proposal)

    expanded=conversation.apply_proposal(solution,{'components':[{'sku':'vm-m','quantity':2,'zone':'Primary','reason':'Two additional application VMs.'},{'sku':'vm-m','software':'Kafka','quantity':1,'zone':'Primary','reason':'Additional self-hosted Kafka dependency.'}]})
    assert expanded['workloads']==workloads
    assert {n['id']:n for n in expanded['nodes'] if n['id'].startswith('intake-')}=={n['id']:n for n in solution['nodes'] if n['id'].startswith('intake-')}
    assert expanded['facts']['vm_count']==45
    added=[n for n in expanded['nodes'] if is_vm(n['sku']) and not n['id'].startswith('intake-')]
    assert sum(n['quantity'] for n in added)==3
    assert any(n.get('software')=='Kafka' for n in added)


def test_model_text_schema_matches_server_limits_and_names_oversized_fields():
    solution=solution_for('openshift_virtualization')
    root=conversation.response_schema(solution);schema=root['properties']['proposal']['properties']
    assert root['properties']['message']['maxLength']==5000
    assert all(field['maxLength']==1000 for field in schema['answers']['properties'].values())
    limit=schema['unpriced_components']['items']['properties']['reason']['maxLength']
    assert limit+len(conversation.UNPRICED_NOTE_SUFFIX)==1000
    candidate={'unpriced_components':[{'name':'Special appliance','quantity':1,'kind':'service','reason':'a'*limit}]}
    proposed=conversation.apply_proposal(solution,candidate)
    added=next(node for node in proposed['nodes'] if node['label']=='Special appliance')
    assert len(added['note'])==1000
    candidate['unpriced_components'][0]['reason']+='b'
    with pytest.raises(ValueError,match=r'proposal.unpriced_components\[0\].reason exceeds'):
        conversation.apply_proposal(solution,candidate)
    with pytest.raises(ValueError,match='proposal.answers.backup_scope exceeds 1000'):
        conversation.validate_proposal({'answers':{'backup_scope':'private-content-'*100}},solution)
    invalid=deepcopy(solution);invalid['nodes'][0]['note']='secret'*200
    with pytest.raises(ValueError,match=r'solution.nodes\[0\].note exceeds') as failure:
        conversation.apply_proposal(invalid,{'components':[]})
    assert 'secret' not in str(failure.value)
