from sample_estate import sample_estate as new_solution
import copy
import pytest
from services.ntt.domain import  validate, price, checks, mermaid

def test_quantities_terms_and_one_time_charges():
    s=new_solution('Test','shared','',5)
    s['nodes']=[dict(s['nodes'][0],sku='vm-m',quantity=3),dict(s['nodes'][1],sku='migration',quantity=1)]
    p=price(s)
    assert p['monthly']==22800 and p['setup']==71250
    assert p['contract']==22800*36+71250

def test_floor_and_discount_authority():
    s=new_solution('Test','shared','',11)
    assert price(s)['finance_required']
    s['discount']=50
    assert any(x['below_floor'] for x in price(s)['lines'])

@pytest.mark.parametrize('quantity',[0,-1,1.5,True,10001])
def test_invalid_quantities(quantity):
    s=new_solution('Test','shared','');s['nodes'][0]['quantity']=quantity
    with pytest.raises(ValueError):validate(s)

def test_invalid_graph_and_nonfinite_price():
    s=new_solution('Test','shared','');s['edges'][0]['target']='missing'
    with pytest.raises(ValueError):validate(s)
    s=new_solution('Test','shared','');s['discount']=float('nan')
    with pytest.raises(ValueError):validate(s)

def test_non_catalog_remains_unpriced_and_blocked():
    s=new_solution('Test','shared','');s['nodes'][0]['sku']='custom'
    assert len(price(s)['lines'])==len(s['nodes'])-1
    assert any(c['key'].startswith('custom-') and c['level']=='blocking' for c in checks(s))

def test_dr_requires_recovery_compute_and_tenancy():
    s=new_solution('Test','shared','')
    assert any(c['key']=='dr-compute' for c in checks(s))
    s['nodes'][0]['sku']='host'
    assert any(c['key'].startswith('tenancy-') for c in checks(s))

def test_mermaid_has_stable_safe_ids_and_all_connections():
    s=new_solution('Test','shared','');s['nodes'][0]['label']='hello "<script>"'
    text=mermaid(s)
    assert '<script>' not in text and '&quot;' in text
    assert text.count(' -->')==len(s['edges'])
