"""Authoritative supplied catalog, with isolated historical pricebooks."""
from copy import deepcopy
import json
from pathlib import Path
from . import catalog_legacy as legacy
from .targets import forbidden_product

SOURCE=json.loads(Path(__file__).with_name('data').joinpath('builder_baseline.json').read_text())
PRICEBOOK='NTT-SOURCE-2026-10-08'
LEGACY_PRICEBOOK=legacy.LEGACY_PRICEBOOK
CUSTOMERS=legacy.CUSTOMERS
# Internal semantic keys preserve existing design logic; public SKU codes are source codes.
ALIASES={
 'NTT-VM-G2x8':'vm-s','NTT-VM-G4x16':'vm-m','NTT-VM-G8x32':'vm-l','NTT-VM-G16x64':'vm-xl',
 'NTT-DH-STD':'host','NTT-DH-HIMEM':'host-xl','NTT-GPU-<model>':'gpu',
 'NTT-BLK-PERF':'block','NTT-OBJ-STD':'object','NTT-FILE-NFS':'file',
 'NTT-NET-INET-MBPS':'internet','NTT-NET-PIP':'ip','NTT-NET-LB-L7':'lb',
 'NTT-SEC-FW-SHARED':'firewall','NTT-SEC-WAF':'waf','NTT-SEC-EDR':'endpoint',
 'NTT-BKP-CV-LIC-FET':'backup','NTT-BKP-STORE-IMM':'immutable','NTT-BKP-STORE-PRI':'backup-repo',
 'NTT-DR-REPL-VM':'dr','NTT-DR-TEST':'dr-test','NTT-DB-PG-MGD':'db',
 'NTT-LIC-RHEL-VM':'linux','NTT-LIC-NVAIE-GPU':'gpu-license',
 'NTT-MS-OS':'managed-24','NTT-MS-NET':'managed-network','NTT-MS-OCP-CLUSTER':'managed-platform'}
CATEGORIES={'compute_vm':'Compute','compute_dedicated':'Compute','compute_gpu':'GPU','openshift':'Platform','openshift_licence':'Licenses','network':'Network','security':'Security','backup':'Protection','dr':'Protection','database':'Database','messaging':'Messaging','managed_service':'Managed Services','professional_service':'Services'}
CATALOG=[]
for source in SOURCE['sku_catalog_template']:
    if forbidden_product(source):continue
    code=source['sku'];ident=ALIASES.get(code,code);attrs=source['attributes'];family=source['family']
    unit=source['unit']+(' / month' if source['billing_metric']=='monthly' else '')
    conversion=None
    if ident in ('block','object','file','immutable','backup-repo') and source['unit'] in ('GiB','TiB'):
        unit='TB planning scope / month';conversion='Confirm decimal TB to '+source['unit']+' conversion before commercial mapping.'
    if ident=='internet':unit='100 Mbps planning unit / month'
    CATALOG.append(dict(id=ident,sku=code,name=source['name'],category=CATEGORIES.get(family,'Storage' if family.startswith('storage') else 'Licenses' if 'licence' in family else family),tenancy='dedicated' if family in ('compute_dedicated','compute_gpu') else 'both',price=None,floor=None,unit=unit,source_unit=source['unit'],quantity_conversion=conversion,spec=source['notes'] or json.dumps(attrs) if attrs else source['notes'] or 'Configuration and commercial mapping require review',cpu=attrs.get('vcpu',0),memory=attrs.get('ram_gib',0),one_time=source['billing_metric']!='monthly',pricebook=PRICEBOOK,currency=None,provenance='supplied_source',status='unpriced',requires=source['requires'],includes=source['includes'],family=family,reservation_rates={},reservation_basis='No reservation prices supplied',price_basis='No price supplied in ntt_builder_rules.json',regions=[]))
ACTIVE_BY_ID={i['id']:i for i in CATALOG}
from .dpc import catalog_items as dpc_catalog_items, PRICEBOOK as DPC_PRICEBOOK
DPC_BY_ID={**{key:{**deepcopy(item),'currency':'USD'} for key,item in ACTIVE_BY_ID.items()},
           **{item['id']:item for item in dpc_catalog_items()}}
from .cloud_price import catalog_items, PROVIDERS
CLOUD_BY_ID={i['id']:i for provider in PROVIDERS for i in catalog_items(provider)}
BY_ID={k:v for k,v in {**ACTIVE_BY_ID,**legacy.BY_ID,**CLOUD_BY_ID,**{i['id']:i for i in dpc_catalog_items() if i['id'] not in ACTIVE_BY_ID}}.items() if not forbidden_product(v)}

def items_for(pricebook=None):
    if pricebook==DPC_PRICEBOOK:
        from .commercial_catalog import apply
        return apply(DPC_BY_ID)
    if isinstance(pricebook,str) and pricebook.startswith('cloud/'):
        parts=pricebook.split('/')
        if len(parts)!=4:raise ValueError('Invalid cloud pricebook.')
        _,provider,region,snapshot=parts
        return {i['id']:i for i in catalog_items(provider,snapshot,region)}
    if pricebook==PRICEBOOK:return ACTIVE_BY_ID
    return {k:v for k,v in legacy.items_for(pricebook).items() if not forbidden_product(v)}

def currency_for(pricebook=None):
    return 'USD' if pricebook==DPC_PRICEBOOK or isinstance(pricebook,str) and pricebook.startswith('cloud/') else 'INR'

def catalog(commercial=True,pricebook=PRICEBOOK):
    rows=deepcopy(list(items_for(pricebook).values()))
    if not commercial:
        for row in rows:
            for key in ('floor','annual_floor','floor_basis','approved_cost','cost_price','cost_status','cost_currency','cost_basis','commercial_approval'):row.pop(key,None)
    return rows

def is_priced(item):
    import math
    return bool(item) and all(type(item.get(k)) in (int,float) and math.isfinite(item[k]) and item[k]>=0 for k in ('price','floor'))

def is_vm(sku):
    return sku in ('vm-s','vm-m','vm-l','vm-xl') or BY_ID.get(sku,{}).get('family')=='compute_vm'

def template(mode):
    result=legacy.template(mode)
    result['nodes']=[n for n in result['nodes'] if not forbidden_product(n)]
    ids={n['id'] for n in result['nodes']}
    result['edges']=[e for e in result['edges'] if e['source'] in ids and e['target'] in ids]
    return result
