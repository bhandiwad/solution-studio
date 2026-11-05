from sample_estate import sample_estate as new_solution
import copy
import pytest
from services.ntt.domain import price
from services.ntt.rules import evaluate,SEED,validate_rule,validate_facts,signature
from services.ntt.conversation import validate_proposal,apply_proposal

def outcome(s,id):return next(r for r in evaluate(s) if r['id']==id)

def test_all_source_rules_imported_and_unknown_is_not_pass():
    assert len(SEED)==45
    assert len({r['id'] for r in SEED})==45
    for r in SEED:validate_rule(r)
    s=new_solution('ERP','shared','')
    assert outcome(s,'N04')['status']=='unknown'
    assert outcome(s,'C07')['status']=='not_applicable'
    s['answers']['workload']='ERP';assert outcome(s,'B01')['status']=='satisfied'

def test_replication_uses_busy_window_and_fraction_not_daily_average():
    s=new_solution('ERP','shared','');s['facts']={'replication_gb':90,'replication_seconds':900,'link_fraction':0.8,'link_gbps':0.5}
    r=outcome(s,'N04');assert r['status']=='violated' and r['calculation']['required']==1
    s['facts']['link_gbps']=1
    assert outcome(s,'N04')['status']=='satisfied' and outcome(s,'N04')['gate_status']=='unknown'
    s['evidence']={'N04':{'status':'satisfied','note':'Reviewed measured payload and bandwidth allocation source','rule_signature':signature(next(r for r in SEED if r['id']=='N04'))}}
    assert outcome(s,'N04')['status']=='satisfied' and outcome(s,'N04')['gate_status']=='unknown'
    from datetime import date,timedelta
    from services.ntt.rule_evidence import binding
    s['evidence']['N04'].update(actor='reviewer',role='delivery',valid_until=(date.today()+timedelta(days=30)).isoformat(),binding=binding(next(r for r in SEED if r['id']=='N04'),s))
    assert outcome(s,'N04')['gate_status']=='satisfied'
    s['facts']['link_fraction']=0;assert outcome(s,'N04')['status']=='violated'

def test_backup_and_restore_are_independent_checks():
    s=new_solution('ERP','shared','');s['facts']={'protected_tb':2,'daily_change_tb':0.1,'retention_days':30,'backup_copies':2,'reduction_ratio':1,'repository_tb':10,'restore_gb':2000,'restore_mbps':100,'rto_minutes':120,'restart_minutes':15}
    assert outcome(s,'P04')['calculation']['required']==9.8
    assert outcome(s,'P04')['status']=='satisfied' and outcome(s,'P04')['gate_status']=='unknown'
    assert outcome(s,'P07')['status']=='violated'
    s['facts']['reduction_ratio']=2;assert outcome(s,'P04')['status']=='unknown'

def test_host_failure_reserve_without_memory_overcommit():
    s=new_solution('AI','dedicated','');s['facts']={'required_vcpu':60,'required_ram_gb':300,'failed_hosts':1,'cpu_ratio':2,'overhead_fraction':0.1}
    assert outcome(s,'C05')['status']=='violated'
    s['facts']['required_vcpu']=50;s['facts']['required_ram_gb']=200
    assert outcome(s,'C05')['status']=='satisfied' and outcome(s,'C05')['gate_status']=='unknown'

def test_managed_scope_coverage_and_bundled_database_not_double_counted():
    s=new_solution('ERP','shared','');s['facts']={'management_model':'managed','management_tier':'24x7'}
    assert outcome(s,'M01')['status']=='violated'
    p={'components':[{'sku':'managed-24','zone':'Primary','quantity':2,'reason':'Operate the two application VMs'}]}
    updated=apply_proposal(s,p)
    assert outcome(updated,'M01')['status']=='satisfied'
    assert len(apply_proposal(updated,p)['nodes'])==len(updated['nodes'])

def test_proposals_and_custom_rules_cannot_execute_code_or_set_authority():
    with pytest.raises(ValueError):validate_proposal({'approvals':{'finance':True}})
    with pytest.raises(ValueError):validate_proposal({'components':[{'sku':'imaginary','quantity':1,'zone':'Primary','reason':'test'}]})
    with pytest.raises(ValueError):validate_facts({'link_gbps':float('nan')})
    r=copy.deepcopy(SEED[0]);r['kind']='python';r['field']='__import__'
    with pytest.raises(ValueError):validate_rule(r)
    r=copy.deepcopy(next(r for r in SEED if r['id']=='F01'));r['enabled']=False
    with pytest.raises(ValueError):validate_rule(r)

def test_pricebooks_preserve_old_prices_and_new_services_are_explicit():
    s=new_solution('ERP','shared','');s['discount']=0
    assert next(x for x in price(s)['lines'] if x['sku']=='NTT-VM-M')['unit_price']==8000
    s['pricebook']='INR-2026-10-01'
    assert next(x for x in price(s)['lines'] if x['sku']=='NTT-VM-M')['unit_price']==10000
