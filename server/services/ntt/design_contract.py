"""Bounded design decisions and deterministic cross-component invariants."""
import re
from .topology import role

PLATFORMS=('unknown','openshift_virtualization','openshift_containers','aws','azure','gcp')
ZONES=('internet','perimeter','partner_dmz','application','database','shared_services','management','backup')

def security_zone(node):
    return node.get('security_zone') or {'internet':'internet','firewall':'perimeter','dmz':'partner_dmz','load_balancer':'partner_dmz','app':'application','database':'database','messaging':'shared_services'}.get(role(node),'shared_services')

def dr_requested(solution):
    from .defaults import no_dr
    if no_dr(solution.get('answers',{}).get('dr_scope','')):return False
    if not solution.get('answers',{}).get('dr_scope') and no_dr(solution.get('brief','')):return False
    return bool(solution.get('recovery_region') or 'recovery_plan' in solution or any(n['sku']=='dr' for n in solution['nodes']) or re.search(r'\bDR\b|disaster recovery|recovery site',solution.get('answers',{}).get('dr_scope','')+' '+solution.get('brief',''),re.I))

def validate_decisions(solution):
    if solution.get('platform','unknown') not in PLATFORMS:raise ValueError('Choose a supported infrastructure platform.')
    for node in solution['nodes']:
        if node.get('security_zone',security_zone(node)) not in ZONES:raise ValueError('Choose a supported security zone.')
        if node.get('platform','unknown') not in PLATFORMS:raise ValueError('Choose one platform for this component.')
        config=node.get('database_config')
        if config is None:continue
        if role(node)!='database' or not isinstance(config,dict) or set(config)!={'topology','replicas','replication','failover'}:raise ValueError('Invalid database replication configuration.')
        if config['topology'] not in ('unknown','single','primary_replica','cluster') or config['replication'] not in ('unknown','sync','async','none') or config['failover'] not in ('unknown','automatic','manual','none'):raise ValueError('Invalid database topology decision.')
        if type(config['replicas']) is not int or not 0<=config['replicas']<=100:raise ValueError('Replica count must be between 0 and 100.')
    return solution

def findings(solution):
    issues=[]
    def add(key,message):issues.append({'key':key,'message':message,'level':'blocking'})
    platform=solution.get('platform','unknown')
    compute=[n for n in solution['nodes'] if n['sku'].startswith('vm-') or n['sku'] in ('host','host-xl')]
    if compute and platform=='unknown':add('platform-choice','Confirm OpenShift Virtualization, AWS, Azure or GCP; a VM size does not establish platform entitlement.')
    for node in compute:
        chosen=node.get('platform',platform)
        if chosen in ('unknown','mixed'):add('platform-'+node['id'],'Choose the platform for '+node['label']+'.')
        if chosen=='openshift_containers' and node['sku'].startswith('vm-'):add('platform-vm-'+node['id'],'OpenShift containers alone do not supply VM runtime entitlement for '+node['label']+'. Confirm OpenShift Virtualization or change the workload model.')
    if dr_requested(solution) and 'recovery_plan' not in solution:add('dr-default-scope','DR requested: propose every primary service, then confirm inclusions, exclusions and standby capacity in Recovery scope.')
    nodes={n['id']:n for n in solution['nodes']}
    for edge in solution['edges']:
        if (security_zone(nodes[edge['source']]) in ('internet','partner_dmz') or role(nodes[edge['source']]) in ('internet','dmz')) and (security_zone(nodes[edge['target']])=='database' or role(nodes[edge['target']])=='database'):add('zone-boundary-'+edge['id'],'Direct Internet/DMZ traffic to the database zone bypasses the application boundary. Correct the flow or document a reviewed gateway design.')
    for node in solution['nodes']:
        if role(node)!='database':continue
        config=node.get('database_config',{})
        if config.get('topology','unknown')=='unknown':add('database-topology-'+node['id'],'Confirm single instance, primary/replica or cluster topology for '+node['label']+'.')
        elif config['topology'] in ('primary_replica','cluster'):
            if config.get('replicas',0)<1 or config.get('replication','unknown') in ('unknown','none') or config.get('failover','unknown') in ('unknown','none'):add('database-replication-'+node['id'],'Confirm replica count, sync/async replication and failover for '+node['label']+'.')
            if node['quantity']<1+config.get('replicas',0):add('database-capacity-'+node['id'],'Database quantity for '+node['label']+' must cover the primary and every replica; compute, storage and subscriptions need separate coverage.')
        elif config.get('replicas',0)>0 or config.get('replication') not in ('none','unknown'):add('database-single-'+node['id'],'A single-instance database cannot also specify replicas or replication.')
        if config.get('topology')=='single' and solution.get('facts',{}).get('availability_percent',0)>=99.95:add('database-ha-'+node['id'],'Single-instance '+node['label']+' does not establish the requested HA design. Validate the failure model and recovery evidence.')
    return issues
