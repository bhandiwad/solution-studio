from copy import deepcopy
from datetime import date,timedelta
import pytest

from services.ntt.rules import SEED,FACT_SCHEMA,validate_facts,validate_rule,evaluate
from services.ntt.conversation import response_schema,validate_proposal
from services.ntt.review_tasks import tasks
from sample_estate import sample_estate


def test_applicability_answers_use_the_same_typed_contract_in_chat_and_validation():
    facts={'application_inventory_complete':True,'application_engines':[],
           'compliance_frameworks':['RBI'],'internet_facing':False,'criticality_tier':'T2'}
    assert validate_facts(facts)==facts
    assert validate_proposal({'facts':facts})['facts']==facts
    variants=response_schema(sample_estate('Estate','shared',''))['properties']['proposal']['properties']['facts']['items']['anyOf']
    schema={branch['properties']['key']['enum'][0]:branch['properties']['value'] for branch in variants}
    assert schema['application_inventory_complete']['type']=='boolean'
    assert schema['compliance_frameworks']['items']['enum']==FACT_SCHEMA['compliance_frameworks']['values']
    with pytest.raises(ValueError):validate_facts({'application_inventory_complete':'yes'})
    with pytest.raises(ValueError):validate_facts({'application_engines':['invented-product']})
    with pytest.raises(ValueError):validate_facts({'compliance_frameworks':['postgresql']})


def test_finance_control_cannot_be_scoped_away_or_deferred():
    rule=deepcopy(next(r for r in SEED if r['id']=='F01'))
    for change in ({'condition':{'field':'target','op':'equals','value':'aws'}},{'gate_stage':'release'}):
        with pytest.raises(ValueError,match='cannot be narrowed or deferred'):validate_rule({**rule,**change})


def test_calculated_failure_is_visible_before_policy_maintenance_and_cannot_be_waived():
    from services.ntt.builder import imported_rules
    rule=next(r for r in imported_rules() if r['id']=='BKP-004')
    solution=sample_estate('Backup','shared','')
    solution['facts'].update(protected_tb=10,fulls_retained=2,daily_change_pct=5,incrementals_retained=7,backup_copies=2,reduction_ratio=1,repository_tb=1)
    result=evaluate(solution,[rule])
    work=tasks(solution,[],result,{},1)
    assert result[0]['status']==result[0]['gate_status']=='violated'
    assert result[0]['assurance']['status']=='missing'
    assert work[0]['target']=='architecture' and work[0]['waivable'] is False


def test_release_stage_rule_is_rechecked_at_release_and_exception_is_stable_until_inputs_change():
    solution=sample_estate('Review','shared','')
    rule=deepcopy(next(r for r in SEED if r['kind']=='evidence' and r['scope']=='all' and r['severity']=='blocking'))
    rule['gate_stage']='release'
    results=evaluate(solution,[rule],as_of=date.today())
    assert tasks(solution,[],results,{},1)==[]
    first=tasks(solution,[],results,{},1,stage='release')
    tomorrow=evaluate(solution,[rule],as_of=date.today()+timedelta(days=1))
    second=tasks(solution,[],tomorrow,{},1,stage='release')
    assert first and first[0]['fingerprint']==second[0]['fingerprint']


def test_custom_rules_cannot_advertise_inactive_execution_parameters():
    rule=deepcopy(SEED[0]);rule['id']='CMP-006';rule['execution_parameters']={'prod_host_failures_tolerated':1}
    with pytest.raises(ValueError,match='registered imported calculator'):validate_rule(rule)
