from copy import deepcopy
from datetime import date
import pytest
from services.ntt import catalog, domain, dpc, release, rule_drafts, rule_impact, commercial_catalog, connector_records, production
from services.ntt.builder import imported_rules
from test_rule_drafts import custom, draft


def test_unrelated_policy_publication_preserves_binding_but_changed_applicable_policy_does_not():
    solution=domain.new_solution('VMs','shared','10 VMs, backup, no DR')
    oracle=deepcopy(next(r for r in imported_rules() if r['id']=='ORA-001'))
    a={'version':1,'rules':[oracle]};binding=release.approval_binding(solution,a)
    other=deepcopy(oracle);other['name']+=' revised'
    b={'version':2,'rules':[other]}
    assert rule_impact.affected(solution,a['rules'],b['rules'])==[]
    assert release.binding_matches(solution,b,binding)
    relevant=custom()
    c={'version':3,'rules':[other,relevant]}
    assert not release.binding_matches(solution,c,binding)
    changed=deepcopy(solution);changed['nodes'][0]['quantity']+=1
    assert not release.binding_matches(changed,a,binding)


def test_legacy_release_needs_original_policy_to_prove_equivalence():
    s=domain.new_solution('VMs','shared','10 VMs, no DR');book={'version':1,'rules':[]}
    legacy={**release.approval_binding(s,book),'rulebook_hash':release.signature([])}
    legacy.pop('binding_version')
    current={'version':2,'rules':[]}
    assert not release.binding_matches(s,current,legacy)
    assert release.binding_matches(s,current,legacy,book)
    assert not release.binding_matches(s,current,{**legacy,'pricebook_hash':'tampered'},book)


def test_contract_matches_payable_monthly_schedule():
    s=dpc.activate(domain.new_solution('DPC','dedicated','10 VMs, backup, no DR'))
    p=domain.price(s)
    from decimal import Decimal
    assert Decimal(str(p['contract'])) == Decimal(str(p['monthly']))*s['term']+Decimal(str(p['setup']))
    assert p['rounding_policy']=='monthly_line_half_up_contract_from_schedule_v1'


def test_production_rate_evidence_is_not_numeric_completeness(monkeypatch):
    s=dpc.activate(domain.new_solution('DPC','dedicated','10 VMs, no DR'))
    assert production.commercial_findings(s,domain.price(s))
    for value in (True,float('nan'),float('inf'),-1):
        assert not catalog.is_priced({'price':value,'floor':1})
    monkeypatch.setenv('NTT_OPERATING_MODE','unexpected')
    with pytest.raises(ValueError):production.enabled()


def approved_rate():
    item=catalog.DPC_BY_ID['dpc-ove']
    return {'base_pricebook':dpc.PRICEBOOK,'version':'approved-1','currency':'USD',
            'approval':{'actor':'finance-owner','reference':'contract-123','valid_from':'2026-01-01','valid_until':'2027-01-01'},
            'rates':[{'id':item['id'],'sku':item['sku'],'unit':item['unit'],'basis':'annual','price':2500,'floor':2400,'cost':2000}]}


def test_approved_rate_retains_unit_currency_and_provenance():
    book=approved_rate();items=commercial_catalog.validate(book,catalog.DPC_BY_ID)
    assert items['dpc-ove']['annual_price']==2500 and items['dpc-ove']['price_status']=='approved'
    assert catalog.DPC_BY_ID['dpc-ove']['price_status']=='estimated'
    for field,value in [('unit','per thread'),('sku','another-sku'),('floor',2600),('price',True)]:
        altered=deepcopy(book);altered['rates'][0][field]=value
        with pytest.raises(ValueError):commercial_catalog.validate(altered,catalog.DPC_BY_ID)
    book['currency']='EUR'
    with pytest.raises(ValueError):commercial_catalog.validate(book,catalog.DPC_BY_ID)


def test_rule_trials_assert_expected_outcomes_and_require_production_coverage(monkeypatch):
    cases=[{'kind':'fixture',**f} for f in rule_drafts.fixtures()]
    d=draft(custom());book={'version':0,'rules':[]}
    bad=rule_drafts.trial(book,d,cases,{'fixture:shared':'satisfied'})
    assert not bad['publishable'] and not bad['assertions'][0]['passed']
    monkeypatch.setenv('NTT_OPERATING_MODE','production')
    assert not rule_drafts.trial(book,d,cases)['publishable']
    cases[0]['solution']['facts']['vm_count']=20
    expected={f"fixture:{c['id']}":'violated' for c in cases}
    expected['fixture:shared']='satisfied'
    result=rule_drafts.trial(book,d,cases,expected)
    assert result['publishable'] and result['assertion_coverage']


def test_connector_preview_checks_business_schema_and_never_claims_import():
    result=connector_records.preview('servicenow',{'result':[{'sys_id':'ci-1','name':'App','ram':'8192','cpu_count':'4'}]})
    assert result['records'][0]['memory_mb']=={'value':'8192','unit':'MB'}
    assert not result['imported']
    with pytest.raises(ValueError):connector_records.preview('servicenow',{'result':[{'name':'missing identity'}]})
    with pytest.raises(ValueError):connector_records.preview('salesforce',{'records':[{'Id':'1','Name':'A'},{'Id':'1','Name':'B'}]})
    assert connector_records.preview('salesforce',{'records':[],'done':False})['partial_page']
    with pytest.raises(ValueError):connector_records.preview('salesforce',[])
    with pytest.raises(ValueError):connector_records.preview('salesforce',{'records':[{'Id':'1','Name':'A','attributes':['invalid']}]})


def test_customer_catalog_does_not_expose_approved_costs(monkeypatch):
    from services.ntt import commercial_catalog
    items=commercial_catalog.validate(approved_rate(),catalog.DPC_BY_ID)
    monkeypatch.setattr(catalog,'items_for',lambda *args:items)
    rows=catalog.catalog(False,dpc.PRICEBOOK)
    assert all(not {'cost_price','approved_cost','cost_status','cost_currency','floor','annual_floor','commercial_approval'} & row.keys() for row in rows)


def test_production_release_rejects_planning_prices_and_accepts_current_approved_rates(monkeypatch):
    from test_release_integrations import approved
    from services.platform import workspaces as w
    deal,book=approved(monkeypatch)
    monkeypatch.setenv('NTT_OPERATING_MODE','production')
    with pytest.raises(w.Conflict,match='approved rates'):
        release.prepare(deal,book)
    item={'price':500,'floor':400,'price_status':'approved','commercial_approval':{'actor':'finance-owner','reference':'approved-offer','valid_from':'2026-01-01','valid_until':'2035-01-01'}}
    monkeypatch.setattr(catalog,'items_for',lambda _: {'vm-m':item})
    for review in deal['approvals'].values():review.update(release.approval_binding(deal['solution'],book))
    assert release.prepare(deal,book)['operating_mode']=='production'
    item['commercial_approval']['valid_until']='2020-01-01'
    with pytest.raises(w.Conflict,match='approved rates'):
        release.prepare(deal,book)


def test_production_identity_rejects_role_impersonation_and_password_only_session(monkeypatch):
    from flask import Flask
    from services.platform import workspaces as w
    monkeypatch.setenv('NTT_OPERATING_MODE','production')
    with pytest.raises(w.Forbidden,match='individual'):
        production.assert_identity('demo-admin')
    production.assert_identity('architect')  # Background membership is checked by the caller's transaction.
    with Flask(__name__).test_request_context():
        with pytest.raises(w.Forbidden,match='enterprise'):
            production.assert_identity('sales')


def test_retirement_can_assert_absence_in_multiple_production_scenarios(monkeypatch):
    monkeypatch.setenv('NTT_OPERATING_MODE','production')
    rule=custom()
    d={**draft(rule),'operation':'retire','reason':'Replaced by reviewed capacity policy.'}
    cases=[{'kind':'fixture',**f} for f in rule_drafts.fixtures()]
    expected={'fixture:'+c['id']:'not_applicable' for c in cases}
    assert rule_drafts.trial({'version':1,'rules':[rule]},d,cases,expected)['publishable']


def test_commercial_estimates_warn_in_planning_and_block_production(monkeypatch):
    from services.ntt.validation import report
    s=dpc.activate(domain.new_solution('DPC','dedicated','10 VMs, no DR'))
    p=domain.price(s);book={'version':0,'rules':[]}
    planning=report(s,book,[],[],p)
    assert planning['findings'] and planning['counts']['blocking']==0
    assert all(f['stage']=='production_release' for f in planning['findings'])
    monkeypatch.setenv('NTT_OPERATING_MODE','production')
    strict=report(s,book,[],[],p)
    assert strict['counts']['blocking']>0 and not strict['checks_complete']


def test_approved_catalog_validation_is_cached_until_file_changes(tmp_path,monkeypatch):
    from services.ntt import catalog,commercial_catalog
    path=tmp_path/'rates.json';path.write_text('{}')
    monkeypatch.setenv('NTT_APPROVED_PRICEBOOK_FILE',str(path))
    seen=[]
    monkeypatch.setattr(commercial_catalog,'validate',lambda payload,base:seen.append(payload) or base)
    commercial_catalog._validated.cache_clear()
    assert commercial_catalog.apply(catalog.DPC_BY_ID) is catalog.DPC_BY_ID
    assert commercial_catalog.apply(catalog.DPC_BY_ID) is catalog.DPC_BY_ID
    assert seen==[{}]
    path.write_text('{"version":"next"}')
    commercial_catalog.apply(catalog.DPC_BY_ID)
    assert seen==[{}, {'version':'next'}]
    commercial_catalog._validated.cache_clear()


def test_readiness_rejects_expired_and_future_commercial_configuration():
    from services.ntt.readiness import current_approved_rates
    items=commercial_catalog.validate(approved_rate(),catalog.DPC_BY_ID)
    assert current_approved_rates(items,date(2026,12,9))
    assert not current_approved_rates(items,date(2025,12,9))
    assert not current_approved_rates(items,date(2027,12,9))
    assert not current_approved_rates(catalog.DPC_BY_ID,date(2026,12,9))
