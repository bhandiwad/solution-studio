"""Versioned solution blueprints compiled through the existing design contract."""
from copy import deepcopy
from .catalog import BY_ID, PRICEBOOK
from .defaults import node, apply as managed_defaults
from .domain import validate, price
from .topology import plan

VERSION=2
BLUEPRINTS=[
 dict(id='managed-vms',name='Managed VMs & Backup',category='Compute',description='A straightforward managed VM environment with backup. No database or DR.',mode='shared',vms=10,storage=1,flow=['Internet','Firewall / LB','10 VMs','Storage + backup'],includes=['Medium VMs','Block storage','Backup','NTT OS management'],excludes=['Database','DR'],questions=['OS mix','Backup retention','Connectivity']),
 dict(id='business-app',name='Business Application with Database',category='Applications',description='Separate application and database zones for an enterprise application.',mode='shared',vms=6,storage=2,flow=['Ingress','6 app VMs','PostgreSQL','Backup'],includes=['Application VMs','PostgreSQL service','Storage','Backup'],excludes=['DR'],questions=['Database topology and compute','Availability target','Backup retention']),
 dict(id='commerce',name='E-commerce & Digital Channels',category='Applications',description='Protected web ingress, application capacity, database, objects and cache.',mode='shared',vms=12,storage=4,flow=['WAF / LB','12 app VMs','Database + cache','Object storage'],includes=['WAF','Application VMs','PostgreSQL service','Object storage','Redis request','Backup'],excludes=['DR'],questions=['Peak traffic','Cache sizing and offering','Availability and recovery']),
 dict(id='regulated',name='Regulated Application Platform',category='Applications',description='An isolated partner DMZ, private application zones, audit logging and recovery.',mode='hybrid',vms=10,storage=4,flow=['Dedicated firewall','Partner DMZ','App / DB','Recovery site'],includes=['Dedicated firewall request','Application VMs','PostgreSQL service','Audit logging','Proposed DR'],excludes=['Compliance certification'],questions=['Firewall model and capacity','Audit retention','Workload recovery objectives']),
 dict(id='private-cloud',name='Dedicated Private Cloud',category='Dedicated',description='Dedicated OpenShift Virtualization hosts with storage and platform operations.',mode='dedicated',vms=0,storage=10,flow=['Private network','Dedicated hosts','OpenShift Virtualization','Storage + backup'],includes=['3 provisional hosts','Platform operations','Storage','Backup'],excludes=['Application database','DR'],questions=['Host resilience and workload fit','Platform entitlement','Storage performance']),
 dict(id='gpu',name='GPU AI / Inference Environment',category='Dedicated',description='Dedicated H100 capacity with supporting storage, networking and managed operations.',mode='dedicated',vms=0,storage=2,flow=['Private access','2 H100 units','Block / object storage','Management'],includes=['H100 compute','Block and object storage','Backup','NTT management'],excludes=['Database','DR'],questions=['GPU configuration and availability','Software entitlement','Performance validation']),
 dict(id='add-dr',name='Add Disaster Recovery',category='Existing estate',description='Import the current estate and propose recovery for its application workloads.',mode='shared',vms=0,storage=0,flow=['Current estate','Workload scope','Recovery capacity','Failover plan'],includes=['Current inventory baseline','Standard recovery network','Proposed application recovery'],excludes=['Automatic RPO/RTO assurance'],questions=['Recovery location','Workload standby capacity','RPO / RTO']),
 dict(id='expand-estate',name='Expand or Optimise an Existing Estate',category='Existing estate',description='Add capacity or move application VMs to a reservation while preserving the current baseline.',mode='shared',vms=0,storage=0,flow=['Current inventory','Capacity changes','Reservation','Commercial delta'],includes=['Current inventory baseline','4 additional VMs','2 additional TB','12-month app reservation'],excludes=['Changes to live infrastructure'],questions=['Capacity additions','Reservation term','Implementation window']),
 dict(id='kubernetes',name='Managed Kubernetes on OVE VMs',category='Containers',description='Kubernetes control-plane and worker VMs hosted on OpenShift Virtualization.',mode='shared',vms=0,storage=2,flow=['OVE hosts','Control-plane VMs','Worker VMs','Kubernetes workloads'],includes=['3 control-plane VMs','3 worker VMs','Persistent storage','Backup','NTT Kubernetes operations'],excludes=['Application database','DR','Assumed Kubernetes subscription price'],questions=['Worker sizing and availability','Cluster entitlement and operations','Application deployment and protection']),
]


def catalog():return [dict(b,version=VERSION,source='cmdb' if b['category']=='Existing estate' else 'new') for b in BLUEPRINTS]


def build(ident,version,customer,name,parameters=None):
    spec=next((b for b in BLUEPRINTS if b['id']==ident),None)
    if not spec:raise ValueError('Choose a published solution template.')
    if type(version) is not int or version!=VERSION:raise ValueError('The template changed. Reopen its preview before creating the opportunity.')
    p=parameters or {}
    if not isinstance(p,dict) or set(p)-{'vm_count','vm_size','storage_tb','region','recovery_region','additional_vms','additional_tb','commitment','gpu_count','workers'}:raise ValueError('Unsupported template configuration.')
    def number(key,default,maximum=10000):
        value=p.get(key,default)
        if type(value) is not int or not 1<=value<=maximum:raise ValueError('Choose a valid whole number for '+key.replace('_',' ')+'.')
        return value
    region=p.get('region','Mumbai');recovery=p.get('recovery_region','Bengaluru')
    if region not in ('Mumbai','Chennai','Bengaluru') or recovery not in ('Mumbai','Chennai','Bengaluru'):raise ValueError('Choose a supported site.')
    size=p.get('vm_size','vm-m')
    if size not in ('vm-s','vm-m','vm-l','vm-xl'):raise ValueError('Choose a catalog VM size.')
    if spec['category']=='Existing estate':
        from .cmdb import import_solution
        s=import_solution(customer,name,spec['description'])
        if ident=='add-dr':
            if recovery==s['region']:raise ValueError('Choose a recovery site different from the primary site.')
            s['brief']='Add DR to the existing application estate.';s['recovery_region']=recovery
            s['answers']['dr_scope']='Propose recovery for all application workloads; confirm exclusions and standby capacity.'
            s=plan(s,include_recovery=True)
        else:
            additional=number('additional_vms',4);storage=number('additional_tb',2)
            commitment=p.get('commitment',12)
            if type(commitment) is not int or commitment not in (0,12,36):raise ValueError('Choose on demand, 12 or 36 months.')
            vm=next(n for n in s['nodes'] if n['sku'].startswith('vm-'))
            vm['quantity']+=additional;vm['commitment_months']=commitment
            next(n for n in s['nodes'] if n['sku']=='block')['quantity']+=storage
            s['facts']['vm_count']=vm['quantity']
            s['brief']=f"Add {additional} application VMs and {storage} TB storage to the existing estate. Use {commitment}-month application VM commitment; preserve existing database and platform."
            s['answers']['workload']=s['brief'];s=plan(s,include_recovery=False)
    else:
        s=dict(name=name,brief=spec['description'],mode=spec['mode'],region=region,term=36,discount=0,platform='openshift_virtualization',answers={'workload':spec['description'],'dr_scope':'No DR requested.'},facts={},evidence={},pricebook=PRICEBOOK,nodes=[],edges=[])
        def add(sku,quantity=1):
            n=node(sku,quantity);n['placement']='dedicated' if s['mode']=='dedicated' else 'shared';n['note']='Template planning configuration; validate sizing and entitlements.';s['nodes'].append(n);return n
        def gap(key,label,quantity,reason,role='other',placement=None):
            n=dict(id='blueprint-'+key,sku='custom',label=label,quantity=quantity,zone='Primary',placement=placement or ('dedicated' if s['mode']=='dedicated' else 'shared'),position={'x':0,'y':0},note=reason,architecture_role=role);s['nodes'].append(n)
        add('internet');add('firewall');add('lb')
        if spec['vms']:
            count=number('vm_count',spec['vms']);add(size,count);s['facts']['vm_count']=count
        storage=number('storage_tb',spec['storage']);add('block',storage);add('backup',storage)
        s['facts']['block_tb']=storage
        if ident in ('business-app','commerce','regulated'):
            add('db');gap('db-compute','PostgreSQL compute capacity',1,'Database service price excludes compute. Confirm instance sizing and topology.','service_host')
        if ident=='commerce':
            add('waf');add('object',10);gap('redis','Redis cache',1,'Offering or VM-hosted alternative, capacity, licence and operations require Product and Delivery review.','messaging')
        if ident=='regulated':
            s['nodes']=[n for n in s['nodes'] if n['sku']!='firewall']
            gap('firewall','Dedicated firewall · HA pair',1,'Select vendor/model, throughput, entitlement and approved pricing.','firewall','dedicated')
            gap('dmz','Partner API DMZ',1,'Isolated ingress network: confirm segmentation and network offering.','dmz')
            gap('logging','Security monitoring and audit retention',1,'Map NTT-SEC-SIEM-GB and confirm ingestion, retention, operations and price.','logging');s['answers']['dr_scope']='All application workloads proposed for recovery; confirm standby capacity.'
            if recovery==region:raise ValueError('Choose different primary and recovery sites.')
            s['recovery_region']=recovery
        if ident=='private-cloud':add('host',3);add('managed-platform')
        if ident=='gpu':add('gpu',number('gpu_count',2,16));add('object',5)
        if ident=='kubernetes':
            workers=number('workers',3,100)
            control_ids=[];worker_ids=[]
            for i in range(3):
                n=add('vm-m');n.update(id=f'k8s-control-{i+1}',label=f'Kubernetes control-plane VM {i+1}',architecture_role='app')
                control_ids.append(n['id'])
            for i in range(workers):
                n=add('vm-l');n.update(id=f'k8s-worker-{i+1}',label=f'Kubernetes worker VM {i+1}',architecture_role='app')
                worker_ids.append(n['id'])
            s['facts']['vm_count']=workers+3
            s['guest_clusters']=[{'id':'kubernetes-1','name':'Managed Kubernetes','distribution':'kubernetes','control_plane_ids':control_ids,'worker_ids':worker_ids}]
            gap('operations','NTT-managed Kubernetes operations',1,'Kubernetes runs inside OVE guest VMs. Confirm distribution, support and operating scope.')
        elif ident in ('private-cloud','gpu'):
            gap('platform','OpenShift platform entitlement',1,'Confirm dedicated OpenShift entitlement and approved catalog mapping.')
        s=managed_defaults(s);s=plan(s,include_recovery=ident=='regulated')
    s['answers']['workload']=s['brief']
    s['brief']=(s['brief']+f" Starting point: {spec['name']} v{VERSION}. Quantities are planning assumptions, subject to review.")[:4000]
    s=validate(s)
    return s
