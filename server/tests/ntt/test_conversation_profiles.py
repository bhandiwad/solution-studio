from copy import deepcopy
from types import SimpleNamespace
import json

import pytest
from jsonschema import Draft202012Validator

from sample_estate import sample_estate
from services.ntt import conversation as c
from services.ntt.catalog import is_vm
from services.ntt.rules import FACT_SCHEMA
from services.ntt.rule_evidence import input_hash


def estate():
    solution=sample_estate('Scoped conversation','shared','')
    first=next(node for node in solution['nodes'] if is_vm(node['sku']))
    second={**deepcopy(first),'id':'second-vm','quantity':1,'label':'Reporting service'}
    solution['nodes'].append(second)
    solution['workload_inputs']={first['id']:{'application_engine':'postgresql','db_data_gib':100,'db_iops':500},
                                 second['id']:{'application_engine':'mysql','db_data_gib':30}}
    return solution,first['id'],second['id']


def response(proposal):
    return SimpleNamespace(content=json.dumps({'message':'Review the component-specific changes.','proposal':proposal}),response_metadata={})


def variants(schema):
    return {branch['properties']['key']['enum'][0]:branch['properties']['value'] for branch in schema['items']['anyOf']}


def test_response_contract_is_bounded_and_does_not_require_all_rule_inputs():
    solution,_,_=estate()
    findings=[{'status':'unknown','missing':list(FACT_SCHEMA)}]
    schema=c.response_schema(solution,'Kafka peak ingress and retention; DB IOPS',findings)
    Draft202012Validator.check_schema(schema)
    props=schema['properties']['proposal']['properties'];fields=variants(props['facts'])
    assert props['facts']['type']=='array' and props['facts']['maxItems']==c.MAX_FACT_CHANGES
    assert len(fields)<=c.MAX_CONVERSATION_FACT_FIELDS<len(FACT_SCHEMA)
    assert {'vm_count','rpo_minutes','application_inventory_complete','application_engines','db_iops','kafka_peak_ingress_mbps'}<=fields.keys()
    assert all(value['type']!='null' and 'null' not in (value['type'] if isinstance(value['type'],list) else []) for value in fields.values())
    assert len(variants(props['workload_updates']['items']['properties']['values']))<=c.MAX_WORKLOAD_FACT_FIELDS
    assert 'facts' in schema['properties']['proposal']['required']
    # An unchanged turn emits one empty array, never hundreds of mandatory nulls.
    empty={key:None for key in props}
    empty.update(answers={key:None for key in props['answers']['properties']},facts=[],components=[],
                 node_updates=[],workload_updates=[],unpriced_components=[],remove_components=[])
    Draft202012Validator(schema).validate({'message':'No changes requested.','proposal':empty})
    assert len(json.dumps(empty))<1500


def test_sparse_typed_core_facts_normalize_to_existing_proposal_shape():
    solution,_,_=estate()
    _,proposal=c.parse_response(response({'facts':[{'key':'rpo_minutes','value':5},
                                                  {'key':'internet_facing','value':False}]}),solution)
    assert proposal['facts']=={'rpo_minutes':5,'internet_facing':False}
    assert c.parse_response(response({'facts':{'rpo_minutes':5}}),solution)[1]['facts']=={'rpo_minutes':5}
    for changes in ([{'key':'price','value':50}],[{'key':'rpo_minutes','value':'5'}],
                    [{'key':'rpo_minutes','value':None}], [{'key':'rpo_minutes','value':5},{'key':'rpo_minutes','value':6}]):
        with pytest.raises(ValueError):c.parse_response(response({'facts':changes}),solution)


def test_current_and_active_fields_are_available_without_broadcasting_entire_library():
    solution,first,_=estate()
    solution['facts']['dr_recovery_order']=['db','app']
    findings=[{'status':'unknown','missing':['workload_inputs:'+first+':db_connections','facts.sap_log_backup_minutes']}]
    fields=c.conversation_fact_fields(solution,'',findings)
    assert {'db_connections','sap_log_backup_minutes','dr_recovery_order'}<=fields.keys()
    assert 'application_engine' not in fields
    assert 'application_engine' in c.workload_fact_fields(solution,'',findings)
    assert len(fields)<96


def test_workload_changes_are_previewed_isolated_and_revision_bound():
    solution,first,second=estate();before=deepcopy(solution)
    request={'workload_updates':[{'id':first,'values':[{'key':'db_data_gib','value':200}],
                                  'remove_fields':['db_iops']}]}
    _,proposal=c.parse_response(response(request),solution)
    assert solution==before
    assert proposal['workload_updates']==[{'id':first,'values':{'db_data_gib':200},'remove_fields':['db_iops']}]
    preview=c.apply_proposal(solution,proposal)
    assert solution==before
    assert preview['workload_inputs'][first]=={'application_engine':'postgresql','db_data_gib':200}
    assert preview['workload_inputs'][second]==before['workload_inputs'][second]
    assert input_hash(preview)!=input_hash(before)
    assert preview['evidence']=={}


@pytest.mark.parametrize('values',[{'price':1},{'role':'finance'},{'approval':True},{'discount':10},
    {'vendor_approved':True},{'application_inventory_complete':True},{'db_iops':'1000'},
    {'application_engine':'invented'},{'db_data_gib':None}])
def test_profile_contract_rejects_authority_and_wrong_types_atomically(values):
    solution,first,_=estate();before=deepcopy(solution)
    with pytest.raises(ValueError):c.apply_proposal(solution,{'workload_updates':[{'id':first,'values':values}]})
    assert solution==before


def test_profile_id_and_clear_semantics_are_strict():
    solution,first,_=estate()
    for updates in ([{'id':'missing','values':{'db_iops':10}}],
                    [{'id':first,'values':{'db_iops':10},'remove_fields':['db_iops']}],
                    [{'id':first,'remove_fields':['db_iops','db_iops']}],
                    [{'id':first,'remove_fields':['approval']}],
                    [{'id':first,'values':{'db_iops':10}},{'id':first,'values':{'db_iops':20}}]):
        with pytest.raises(ValueError):c.validate_proposal({'workload_updates':updates},solution)
    with pytest.raises(ValueError):c.validate_proposal({'workload_updates':[{'id':first,'values':{'db_iops':10}}]})
    with pytest.raises(ValueError):c.validate_proposal({'remove_components':[first],
        'workload_updates':[{'id':first,'values':{'db_iops':10}}]},solution)
    no_op=c.validate_proposal({'workload_updates':[{'id':first,'values':{'db_data_gib':100},'remove_fields':['db_connections']}]},solution)
    assert 'workload_updates' not in no_op
    cleared=c.apply_proposal(solution,{'workload_updates':[{'id':first,'remove_fields':list(solution['workload_inputs'][first])}]})
    assert first not in cleared['workload_inputs']


def test_removing_component_cleans_only_its_profile():
    solution,first,second=estate()
    result=c.apply_proposal(solution,{'remove_components':[second]})
    assert second not in result['workload_inputs'] and first in result['workload_inputs']
    assert solution['workload_inputs'][second]['db_data_gib']==30


def test_generated_nodes_are_not_profile_authority_targets():
    from services.ntt import domain,dpc
    solution=dpc.activate(domain.new_solution('DPC','dedicated','2 VMs, backup, no DR'))
    ident=next(key for key,value in solution['management']['nodes'].items() if value.get('generated'))
    with pytest.raises(ValueError,match='editable component'):
        c.validate_proposal({'workload_updates':[{'id':ident,'values':{'application_engine':'oracle'}}]},solution)


def test_design_passes_bounded_context_and_preserves_propose_then_apply(monkeypatch):
    from chat.backend.agent import providers
    solution,first,second=estate();before=deepcopy(solution);seen={}
    class Model:
        async def ainvoke(self,messages):
            seen['context']=json.loads(messages[1][1])
            return response({'facts':[], 'workload_updates':[{'id':first,
                'values':[{'key':'db_iops','value':700}],'remove_fields':[]}]})
    def factory(*args,**kwargs):seen['schema']=kwargs['model_kwargs']['response_format']['json_schema']['schema'];return Model()
    monkeypatch.setattr(providers,'create_chat_model',factory)
    result=c.design('Set database IOPS to 700 for the PostgreSQL VM.',{'solution':solution,'revision':9,'rule_results':[]},[])
    assert result['solution_revision']==9 and solution==before
    assert result['proposal']['workload_updates'][0]['values']=={'db_iops':700}
    assert result['preview_solution']['workload_inputs'][first]['db_iops']==700
    assert result['preview_solution']['workload_inputs'][second]==before['workload_inputs'][second]
    assert len(seen['context']['fact_fields'])<=96 and seen['context']['proposal_contract']=='sparse-inputs-v2'


def test_sparse_arrays_preserve_input_sequence_for_ordered_facts():
    sequence=['db','cache','app']
    assert c._sparse_values([{'key':'dr_recovery_order','value':sequence}],'sizing')['dr_recovery_order']==sequence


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
