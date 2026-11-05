from copy import deepcopy
from services.ntt import catalog, catalog_legacy, builder
from services.ntt.domain import new_solution, price, checks, validate
from services.ntt.requirements import reconcile_vm_count
from services.ntt.topology import role
from services.ntt.rule_store import SEED
from services.ntt.targets import forbidden_product


def test_source_is_the_only_active_catalog_and_rule_seed():
    assert len(catalog.CATALOG)==len({i['sku'] for i in catalog.CATALOG})==119
    assert len(builder.BASELINE['sku_catalog_template'])==124
    assert {i['sku'] for i in catalog.CATALOG}==set(builder.TEMPLATES)
    assert not any(forbidden_product(item) for item in catalog.CATALOG)
    assert len(SEED)==191 and len(builder.BASELINE['parameters'])==66
    assert all(i['price'] is None and i['floor'] is None and not i['reservation_rates'] for i in catalog.CATALOG)
    assert catalog.items_for(catalog_legacy.PRICEBOOK)=={key:item for key,item in catalog_legacy.BY_ID.items() if not forbidden_product(item)}
    assert catalog.catalog(pricebook=catalog_legacy.PRICEBOOK)==[item for item in catalog_legacy.catalog() if not forbidden_product(item)]


def test_new_design_is_unpriced_and_new_vm_flavors_preserve_quantity():
    s=new_solution('Capacity','shared','10 VMs, 1 TB storage, backup and no DR')
    vm=next(n for n in s['nodes'] if catalog.is_vm(n['sku']))
    vm['sku']='NTT-VM-C4x8'
    assert vm['sku'] in catalog.ACTIVE_BY_ID
    s=validate(reconcile_vm_count(s))
    assert sum(n['quantity'] for n in s['nodes'] if catalog.is_vm(n['sku']))==10
    assert role(vm)=='app'
    assert not price(s)['complete'] and price(s)['monthly']==0
    assert len(price(s)['unpriced_nodes'])==len(s['nodes'])
    assert any(c['key'].startswith('catalog-unit-') for c in checks(s))


def test_source_dependencies_recognize_existing_aliases_only_at_same_site():
    s=new_solution('Capacity','shared','10 VMs, backup and no DR')
    code='NTT-VM-G4x16'
    vm=next(n for n in s['nodes'] if n['sku']=='vm-m')
    plan=builder.dependency_plan(s,code)
    assert next(i for i in plan['items'] if i['sku']==code)['existing_node']==vm['id']
    assert next(i for i in builder.dependency_plan(s,code,'Recovery')['items'] if i['sku']==code)['existing_node'] is None
    updated=builder.add_template(s,code)
    assert len([n for n in updated['nodes'] if n['sku']=='vm-m' or n.get('template_sku')==code])==1
    assert any(c['key'].startswith('dependency-') for c in checks(s))
