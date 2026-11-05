from copy import deepcopy
from services.ntt.review_tasks import tasks, packet, design_hash, owner


def finding(kind='evidence', category='licensing'):
    return dict(id='TEST', kind=kind, category=category, scope='', status='unknown', severity='blocking', name='Confirm terms', finding='Contract evidence missing', question='Provide contract', missing=[])


def test_review_ownership_and_independent_decisions():
    rules=[finding(), finding('discount','commercial')]
    assert owner(rules[0])=='product'
    assert owner(rules[1])=='finance'
    p=packet({},[],rules,{'architect':{'status':'pending'}},1,'architect')
    assert p['can_approve'] and not p['my_items']
    assert not packet({},[],rules,{'product':{'status':'pending'}},1,'product')['can_approve']


def test_exceptions_bound_to_design_policy_and_exact_finding():
    solution={'nodes':[], 'discount':0, 'evidence':{}}
    rules=[finding()]
    item=tasks(solution,[],rules,{},3)[0]
    approvals={'business_head':dict(status='approved',design_hash=design_hash(solution),rule_version=3,items=[item],note='Owner to confirm before activation')}
    assert tasks(solution,[],rules,approvals,3)[0]['status']=='accepted_exception'
    assert rules[0]['status']=='unknown'
    assert tasks({**solution,'discount':5},[],rules,approvals,3)[0]['status']=='open'
    assert tasks(solution,[],rules,approvals,4)[0]['status']=='open'
    changed=deepcopy(rules);changed[0]['finding']='Different missing evidence'
    assert tasks(solution,[],changed,approvals,3)[0]['status']=='open'


def test_pricing_calculations_and_structural_errors_cannot_be_waived():
    for kind in ('priced','backup_capacity','restore','replication','units'):
        assert not tasks({},[],[finding(kind)],{},0)[0]['waivable']
    checks=[{'key':'custom-fw','level':'blocking','message':'Price missing'}]
    assert not tasks({},checks,[],{},0)[0]['waivable']
