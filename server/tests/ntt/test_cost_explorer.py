from copy import deepcopy
from decimal import Decimal

import pytest

from services.ntt import cost_explorer, domain
from test_migration_economics import assess, baseline


def candidate():
    return assess()[0]


def test_comparable_costs_cancel_except_platform_and_preserve_design():
    design=candidate(); before=deepcopy(design)
    result=cost_explorer.calculate(design)
    assert result['quote_ready'] is False and result['status']=='planning_estimate'
    for source in (r for r in result['lines'] if r['side']=='source'):
        target=next(r for r in result['lines'] if r['side']=='target' and r['category']==source['category'])
        assert source['annual']==target['annual']
    assert result['summary']['savings_total']=='72721.20'
    assert result['summary']['target_one_time']=='7800.00'
    assert design==before


def test_custom_monthly_costs_and_migration_change_only_scenario():
    design=candidate(); price=domain.price(design)
    base=cost_explorer.calculate(design)
    edited=cost_explorer.calculate(design,{'additional':[{'id':'egress','label':'Egress','side':'target','cadence':'monthly','quantity':'2','unit_cost':'100'}],'migration_one_time':'1000'})
    assert Decimal(base['summary']['savings_total'])-Decimal(edited['summary']['savings_total'])==Decimal(8200)
    assert edited['additional'][0]['annual']=='2400.00'
    assert edited['summary']['target_one_time']=='8800.00'
    assert domain.price(design)==price


def test_zero_override_and_one_time_source_are_not_dropped():
    design=candidate(); base=cost_explorer.calculate(design)
    edited=cost_explorer.calculate(design,{'overrides':{'source':{'storage':'0'}},'additional':[{'id':'refresh','label':'Refresh cost','side':'source','cadence':'one_time','quantity':'1','unit_cost':'100'}]})
    row=next(r for r in base['lines'] if r['side']=='source' and r['category']=='storage')
    assert Decimal(base['summary']['savings_total'])-Decimal(edited['summary']['savings_total'])==Decimal(row['annual'])*3-100


def test_escalation_projects_costs_in_server_and_retains_negative_results():
    result=cost_explorer.calculate(candidate(),{'years':5,'target_escalation':30})
    rows=result['yearly']
    assert len(rows)==5
    assert result['summary']['savings_total']==rows[-1]['savings_cumulative']
    assert Decimal(result['summary']['savings_total'])<0
    assert Decimal(rows[1]['target_annual'])==Decimal(rows[0]['target_annual'])*Decimal('1.30')


def test_missing_core_evidence_does_not_become_savings_through_overrides():
    design=assess(baseline(inconsistent=True))[0]
    result=cost_explorer.calculate(design,{'overrides':{'target':{'hardware':0}}})
    assert result['status']=='incomplete'
    assert result['summary']['savings_total'] is None


def test_platform_line_uses_reporting_currency():
    design=assess(reporting_currency='INR')[0]
    result=cost_explorer.calculate(design)
    assert result['currency']=='INR'
    assert result['platform_licensing']['target_annual']=='3729600.00'


@pytest.mark.parametrize('inputs',[
    [],{'name':''},{'years':0},{'target_escalation':31},{'source_escalation':-1},
    {'overrides':{'target':{'storage':-1}}},{'overrides':{'target':{'roles':10}}},
    {'additional':[{'id':'x','label':'x','side':'target','cadence':'monthly','quantity':True,'unit_cost':1}]},
    {'pricebook':'forged'}, {'source_product':'legacy_perpetual'},
])
def test_invalid_or_non_financial_inputs_are_rejected(inputs):
    with pytest.raises(ValueError):cost_explorer.calculate(candidate(),inputs)
