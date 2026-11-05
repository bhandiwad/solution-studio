"""Disclosed planning defaults, never approved catalogue facts."""
from copy import deepcopy


def collect(solution):
    assumptions=deepcopy(solution.get('management',{}).get('assumptions',[]))
    defaults=[a for a in solution.get('assumptions',[]) if a.get('source')=='planning-defaults-1']
    if defaults:
        prominent={'application_scope','criticality_tier','management_tier','quote_validity_days','retention_days','rpo_minutes','rto_minutes','repository_tb'}
        summary=' '.join(a['text'] for a in defaults if a.get('field') in prominent)
        assumptions.append({'id':'standard-scope','label':summary,'status':'assumed','items':deepcopy(defaults)})
    assumptions.extend(deepcopy([a for a in solution.get('assumptions',[]) if a.get('source')!='planning-defaults-1']))
    storage=solution.get('intake',{}).get('storage_plan')
    if storage:
        assumptions.append({'id':'inventory-storage','label':f"RVTools allocated disks: {storage['source_allocated_gib']:g} GiB ({storage['source_decimal_tb']:.3f} decimal TB); initial storage scope {storage['planning_tb']} TB. {storage['known_workloads']} of {storage['total_workloads']} workloads have known disks. {storage['basis']}",'source':'RVTools vInfo/vDisk allow-listed allocations','status':storage['status']})
    assumptions.append({'id':'gst-planning','label':'GST planning rate: 18% on ex-tax amounts; Finance confirms applicable tax treatment.','source':'Implementation design 0.4','status':'assumed'})
    if solution.get('facts',{}).get('reduction_ratio',1)==1:
        assumptions.append({'id':'backup-reduction','label':'Backup reduction is 1.0 until measured evidence is approved.','source':'Implementation design 0.4','status':'assumed'})
    return assumptions
