from sample_estate import sample_estate as new_solution
from copy import deepcopy
import pytest
from services.ntt.domain import validate,checks,price
from services.ntt.conversation import apply_proposal,validate_proposal


def test_manual_workloads_remain_distinct_from_existing_compute_and_each_other():
    s=new_solution('Catalog gaps','hybrid','Platform modernization')
    s['answers']['catalog_requests']='MySQL, MongoDB and Kafka managed services'
    original=deepcopy(next(n for n in s['nodes'] if n['sku']=='vm-m'))
    proposal={'components':[{'sku':'vm-m','quantity':2,'zone':'Primary','placement':'shared','reason':'Customer-confirmed planning size','software':name} for name in ('MySQL','Kafka')]}
    result=apply_proposal(s,proposal)
    assert next(n for n in result['nodes'] if n['id']==original['id'])==original
    assert {n['software'] for n in result['nodes'] if n.get('software')}=={'MySQL','Kafka'}
    assert result['answers']['catalog_requests']==s['answers']['catalog_requests']
    assert any(c['key']=='catalog-requests' and c['level']=='blocking' for c in checks(result))
    assert len([c for c in checks(result) if c['key'].startswith('manual-')])==2
    assert price(result)['monthly']>price(s)['monthly']
    reapplied=apply_proposal(result,proposal)
    assert len(reapplied['nodes'])==len(result['nodes'])


@pytest.mark.parametrize('software,sku',[('HSM','vm-m'),('Redis','db'),('Kafka','host')])
def test_unsupported_manual_replacements_are_rejected(software,sku):
    with pytest.raises(ValueError):validate_proposal({'components':[{'software':software,'sku':sku,'quantity':1,'zone':'Primary','reason':'Needs review'}]})
    s=new_solution('Invalid','hybrid','')
    s['nodes'][0].update(software=software,sku=sku)
    with pytest.raises(ValueError):validate(s)


def test_normal_components_accept_null_software_from_strict_schema():
    p=validate_proposal({'components':[{'software':None,'sku':'vm-m','quantity':1,'zone':'Primary','reason':'Explicit sizing','placement':None}]})
    assert 'software' not in p['components'][0]
