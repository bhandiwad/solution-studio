from sample_estate import sample_estate as new_solution
from copy import deepcopy
from decimal import Decimal, ROUND_HALF_UP
import pytest
from services.ntt.domain import  validate, price, checks, mermaid
from services.ntt.catalog import BY_ID


def test_reserved_rates_stack_discount_and_keep_floor_checks():
    s=new_solution('Reserved','shared','')
    vm=next(n for n in s['nodes'] if n['sku']=='vm-m')
    vm['commitment_months']=36
    s['discount']=20
    s=validate(s)
    line=next(l for l in price(s)['lines'] if l['node']==vm['id'])
    expected=float((Decimal(str(BY_ID['vm-m']['reservation_rates']['36']))*Decimal('.8')).quantize(Decimal('.01'),rounding=ROUND_HALF_UP))
    assert line['unit_price']==expected
    assert line['total']==expected*vm['quantity']
    assert line['below_floor']==(expected<BY_ID['vm-m']['floor'])


def test_commitment_eligibility_and_term_are_enforced():
    s=new_solution('Reserved','shared','')
    for sku,term,commitment in [('block',36,12),('vm-m',12,36),('vm-m',36,24),('vm-m',36,True)]:
        candidate=deepcopy(s)
        candidate['term']=term
        next(n for n in candidate['nodes'] if n['sku']==sku)['commitment_months']=commitment
        with pytest.raises(ValueError):validate(candidate)


def test_dr_location_is_saved_and_exported():
    s=new_solution('Recovery','shared','')
    assert any(c['key']=='dr-location' for c in checks(s))
    s['recovery_region']='Bengaluru'
    s=validate(s)
    assert not any(c['key']=='dr-location' for c in checks(s))
    assert 'Recovery · Bengaluru' in mermaid(s)
    assert any(c['key']=='dr-compute' for c in checks(s))
