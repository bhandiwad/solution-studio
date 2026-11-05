from copy import deepcopy
import pytest
from services.ntt.domain import new_solution,validate,checks
from services.ntt.design_contract import findings,dr_requested
from services.ntt.cmdb import baseline,import_solution,delta
from services.ntt.conversation import apply_proposal
from services.ntt.topology import plan


def test_cmdb_baseline_macd_and_reserved_delta():
    s=import_solution('acme','Capacity expansion','Add four application VMs')
    frozen=deepcopy(s['baseline'])
    app=next(n for n in s['nodes'] if n['sku']=='vm-m')
    s=apply_proposal(s,{'facts':{'vm_count':16},'components':[{'sku':'vm-m','quantity':16,'zone':'Primary','reason':'12 existing plus 4 requested'}],'node_updates':[{'id':app['id'],'commitment_months':12}]})
    change=delta(s)
    assert s['baseline']==frozen
    assert len(change['changes'])==1
    assert change['changes'][0]['action']=='Change'
    assert change['changes'][0]['after']['quantity']==16
    assert change['monthly_after']-change['monthly_before']==19200
    assert baseline('northstar')['solution']['nodes'][0]['cmdb_ci']!=frozen['solution']['nodes'][0]['cmdb_ci']


def test_database_capacity_and_public_boundary_fail_closed():
    s=baseline('acme')['solution'];db=next(n for n in s['nodes'] if n['sku']=='db');wan=next(n for n in s['nodes'] if n['sku']=='internet')
    assert not findings(s)
    db['quantity']=1
    s['edges'].append({'id':'unsafe','source':wan['id'],'target':db['id'],'kind':'traffic','label':'Direct SQL'})
    keys={r['key'] for r in findings(s)}
    assert 'database-capacity-'+db['id'] in keys and 'zone-boundary-unsafe' in keys
    s['edges'][-1].pop('kind');db['security_zone']='application'
    assert any(r['key']=='zone-boundary-unsafe' for r in findings(s))
    db['database_config']['replicas']=True
    with pytest.raises(ValueError):validate(s)


def test_dr_mention_defaults_every_recoverable_service_to_pending():
    s=baseline('acme')['solution'];s['brief']='Add DR for our current estate';assert dr_requested(s)
    result=plan(s,include_recovery=False)
    assert len(result['recovery_plan'])==6
    assert all(e['decision']==('include' if next(n for n in result['nodes'] if n['id']==key)['sku'] in ('internet','firewall','lb') else 'pending') for key,e in result['recovery_plan'].items())
    assert any(r['key'].startswith('dr-scope-') for r in checks(result))


def test_model_cannot_update_unknown_components_or_invent_platform():
    s=baseline('acme')['solution']
    with pytest.raises(ValueError):apply_proposal(s,{'node_updates':[{'id':'invented','commitment_months':12}]})
    with pytest.raises(ValueError):apply_proposal(s,{'platform':'magic'})
    app=next(n for n in s['nodes'] if n['sku']=='vm-m')
    with pytest.raises(ValueError):apply_proposal(s,{'node_updates':[{'id':app['id'],'security_zone':'public_database'}]})
