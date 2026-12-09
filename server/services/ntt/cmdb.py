"""Versioned local ServiceNow-shaped inventory and immutable change baselines."""
from copy import deepcopy
from hashlib import sha256
import json
from .domain import validate, price
from .catalog_legacy import PRICEBOOK


def baseline(customer):
    def node(key,sku,name,quantity,zone):
        return dict(id='ci-'+customer+'-'+key,cmdb_ci='SN-'+customer+'-'+key,sku=sku,label=name,quantity=quantity,zone='Primary',security_zone=zone,position={'x':0,'y':0},note='Imported from local inventory fixture v1',placement='shared')
    nodes=[node('wan','internet','Internet connectivity',1,'internet'),node('fw','firewall','Managed perimeter firewall',1,'perimeter'),node('lb','lb','Application load balancer',1,'partner_dmz'),node('app','vm-m','Application VMs',12,'application'),node('db','db','PostgreSQL primary and replica',2,'database'),node('storage','block','Application and database storage',6,'shared_services'),node('backup','backup','Managed backup',6,'shared_services')]
    nodes[4]['database_config']={'topology':'primary_replica','replicas':1,'replication':'sync','failover':'automatic'}
    from .topology import plan
    solution=plan(dict(name='Installed customer environment',brief='Existing application estate',mode='shared',platform='openshift_virtualization',region='Mumbai',recovery_region='',term=36,discount=0,answers={'workload':'Existing application estate: 12 application VMs and PostgreSQL.','management':'NTT manages infrastructure and database.'},facts={'vm_count':12},evidence={},pricebook=PRICEBOOK,nodes=nodes,edges=[]),include_recovery=False)
    digest=sha256(json.dumps(solution,sort_keys=True).encode()).hexdigest()
    return dict(source='ServiceNow',mode='local_fixture',snapshot_id='inventory-v1-'+customer,hash=digest,customer_id=customer,solution=solution)


def import_solution(customer,name,brief):
    record=baseline(customer);result=deepcopy(record['solution'])
    result.update(name=name,brief=brief,baseline=record)
    return validate(result)


def delta(solution):
    record=solution.get('baseline')
    if not record:return None
    before=record['solution'];old={n['id']:n for n in before['nodes']};new={n['id']:n for n in solution['nodes']}
    fields=('sku','quantity','zone','placement','commitment_months','security_zone','platform','database_config','label','note','software','architecture_role')
    changes=[]
    for ident in sorted(old.keys()|new.keys()):
        a,b=old.get(ident),new.get(ident)
        if a is None:changes.append(dict(id=ident,action='Add',name=b['label'],fields=['component'],before=None,after=b))
        elif b is None:changes.append(dict(id=ident,action='Delete',name=a['label'],fields=['component'],before=a,after=None))
        else:
            changed=[key for key in fields if a.get(key)!=b.get(key)]
            if changed:changes.append(dict(id=ident,action='Change' if 'commitment_months' in changed or 'sku' in changed else 'Modify',name=b['label'],fields=changed,before=a,after=b))
    old_edges={(e['source'],e['target'],e['label'],e.get('kind','dependency')) for e in before['edges']};new_edges={(e['source'],e['target'],e['label'],e.get('kind','dependency')) for e in solution['edges']}
    return dict(cost_basis=record.get('cost_basis','Planning catalog estimate'),source=record['source'],mode=record['mode'],snapshot_id=record['snapshot_id'],baseline_hash=record['hash'],changes=changes,relationships_added=len(new_edges-old_edges),relationships_removed=len(old_edges-new_edges),monthly_before=price(before)['monthly'],monthly_after=price(solution)['monthly'],complete=price(solution)['complete'],writeback='Not submitted to CMDB or billing')
