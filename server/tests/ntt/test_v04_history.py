"""Historical opportunities stay inspectable without executing retired targets."""
import pytest
from sample_estate import sample_estate
from services.ntt import service, rules
from services.ntt.design import compile_solution
from services.ntt.domain import validate
from services.ntt.cmdb import import_solution
from services.ntt.catalog import PRICEBOOK


def test_retired_target_can_be_read_but_not_validated_or_quoted():
    solution=sample_estate('Historical estate','shared','Existing applications',0)
    solution['platform']='vmware'
    result=service.public({'id':'history','customer_id':'acme','solution':solution,'revision':1,'status':'draft','approvals':{}},'sales',{'version':1,'rules':rules.SEED})
    assert result['validation']['status']=='blocked'
    assert not result['review_plan']['proposal']['components']
    with pytest.raises(ValueError):validate(solution)


def test_cmdb_baseline_is_preserved_when_target_gets_current_catalog():
    before=import_solution('acme','Capacity change','Add four VMs')
    after=compile_solution(before)
    assert after['baseline']==before['baseline']
    assert after['pricebook']==PRICEBOOK
    assert after['management']['version']==4
