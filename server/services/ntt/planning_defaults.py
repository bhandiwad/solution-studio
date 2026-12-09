"""Explicit, editable proposal defaults. Never vendor evidence or approvals."""
from copy import deepcopy
import math
import re

VERSION = 'planning-defaults-1'
OPTION_PATTERNS = {
    'rightsizing_requested': r'right.?siz', 'gpu_required': r'\b(?:gpu|h100|h200|a100|b200)\b',
    'scheduled_workloads': r'\bscheduled\b', 'container_workloads': r'\b(?:kubernetes|k8s|containers?)\b',
    'disconnected_cluster': r'\b(?:air.?gapped|disconnected)\b',
    'multicluster_security_required': r'\b(?:multi.?cluster security|advanced cluster security)\b',
    'preserve_network_identity': r'\b(?:preserve|keep|retain)\b.{0,30}\b(?:ip|network)',
    'snapshot_policy': r'\bsnapshots?\b', 'multiwriter_required': r'\b(?:multi.?writer|shared disks?)\b',
    'encryption_at_rest': r'\bencrypt', 'internet_facing': r'\b(?:internet.?facing|public.?facing|e.?commerce|public web)\b',
    'private_connectivity_required': r'\b(?:mpls|cross.?connect|private connectivity|expressroute|direct connect)\b',
    'site_vpn_required': r'\b(?:vpn|ipsec)\b', 'cross_site_app_database': r'\bcross.?site\b',
    'dual_links': r'\b(?:dual|redundant)\s+(?:links?|circuits?)\b',
    'metered_network': r'\bmetered\b', 'multiple_customer_sites': r'\b(?:multiple sites|two sites)\b',
    'http_service': r'\b(?:web|http|api|portal|e.?commerce)\b',
    'sensitive_data': r'\b(?:pci|payment|rbi|personal data|pii|loan|banking)\b',
    'smb_required': r'\b(?:smb|cifs)\b', 'sso_required': r'\b(?:sso|active directory|ldap)\b',
    'customer_managed_keys': r'\b(?:customer.?managed key|byok)\b', 'hsm_required': r'\bhsm\b',
    'ransomware_protection': r'\bransomware\b', 'immutable_required': r'\bimmutab',
    'read_replica_required': r'\bread replica', 'oracle_enterprise': r'\boracle enterprise\b',
    'oracle_standard2': r'\b(?:oracle standard|se2)\b', 'oracle_data_guard': r'\bdata guard\b',
    'licence_cost_optimization': r'\blicen[sc].{0,20}optimi',
    'byol': r'\b(?:byol|bring.{0,10}licen[sc])', 's4hana_migration': r'\bs/4|s4hana\b',
    'customer_supplied_items': r'\b(?:byol|customer.?supplied)\b',
}


def apply(solution):
    result=deepcopy(solution);facts=result.setdefault('facts',{})
    nodes=result.get('nodes',[]);metadata=result.get('management',{}).get('nodes',{})
    # Only customer scope and selected application labels influence defaults.
    # Generated policy/assumption prose must never turn a feature on.
    text=' '.join([result.get('brief',''),*(v for k,v in result.get('answers',{}).items() if k in ('workload','services','availability','network','security','catalog_requests') and not v.startswith('Confirmed planning assumption:')),
                   *(n.get('label','')+' '+n.get('software','') for n in nodes if not metadata.get(n['id'],{}).get('generated'))])
    assumptions={a['id']:a for a in result.get('assumptions',[]) if isinstance(a,dict) and a.get('id')
                 and (a.get('source')!=VERSION or a.get('value')==facts.get(a.get('field')))}
    derived={'ove_worker_execution_node_ids','control_plane_config_node_ids','allocated_public_ips',
             'backup_covered_node_ids','backup_license_quantity','backup_subscription_node_ids',
             'protected_tb','restore_gb','repository_tb','pvc_covered_node_ids','backup_licensed_node_ids'}
    derived.update({'dr_protected_node_ids','replication_node_ids','dr_replicated_usable_gib',
                    'dr_storage_available_gib','dr_recovery_order','dr_public_ips'})
    for key in derived:
        if assumptions.get('default:'+key,{}).get('value') == facts.get(key) and 'default:'+key in assumptions:
            facts.pop(key,None); assumptions.pop('default:'+key,None)
    def default(key,value,label):
        if key in facts:return
        facts[key]=value
        assumptions['default:'+key]={'id':'default:'+key,'field':key,'value':deepcopy(value),
                                    'text':label,'status':'assumed','source':VERSION}
    for key,pattern in OPTION_PATTERNS.items():
        if not re.search(pattern,text,re.I) or key=='internet_facing' and re.search(r'\b(?:not|no)\s+(?:internet|public)[ -]facing\b',text,re.I):default(key,False,'Not requested: '+key.replace('_',' ')+'.')
        elif assumptions.get('default:'+key,{}).get('value') is False and facts.get(key) is False:
            facts.pop(key);assumptions.pop('default:'+key,None)
        # A positive phrase remains a real scope decision for the parser/reviewer;
        # do not falsely infer no scope when a product was explicitly requested.
    default('application_scope','listed_services','Only listed application services are in scope; add further services in Design together.')
    default('criticality_tier','T3','Standard service tier (T3); change for business-critical workloads.')
    if facts.get('availability_percent',0)>=99.95 or re.search(r'99\.9[59]|\b(?:mission.?critical|tier.?1|t1)\b',text,re.I):
        if assumptions.get('default:criticality_tier',{}).get('value')==facts.get('criticality_tier'):
            facts['criticality_tier']='T1';assumptions['default:criticality_tier']['value']='T1'
            assumptions['default:criticality_tier']['text']='Critical service tier from the requested availability; confirm service classification.'
    default('compliance_frameworks',[], 'No additional compliance framework requested.') if not re.search(r'\b(?:pci|rbi|sebi|hipaa|gdpr|dpdp|iso)\b',text,re.I) else None
    default('management_model','managed','NTT-managed infrastructure and guest OS.')
    default('management_tier','24x7','24×7 infrastructure and guest OS operations.')
    default('managed_service_hours','24x7','24×7 managed service coverage.')
    default('quote_validity_days',30,'Quote valid for 30 days.')
    default('business_service',result.get('name','Cloud service'),'Group the estate under this opportunity service name.')
    default('service_owner','NTT managed services','NTT managed services owns the infrastructure service; application ownership remains with the customer.')
    default('uniform_service_scope',True,'Use the opportunity service classification for workloads without a specific override.')
    default('billing_country','IN','India billing entity for planning; Finance confirms tax treatment.')
    default('single_tenancy_required',result.get('mode')=='dedicated','Use the selected shared or dedicated tenancy.')
    default('managed_response_minutes',60,'Managed-service response target: 60 minutes, subject to service approval.')
    default('requested_availability_pct',facts.get('availability_percent',99.9),'Use the requested availability, or 99.9% for a standard service.')
    from .design_contract import dr_requested
    if not dr_requested(result):
        for key in ('dr_required','replication_required','replication_method','replication_interval_minutes',
                    'dr_operating_mode','dr_test_clone_gib','dr_network_mode','dr_partner_allowlist_actions'):
            if 'default:'+key in assumptions and assumptions['default:'+key].get('value')==facts.get(key) and facts.get(key) is not False:
                facts.pop(key,None);assumptions.pop('default:'+key,None)
        default('dr_required',False,'Application DR excluded unless requested.')
        default('replication_required',False,'No cross-site replication unless DR is requested.')
    else:
        for key in ('dr_required','replication_required'):
            if assumptions.get('default:'+key,{}).get('value') is False and facts.get(key) is False:
                facts.pop(key,None);assumptions.pop('default:'+key,None)
        for key in ('rpo_minutes','rto_minutes'):
            item=assumptions.get('default:'+key,{})
            if item.get('text','').startswith('Backup-only') and item.get('value')==facts.get(key):
                facts.pop(key,None);assumptions.pop('default:'+key,None)
    if any(n['sku'] in ('backup','dpc-rubrik') for n in nodes):
        default('retention_days',30,'Daily backups retained for 30 days.')
        default('backup_retention_days',facts['retention_days'],'Use the selected backup retention.')
        default('backup_frequency_minutes',1440,'Daily backup schedule.')
        if dr_requested(result):
            default('backup_rpo_minutes',1440,'Backup restore-point objective: 24 hours. Cross-site replication is checked separately against the requested DR RPO.')
        default('daily_change_pct',2,'Backup sizing uses 2% daily change; editable planning estimate.')
        default('fulls_retained',2,'Retain two full backups per copy.')
        default('incrementals_retained',max(0,int(facts['retention_days'])-2),'Remaining daily restore points use incrementals.')
        default('backup_copies',1,'One backup copy; offsite recovery is separate.')
        default('reduction_ratio',1,'No deduplication/compression savings assumed.')
        if not dr_requested(result):
            default('rpo_minutes',1440,'Backup-only RPO: 24 hours.')
            default('rto_minutes',1440,'Backup-only RTO: 24 hours; restore performance requires validation.')
    if result.get('management',{}).get('profile')=='ntt_dpc':
        def ids(*roles):return sorted(n['id'] for n in nodes if metadata.get(n['id'],{}).get('role') in roles)
        default('platform_operator','ntt','NTT operates the OpenShift platform.')
        default('ove_worker_execution','bare_metal','OVE workers use the selected physical host profile.')
        default('ove_worker_execution_node_ids',ids('worker'),'Use all compiled worker hosts for OVE.')
        default('control_plane_config_node_ids',ids('control_plane'),'Use the compiled control-plane nodes.')
        default('control_plane_vcpu_each',4,'Control plane: 4 vCPU per node.')
        default('control_plane_ram_gib_each',16,'Control plane: 16 GiB RAM per node.')
        default('control_plane_storage_tier','performance','Performance storage for the control plane; latency evidence remains separate.')
        ip_nodes=[n for n in nodes if metadata.get(n['id'],{}).get('role')=='public_ip' and n.get('zone')=='Primary']
        if ip_nodes:default('allocated_public_ips',sum(n['quantity'] for n in ip_nodes),'Public IP allocation from the compiled BoM.')
        if ids('backup'):
            from .catalog import is_vm
            guests=[n['id'] for n in nodes if is_vm(n['sku'])]
            protected=sorted(set(guests+ids('pure_storage','volume_allocation','registry')))
            default('backup_covered_node_ids',protected,'Protect all workload and platform storage in the design.')
            default('backup_inventory_complete',True,'The proposed backup scope covers the listed design; application consistency requires Delivery review.')
            default('backup_license_metric','site','Rubrik planning catalogue uses a site subscription.')
            default('backup_license_quantity',sum(n['quantity'] for n in nodes if n['id'] in ids('backup')),'Rubrik site quantity from the BoM.')
            default('backup_subscription_node_ids',ids('backup'),'Use the compiled Rubrik service.')
            default('restart_minutes',min(120,facts.get('rto_minutes',1440)/4),'Planning allowance: up to two hours or one quarter of the requested RTO for detection, restart and validation.')
            workloads=result.get('workloads',[])
            if workloads and all(type(w.get('disk_gib')) in (int,float) for w in workloads):
                tb=sum(w['disk_gib'] for w in workloads)*2**30/1e12
                default('protected_tb',round(tb,6),'Backup source size uses imported allocated disks; no usage reduction assumed.')
                default('restore_gb',round(tb*1000,3),'Plan a full restore of imported workload disks.')
                need=(facts['protected_tb']*facts['fulls_retained']+facts['protected_tb']*facts['daily_change_pct']/100*facts['incrementals_retained'])*facts['backup_copies']/facts['reduction_ratio']
                default('repository_tb',math.ceil(need*1.2),'Backup repository: calculated retention footprint plus 20% headroom, rounded up to TB; capacity approval remains separate.')
        if metadata:
            from .proposal_policy import VERSION as policy_version
            result['management']['proposal_policy']=policy_version
            if dr_requested(result):
                default('dr_required',True,'DR is included for the selected application workloads.')
                default('replication_required',True,'Cross-site replication is proposed for the selected recovery scope.')
                default('rpo_minutes',1440,'DR planning RPO: 24 hours; Architect can change this target.')
                default('rto_minutes',1440,'DR planning RTO: 24 hours; validate application recovery before acceptance.')
                default('replication_method','asynchronous','Proposed asynchronous Pure/Portworx replication; confirm supported product capability.')
                default('replication_interval_minutes',min(60,facts.get('rpo_minutes',60)),'Proposed replication interval is bounded by the requested RPO; validate change rate and link capacity before build.')
                default('dr_operating_mode','warm_standby','Full-size preprovisioned recovery VMs; application activation follows the runbook.')
                from .catalog import is_vm
                protected=sorted(n['recovery_of'] for n in nodes if n.get('zone')=='Recovery' and n.get('recovery_of') and is_vm(n['sku']))
                default('dr_protected_node_ids',protected,'DR covers the explicitly selected primary workloads.')
                default('replication_node_ids',protected,'Replicate the selected recovery workload volumes.')
                plan=result.get('intake',{}).get('recovery_storage_plan',{})
                if plan.get('status')=='assumed' and plan.get('journal_percent')==15:
                    default('dr_replicated_usable_gib',plan['source_allocated_gib'],'DR replicas preserve imported disk allocations.')
                    default('dr_storage_available_gib',plan['planning_tb']*1e12/2**30,'DR allocated storage includes 15% replication journal reserve, rounded up to TB.')
                    default('dr_test_clone_gib',0,'No concurrent isolated DR test clone is included; add capacity for non-disruptive testing.')
                elif not result.get('intake'):
                    primary={n['id']:n for n in nodes if n['zone']=='Primary' and n['sku']=='block'}
                    replicas=[n for n in nodes if n['zone']=='Recovery' and n['sku']=='block' and n.get('recovery_of') in primary]
                    if replicas:
                        data=sum(primary[i]['quantity'] for i in {n['recovery_of'] for n in replicas})*1e12/2**30
                        default('dr_replicated_usable_gib',data,'DR data follows the selected primary block allocations; no usage reduction assumed.')
                        default('dr_storage_available_gib',sum(n['quantity'] for n in replicas)*1e12/2**30,'Available DR block capacity from the saved design; journals are checked against this allocation.')
                        default('dr_test_clone_gib',0,'No concurrent isolated DR test clone is included; add capacity for non-disruptive testing.')
                default('dr_network_mode','re_ip','Use separate recovery subnets and DNS cutover; no L2 extension assumed.')
                default('dr_partner_allowlist_actions',[],'Partner allowlist requirements are confirmed during delivery discovery.')
                recovery_ips=[n for n in nodes if n.get('zone')=='Recovery' and metadata.get(n['id'],{}).get('role')=='public_ip']
                if recovery_ips:default('dr_public_ips',sum(n['quantity'] for n in recovery_ips),'Recovery public IP quantity follows the priced architecture.')
                recovery=[n for n in nodes if n.get('zone')=='Recovery']
                order=sorted(recovery,key=lambda n:(is_vm(n['sku']),metadata.get(n['id'],{}).get('role') not in ('management_host','identity','kms','dns','backup'),n['id']))
                default('dr_recovery_order',[n['id'] for n in order],'Recover management, identity, secrets, DNS and backup before application VMs.')
            default('platform_minor_upgrade_interval_months',12,'Plan platform minor upgrades annually within the supported release lifecycle.')
            default('pvc_storage_provider','portworx','Pure-backed Portworx persistent volumes.')
            default('pvc_storage_class','ntt-pure-portworx-rwx','Proposed persistent-volume storage class; validate CSI support before build.')
            default('pvc_access_modes',['RWO','RWX'],'Plan RWO guest volumes and RWX storage for live migration.')
            default('pvc_covered_node_ids',sorted(set(ids('guest_allocation','volume_allocation'))),'Map all proposed guest and platform volumes to the selected storage class.')
            default('pvc_inventory_complete',True,'The proposed volume mapping covers the listed target design.')
            default('backup_licensed_node_ids',sorted(set(ids('guest_allocation','worker','management_host'))),'Rubrik site service covers all listed guest VMs and platform hosts.')
            default('planned_restore_mbps',2000000/3600,'Restore sizing assumes 2 TB/hour end to end; validate during acceptance. This is not measured Rubrik performance.')
            default('data_residency','India','Plan primary, backup and log storage in India.')
            default('migration_approach','rehost','Rehost imported workloads with their existing allocated capacity.')
            default('uniform_migration_approach',True,'Apply rehost to the imported estate unless a workload has an explicit alternative.')
            default('sizing_evidence_type','allocated','Imported capacity is allocated capacity, not measured demand.')
            if result.get('workloads') and not result.get('guest_clusters'):
                default('container_sizing_mode','existing_vms','Existing Kubernetes remains inside the imported guest VMs; no pod redesign is requested.')
            profiles=result.setdefault('workload_inputs',{})
            for node in nodes:
                if metadata.get(node['id'],{}).get('role') not in ('firewall','ingress_load_balancer'):continue
                profile=profiles.setdefault(node['id'],{})
                hosts=sorted(n['id'] for n in nodes if n.get('zone')==node.get('zone') and metadata.get(n['id'],{}).get('role')=='management_host')
                if len(hosts)>=node['quantity']:
                    profile.setdefault('ha_member_host_ids',hosts[:node['quantity']])
                if metadata[node['id']]['role']=='firewall':
                    profile.setdefault('security_failure_units',1)
                    profile.setdefault('security_load_sharing','active_passive')
                    bandwidth=sum(n['quantity']*100 for n in nodes if n.get('zone')==node.get('zone') and metadata.get(n['id'],{}).get('role')=='internet')
                    profile.setdefault('firewall_required_mbps',max(100,bandwidth))
                    profile.setdefault('firewall_threat_mbps_each',500)
            assumptions['standard-network-performance']={'id':'standard-network-performance','source':'ntt-dpc-planning','status':'assumed',
                'text':'Palo Alto and F5 virtual HA pairs use separate management hosts. Firewall sizing assumes 500 Mbps per active appliance with threat prevention; validate the selected model and throughput before acceptance.'}
    # An added GPU/container product must reopen scope even when a prior brief
    # default excluded it. User-entered values are left for consistency checks.
    for key,selected in (('gpu_required',any(n['sku'] in ('gpu','gpu-cluster') for n in nodes)),
                         ('container_workloads',bool(result.get('guest_clusters')))):
        if selected and assumptions.get('default:'+key,{}).get('value') is False and facts.get(key) is False:
            facts.pop(key);assumptions.pop('default:'+key,None)
    result['assumptions']=sorted(assumptions.values(),key=lambda item:item['id'])
    return result
