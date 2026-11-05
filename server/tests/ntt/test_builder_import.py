from sample_estate import sample_estate as new_solution
from copy import deepcopy
from datetime import date,timedelta
import pytest
from services.ntt.builder import BASELINE,TEMPLATES,imported_rules,dependency_plan,add_template
from services.ntt.domain import price,checks,validate
from services.ntt.rules import validate_rule,evaluate
from services.ntt.rule_store import allowed


def test_import_is_complete_source_preserving_and_validated():
    rules=imported_rules()
    assert len(rules)==191 and len(TEMPLATES)==119 and len(BASELINE['sku_catalog_template'])==124 and len(BASELINE['parameters'])==66
    assert sum(r['severity']=='blocking' for r in rules)==103
    assert sum(bool(r['definition']['verify_before_production']) for r in rules)==18
    for rule,source in zip(rules,BASELINE['rules']):
        assert validate_rule(rule)==rule and rule['definition']==source
    assert all(s['unit_price'] is None for s in TEMPLATES.values())


def test_firewall_expands_exact_dependencies_once_and_keeps_prices_unknown():
    s=new_solution('Firewall','hybrid','Dedicated firewall')
    root='NTT-SEC-FW-VIRT-<vendor>-<size>'
    plan=dependency_plan(s,root)
    expected={root,'NTT-NET-INET-MBPS','NTT-NET-PIP','NTT-SEC-FW-SUB-TP','NTT-SEC-SIEM-GB','NTT-MS-SEC-FW'}
    assert {i['sku'] for i in plan['items']}>=expected
    assert not plan['open_items']
    changed=add_template(s,root)
    assert {n['template_sku'] for n in changed['nodes'] if n.get('template_sku')}>=expected
    assert len(add_template(changed,root)['nodes'])==len(changed['nodes'])
    assert price(changed)['monthly']==price(s)['monthly']
    assert sum(c['key'].startswith('custom-') for c in checks(changed))>=6
    assert len(changed['edges'])>=len(s['edges'])+5
    assert all(n['sku']=='custom' for n in changed['nodes'] if n.get('template_sku'))


def test_wildcard_choices_are_open_and_not_arbitrarily_selected():
    s=new_solution('VM','shared','')
    plan=dependency_plan(s,'NTT-VM-G4x16')
    assert any('|' in item['requirement'] for item in plan['open_items'])
    assert all(not item['sku'].startswith('NTT-LIC-') for item in plan['items'])
    s=add_template(s,'NTT-LIC-BYOL-RECORD')
    assert not any('NTT-LIC-' in item['requirement'] for item in dependency_plan(s,'NTT-VM-G4x16')['open_items'])


def test_retained_backup_formula_and_missing_owner_do_not_false_pass():
    rule=next(r for r in imported_rules() if r['id']=='BKP-004')
    s=new_solution('Backup','shared','')
    s['facts'].update(protected_tb=10,fulls_retained=2,daily_change_pct=5,incrementals_retained=7,backup_copies=2,reduction_ratio=1,repository_tb=46)
    result=evaluate(s,[rule])[0]
    assert result['calculation']['required']==47 and result['status']=='violated'
    assert result['assurance']['status']=='missing'
    rule.update(owner='Backup lead',review_due=(date.today()+timedelta(days=90)).isoformat())
    assert evaluate(s,[rule])[0]['status']=='violated'
    s['facts']['repository_tb']=47
    assert evaluate(s,[rule])[0]['status']=='satisfied'
    assert evaluate(s,[rule])[0]['gate_status']=='unknown' # Inputs still require evidence.


def test_oracle_policy_requires_named_owner_and_contract_signoff():
    rule=next(r for r in imported_rules() if r['id']=='ORA-002')
    s=new_solution('Oracle','dedicated','Oracle on OpenShift Virtualization')
    mixed=next(r for r in imported_rules() if r['id']=='ORA-001')
    assert evaluate(s,[mixed])[0]['status']=='unknown'
    assert evaluate(s,[mixed])[0]['applicability']['execution_policy'].get('adaptation')
    from services.ntt.rules import signature
    s['evidence'][rule['id']]={'status':'satisfied','note':'Reviewed contract and host scope.','rule_signature':signature(rule)}
    assert evaluate(s,[rule])[0]['status']=='unknown'
    assert allowed(rule,'architect') and not allowed(rule,'sales')
    commercial=next(r for r in imported_rules() if r['id']=='COM-006')
    assert allowed(commercial,'finance') and not allowed(commercial,'architect')
