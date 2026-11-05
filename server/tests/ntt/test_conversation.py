from sample_estate import sample_estate as new_solution
import copy
import json
from types import SimpleNamespace
import pytest
from services.ntt import conversation as c
from services.ntt.domain import  checks
from services.ntt.rules import evaluate
from services.ntt.catalog import BY_ID


def proposal(solution):
    return {'answers':{'availability':'No HA required','storage':'1 TB'},'facts':{'failed_hosts':0},
            'mode':'dedicated','remove_components':[n['id'] for n in solution['nodes'] if BY_ID[n['sku']]['tenancy']=='shared'],
            'components':[{'sku':'gpu','quantity':2,'zone':'Primary','reason':'Two requested H100 GPUs'},
                          {'sku':'block','quantity':1,'zone':'Primary','reason':'Requested 1 TB storage'}]}


def response(p):
    return SimpleNamespace(content=json.dumps({'message':'Review the dedicated environment and shared component replacements. No HA requested.','proposal':p}),response_metadata={})


def test_gpu_transition_is_explicit_atomic_and_preserves_compatible_components():
    s=new_solution('GPU request','shared','');before=copy.deepcopy(s);p=proposal(s)
    changed=c.apply_proposal(s,p)
    assert s==before
    assert changed['mode']=='dedicated' and changed['facts']['failed_hosts']==0
    assert next(n['quantity'] for n in changed['nodes'] if n['sku']=='gpu')==2
    assert next(n['quantity'] for n in changed['nodes'] if n['sku']=='block')==1
    assert all({**n,'placement':'dedicated'} in changed['nodes'] for n in s['nodes'] if n['id'] not in p['remove_components'] and n['sku']!='block')
    assert all(e['source'] not in p['remove_components'] and e['target'] not in p['remove_components'] for e in changed['edges'])
    assert not any(x['key'].startswith(('tenancy-','host-resilience')) for x in checks(changed))
    assert next(x['status'] for x in evaluate(changed) if x['id']=='C05')=='not_applicable'
    with pytest.raises(ValueError):c.apply_proposal(s,{**p,'remove_components':[]})
    with pytest.raises(ValueError):c.apply_proposal(s,{**p,'remove_components':['unknown-component']})
    with pytest.raises(ValueError):c.apply_proposal(s,{**p,'mode':'shared'})


def test_no_ha_does_not_force_second_cpu_host_but_failure_requirement_does():
    s=new_solution('Compute','dedicated','')
    for n in s['nodes']:
        if n['sku'] in ('host','host-xl'):n['quantity']=1
    s['facts']['failed_hosts']=0
    assert not any(x['key']=='host-resilience' for x in checks(s))
    s['facts']['failed_hosts']=1
    assert any(x['key']=='host-resilience' for x in checks(s))


def test_response_normalizes_nullable_fields_but_rejects_unknown_authority():
    s=new_solution('GPU request','shared','');p=proposal(s)
    p['answers']['licenses']=None;p['facts']['rto_minutes']=None
    _,parsed=c.parse_response(response(p),s)
    assert 'licenses' not in parsed['answers'] and 'rto_minutes' not in parsed['facts']
    p['facts']['approve_finance']=None
    with pytest.raises(ValueError):c.parse_response(response(p),s)
    bad=response(proposal(s));bad.response_metadata={'finish_reason':'length'}
    with pytest.raises(ValueError):c.parse_response(bad,s)


def test_design_retries_invalid_proposal_once_and_uses_exact_query(monkeypatch):
    from chat.backend.agent import providers
    s=new_solution('GPU request','shared','');calls=[];settings={}
    class Model:
        async def ainvoke(self,messages):
            calls.append(copy.deepcopy(messages))
            return SimpleNamespace(content='invalid',response_metadata={}) if len(calls)==1 else response(proposal(s))
    def factory(*args,**kwargs):settings.update(kwargs);return Model()
    monkeypatch.setattr(providers,'create_chat_model',factory)
    query='Need some 2 H100 GPUs, 1TB storage, no HA'
    result=c.design(query,{'solution':s,'revision':7,'rule_results':evaluate(s)},[])
    assert result['solution_revision']==7 and result['query']==query
    assert result['proposal']['mode']=='dedicated' and len(calls)==2
    assert settings['max_retries']==0 and settings['request_timeout']==c.MODEL_TIMEOUT_SECONDS
    assert settings['model_kwargs']['response_format']['json_schema']['strict']
    assert settings['max_tokens']==6000
    assert json.loads(calls[0][1][1])['customer_message']==query


def test_provider_timeout_is_distinct_and_does_not_expose_exception(monkeypatch,caplog):
    from chat.backend.agent import providers
    class Model:
        async def ainvoke(self,messages):raise TimeoutError('secret-token-do-not-log')
    monkeypatch.setattr(providers,'create_chat_model',lambda *a,**kw:Model())
    s=new_solution('GPU request','shared','')
    with pytest.raises(Exception,match='took too long') as err:c.design('GPU',{'solution':s,'revision':1,'rule_results':[]},[])
    assert 'secret-token' not in str(err.value)+caplog.text


def test_explicit_service_removal_updates_bom_and_connections():
    s=new_solution('GPU request','shared','');dr=next(n for n in s['nodes'] if n['sku']=='dr')
    changed=c.apply_proposal(s,{'remove_components':[dr['id']]})
    assert not any(n['sku']=='dr' for n in changed['nodes'])
    assert any(n['sku']=='backup' for n in changed['nodes'])
    assert not any(e['source']==dr['id'] or e['target']==dr['id'] for e in changed['edges'])
    assert s['mode']==changed['mode']


@pytest.mark.parametrize('platform',['openshift_virtualization'])
def test_macd_capacity_change_preserves_estate_and_exposes_exact_delta(platform):
    from services.ntt.cmdb import import_solution, delta
    from services.ntt.domain import price
    s=import_solution('acme','Capacity expansion','Retain the current platform.')
    s['platform']=platform
    before=copy.deepcopy(s)
    changed=c.apply_proposal(s,{'facts':{'vm_count':16,'block_tb':8,'protected_tb':8},'components':[
        {'sku':sku,'quantity':quantity,'zone':'Primary','reason':'Requested target total'}
        for sku,quantity in [('vm-m',16),('block',8),('backup',8)]]})
    assert s==before and changed['baseline']==before['baseline']
    assert changed['platform']==platform
    assert {n['id'] for n in changed['nodes']}=={n['id'] for n in before['nodes']}
    assert [(n['id'],n['cmdb_ci']) for n in changed['nodes']]==[(n['id'],n['cmdb_ci']) for n in before['nodes']]
    assert not any(n['sku'] in ('managed','managed-24') for n in changed['nodes'])
    assert next(n for n in changed['nodes'] if n['sku']=='db')==next(n for n in before['nodes'] if n['sku']=='db')
    assert price(changed)['monthly']-price(before)['monthly']==60000
    assert {x['after']['sku'] for x in delta(changed)['changes']}=={'vm-m','block','backup'}


def test_macd_response_schema_cannot_retain_vmware_as_a_target():
    from services.ntt.cmdb import import_solution
    s=import_solution('acme','Capacity expansion','Retain platform.')
    schema=c.response_schema(s)['properties']['proposal']['properties']
    assert 'vmware' not in schema['platform']['enum']
    update=schema['node_updates']['items']
    assert all('vmware' not in branch['properties']['platform']['enum'] for branch in update.get('anyOf',[update]))
    assert all('mixed' not in branch['properties']['platform']['enum'] for branch in update.get('anyOf',[update]))
    s.pop('baseline')
    assert 'vmware' not in c.response_schema(s)['properties']['proposal']['properties']['platform']['enum']


def test_macd_vmware_source_is_not_a_supported_runtime_target():
    from services.ntt.cmdb import import_solution
    s=import_solution('acme','Capacity expansion','Choose a supported target.')
    s['platform']='vmware'
    before=copy.deepcopy(s)
    with pytest.raises(ValueError,match='platform'):
        c.apply_proposal(s,{'facts':{'vm_count':16}})
    assert s==before


def test_generation_deadline_cancels_provider_and_preserves_design(monkeypatch):
    import asyncio
    from chat.backend.agent import providers
    cancelled=[]
    class Model:
        async def ainvoke(self,messages):
            try:await asyncio.sleep(1)
            finally:cancelled.append(True)
    monkeypatch.setattr(providers,'create_chat_model',lambda *a,**kw:Model())
    monkeypatch.setattr(c,'MODEL_TIMEOUT_SECONDS',0.01)
    solution=new_solution('Deadline','shared','');before=copy.deepcopy(solution)
    with pytest.raises(Exception,match='took too long'):
        c.design('Add backup',{'solution':solution,'revision':1,'rule_results':[]},[])
    assert cancelled==[True] and solution==before


def test_chat_context_keeps_workloads_and_unknowns_without_render_audit_duplication():
    s=new_solution('Context','shared','Keep this full brief')
    s['workloads']=[{'id':f'vm-{i}','name':f'vm-{i}','vcpu':4,'ram_gib':16,'disk_gib':100,'guest_os':'RHEL 9','networks':[{'vlan':110}]} for i in range(150)]
    s['workload_inputs']={'vm-1':{'db_data_gib':100}}
    s['evidence']={'unverified':'Never treat as approval'}
    s['management']={'profile':'ntt_dpc','nodes':{'x':{'role':'dns','generated':True,'origin':{'large_audit':'x'*10000}}},'placement':{'derived':'x'*10000}}
    s['migration']={'assessment':{'large':'x'*10000},'source_estate':{'workloads':s['workloads']},'settings':{'target':'ntt_dpc'}}
    s['assumptions']=[{'field':'rpo_minutes','value':1440,'status':'assumed','text':'Planning default','source':'rule'}]
    before=copy.deepcopy(s);context=c.design_context(s,'Review backup')
    assert s==before
    assert context['workloads']==s['workloads'] and context['workload_inputs']==s['workload_inputs']
    assert context['facts']==s['facts'] and context['brief']==s['brief']
    assert context['assumptions'][0]['status']=='assumed'
    assert context['management']['nodes']['x']=={'role':'dns','generated':True}
    assert not {'edges','evidence'}&context.keys()
    assert len(json.dumps(context))<len(json.dumps(s))/2
    del s['workloads']
    assert c.design_context(s,'Assess imported estate')['migration']['source_estate']==s['migration']['source_estate']


def test_total_deadline_bounds_validation_repair(monkeypatch):
    import asyncio
    from chat.backend.agent import providers
    calls=[];cancelled=[]
    class Model:
        async def ainvoke(self,messages):
            calls.append(True)
            if len(calls)==1:return SimpleNamespace(content='invalid',response_metadata={})
            try:await asyncio.sleep(1)
            finally:cancelled.append(True)
    monkeypatch.setattr(providers,'create_chat_model',lambda *a,**kw:Model())
    monkeypatch.setattr(c,'DESIGN_TIMEOUT_SECONDS',0.05)
    solution=new_solution('Deadline repair','shared','')
    with pytest.raises(Exception,match='took too long'):
        c.design('Add backup',{'solution':solution,'revision':1,'rule_results':[]},[])
    assert len(calls)==2 and cancelled==[True]


@pytest.fixture(autouse=True)
def isolated_ai_transport(monkeypatch):
    """Unit-test the design contract; the real harness is covered by context acceptance."""
    from services.ntt import ai
    from chat.backend.agent import providers
    async def complete(purpose,messages,**options):
        model=providers.create_chat_model('fixture',provider_mode='openrouter',temperature=0.2,max_tokens=options['max_tokens'],request_timeout=options['timeout'],max_retries=0,
            model_kwargs={'response_format':{'type':'json_schema','json_schema':{'name':'ntt_design_proposal','strict':True,'schema':options['schema']}}})
        return await model.ainvoke(messages)
    monkeypatch.setattr(ai,'complete',complete)
