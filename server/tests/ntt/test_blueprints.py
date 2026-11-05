from copy import deepcopy
import pytest
from services.ntt.blueprints import catalog,build,VERSION
from services.ntt.domain import checks,price
from services.ntt.cmdb import delta

@pytest.mark.parametrize('spec',catalog(),ids=lambda b:b['id'])
def test_every_blueprint_compiles_deterministically_with_visible_scope(spec):
    s=build(spec['id'],VERSION,'acme',spec['name'])
    assert s==build(spec['id'],VERSION,'acme',spec['name'])
    assert s['nodes'] and s['edges']
    assert not any(c['key'].startswith('tenancy-') for c in checks(s))
    if spec['source']=='new':assert s['facts']['management_model']=='managed' and s['platform'].startswith('openshift')
    if any(n['sku']=='custom' for n in s['nodes']):assert not price(s)['complete']

def test_template_changes_preserve_count_and_do_not_invent_database_or_dr():
    s=build('managed-vms',VERSION,'acme','My VMs',{'vm_count':17,'vm_size':'vm-l','storage_tb':3})
    assert s['facts']['vm_count']==17
    assert next(n['quantity'] for n in s['nodes'] if n['sku']=='vm-l')==17
    assert next(n['quantity'] for n in s['nodes'] if n['sku']=='managed-24')==17
    assert not any(n['sku']=='db' or n['zone']=='Recovery' for n in s['nodes'])

def test_kubernetes_runs_in_ove_guest_control_plane_and_worker_vms():
    s=build('kubernetes',VERSION,'acme','Containers',{'workers':5})
    assert s['platform']=='openshift_virtualization'
    cluster=s['guest_clusters'][0]
    assert len(cluster['control_plane_ids'])==3
    assert len(cluster['worker_ids'])==5
    assert s['facts']['vm_count']==8
    assert all(n['sku'].startswith('vm-') for n in s['nodes'] if n['id'] in cluster['control_plane_ids']+cluster['worker_ids'])
    assert not price(s)['complete']

def test_change_template_retains_baseline_and_calculates_delta():
    s=build('expand-estate',VERSION,'acme','Expansion',{'additional_vms':4,'additional_tb':2,'commitment':12})
    baseline=deepcopy(s['baseline'])
    assert next(n['quantity'] for n in baseline['solution']['nodes'] if n['sku']=='vm-m')==12
    assert next(n['quantity'] for n in s['nodes'] if n['sku']=='vm-m')==16
    assert delta(s)['monthly_after']!=delta(s)['monthly_before']
    assert s['baseline']==baseline

@pytest.mark.parametrize('ident,version,params', [('missing',1,{}),('managed-vms',0,{}),('managed-vms',1,{'vm_count':0}),('managed-vms',1,{'vm_count':True}),('kubernetes',1,{'workers':101}),('managed-vms',1,{'price':1}),('add-dr',1,{'recovery_region':'Mumbai'})])
def test_invalid_or_stale_template_configuration_is_rejected(ident,version,params):
    with pytest.raises(ValueError):build(ident,version,'acme','Template',params)
