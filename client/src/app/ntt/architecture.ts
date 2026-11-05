import type {Solution,Component,Item,Connection} from './types';

export type ArchitectureScope='overview'|'application'|'platform'|'networks';
export type SourceNetwork={name:string;nicLabel:string;vlanId:string|null;vlanHint:string|null;vlanSource:string;vlanStatus:string;connected:boolean|null;source:string};
export type SourceDisk={datastoreId:string;datastoreName:string;diskLabel:string;allocatedGib:number|null;source:string};
export type WorkloadContext={imported:boolean;environment:string;environmentLabel:string;environmentStatus:string;environmentSource:string;clusterLabel:string;sourceFolder:string;networks:SourceNetwork[];storage:SourceDisk[]};
export type ArchitectureGroup={id:string;label:string;site:string;category:string;members:Component[];position:{x:number;y:number};summary?:string;context?:'management'|'foundation'|'workloads'|'source_network';environment?:string;networks?:SourceNetwork[]};
export type ArchitectureLink={id:string;source:string;target:string;label:string;kind:Connection['kind'];members:Connection[]};
const platformRoles=new Set(['control_plane','infra','worker','management_host','openshift_subscription','ove_subscription','acm_subscription','aap_subscription','windows_entitlement','rhel_entitlement','oracle_entitlement']);
export function isPlatformComponent(solution:Solution,node:Component){
 const meta=solution.management?.nodes[node.id];
 if(solution.management?.profile==='ntt_dpc'&&['internet','firewall','ingress_load_balancer','pure_storage','backup','portworx','guest_allocation','kubernetes_guest','volume_allocation','backup_allocation','kubernetes_cluster'].includes(meta?.role||''))return false;
 return Boolean(meta?.generated||platformRoles.has(meta?.role||''));
}
export function isVmItem(item:Item|undefined){return !!item&&(item.family==='compute_vm'||['vm-s','vm-m','vm-l','vm-xl'].includes(item.id));}
export function capacitySummary(solution:Solution,catalog:Item[]){
 const byId=new Map(catalog.map(i=>[i.id,i]));
 const primary=solution.nodes.filter(n=>n.zone==='Primary'&&!isPlatformComponent(solution,n));
 const mapped=primary.filter(n=>isVmItem(byId.get(n.sku))).reduce((sum,n)=>sum+n.quantity,0);
 const imported=solution.workloads?.length||0;
 const requested=Math.max(Number(solution.facts?.vm_count)||0,imported);
 const unresolved=primary.filter(n=>n.sku==='custom'&&(n.requirement_kind==='vm_capacity'||n.id.startsWith('intake-'))).reduce((sum,n)=>sum+n.quantity,0);
 return {requested,mapped,imported,unresolved,missing:Math.max(0,requested-mapped-unresolved)};
}
const applicationRoles:Record<string,[string,string,number,number]>={
 internet:['Internet','Network',0,0],firewall:['Firewall & perimeter','Security',1,0],dmz:['Partner / ingress DMZ','Network',2,1],
 load_balancer:['Application load balancing','Network',2,0],app:['Application workloads','Compute',3,0],database:['Databases','Database',4,0],
 messaging:['Messaging & cache','Database',4,1],service_host:['Hosted services','Compute',3,1],storage:['Storage','Storage',3,2],
 backup:['Backup & protection','Protection',1,2],replication:['Recovery services','Protection',2,2],logging:['Audit logging','Security',0,2],managed_services:['NTT-managed operations','Services',4,2],other:['Application services','Services',4,2],
};
const platformGroups:Record<string,[string,string,number,number]>={
 account:['Account boundary','Network',0,0],network:['Network boundary','Network',1,0],app_subnet:['Application subnet','Network',2,0],data_subnet:['Data subnet','Network',3,0],management_subnet:['Management subnet','Network',0,1],
 control_plane:['Control plane','Compute',1,0],infra:['Infrastructure nodes','Compute',2,0],worker:['Dedicated worker pools','Compute',3,0],management_host:['Dedicated management hosts','Compute',0,0],ove_subscription:['Platform subscriptions','Licenses',2,2],acm_subscription:['Platform subscriptions','Licenses',2,2],aap_subscription:['Guest automation','Licenses',3,2],image_deployment:['Image lifecycle','Services',1,2],operations:['NTT operations','Services',3,2],
 api_load_balancer:['API load balancer','Network',0,0],ingress_load_balancer:['Ingress load balancer','Network',0,1],registry:['Image lifecycle','Services',1,2],
 dns:['DNS & certificates','Network',1,1],certificates:['DNS & certificates','Network',1,1],bastion:['Administration & identity','Security',2,1],identity:['Administration & identity','Security',2,1],keys:['Administration & identity','Security',2,1],
 monitoring:['Monitoring & logging','Services',3,1],logging:['Monitoring & logging','Services',3,1],backup:['Platform backup','Protection',0,2],odf:['Shared platform storage','Storage',1,2],egress:['Controlled egress','Network',1,2],
 openshift_subscription:['Platform & guest entitlements','Licenses',2,2],windows_entitlement:['Platform & guest entitlements','Licenses',2,2],rhel_entitlement:['Platform & guest entitlements','Licenses',2,2],oracle_entitlement:['Platform & guest entitlements','Licenses',2,2],
};
function componentRole(node:Component,catalog:Map<string,Item>){
 const item=catalog.get(node.sku);
 if(item?.family==='managed_service'||item?.category==='Managed Services'||['managed-24','managed-platform','managed-network'].includes(node.sku))return 'managed_services';
 if(node.architecture_role&&applicationRoles[node.architecture_role])return node.architecture_role;
 const alias=({internet:'internet',firewall:'firewall',lb:'load_balancer',db:'database',backup:'backup'} as Record<string,string>)[node.sku];
 if(alias)return alias;
 if(isVmItem(item)||node.requirement_kind==='vm_capacity')return 'app';
 return ({Database:'database',Storage:'storage',Protection:'backup',Compute:'app'} as Record<string,string>)[item?.category||'']||'other';
}
const environmentLabels:Record<string,string>={production:'Production',nonproduction:'Non-production',template:'Templates',unknown:'Unclassified'};
const environmentOrder=['production','nonproduction','template','unknown'];
function text(value:unknown){return typeof value==='string'?value.trim():'';}
function numeric(value:unknown){return typeof value==='number'&&Number.isFinite(value)?value:null;}
/** Source labels are evidence about the imported estate, not target security boundaries. */
export function workloadContext(solution:Solution,node:Component):WorkloadContext{
 const id=node.recovery_of||node.id,index=/^intake-([1-9]\d*)$/.exec(id);
 const workload=solution.workloads?.find(w=>w.node_id===id)||(index?solution.workloads?.[Number(index[1])-1]:undefined);
 const environment=text(workload?.environment),normalized=environmentLabels[environment]?environment:'unknown';
 const networks:SourceNetwork[]=Array.isArray(workload?.networks)?workload.networks.flatMap(value=>{
  if(!value||typeof value!=='object')return [];
  const network=value as Record<string,unknown>,name=text(network.name);
  if(!name)return [];
  return [{name,nicLabel:text(network.nic_label),vlanId:network.vlan_id==null?null:String(network.vlan_id),vlanHint:network.vlan_hint==null?null:String(network.vlan_hint),vlanSource:text(network.vlan_source),vlanStatus:text(network.vlan_status),connected:typeof network.connected==='boolean'?network.connected:null,source:text(network.source)}];
 }):[];
 const storage:SourceDisk[]=Array.isArray(workload?.storage)?workload.storage.flatMap(value=>{
  if(!value||typeof value!=='object')return [];
  const disk=value as Record<string,unknown>,datastoreName=text(disk.datastore_name);
  return datastoreName?[{datastoreId:text(disk.datastore_id),datastoreName,diskLabel:text(disk.disk_label),allocatedGib:numeric(disk.allocated_gib),source:text(disk.source)}]:[];
 }):[];
 return {imported:!!workload,environment:normalized,environmentLabel:text(workload?.environment_label),environmentStatus:text(workload?.environment_status)||'unknown',environmentSource:text(workload?.environment_source),clusterLabel:text(workload?.cluster_label),sourceFolder:text(workload?.source_folder),networks,storage};
}
function networkIdentity(network:SourceNetwork){return JSON.stringify([network.name,network.vlanId]);}
function uniqueNetworks(networks:SourceNetwork[]){return [...new Map(networks.map(n=>[networkIdentity(n),n])).values()].sort((a,b)=>networkIdentity(a).localeCompare(networkIdentity(b)));}
export function sourceNetworkLabel(network:SourceNetwork){
 if(network.vlanId!==null){
  const match=/^vlan[\s_-]*(\d+)[\s_-]*(.*)/i.exec(network.name);
  return match?.[1]===network.vlanId?'VLAN '+network.vlanId+(match[2]?' · '+match[2]:''):network.name+' · VLAN '+network.vlanId;
 }
 if(network.vlanHint!==null){
  const suffix=network.name.replace(/^vlan[\s_-]*\d+[\s_-]*/i,'');
  return 'VLAN '+network.vlanHint+(suffix?' · '+suffix:'');
 }
 return network.name;
}
export function sourceStorageInventory(solution:Solution){
 const estate=solution.migration?.source_estate as unknown as Record<string,unknown>|undefined;
 const raw=(solution.intake?.storage_inventory||estate?.storage_inventory) as Record<string,unknown>|undefined;
 const unique=new Map<string,{id:string;name:string;site:string;capacityGib:number|null;provisionedGib:number|null;usedGib:number|null;freeGib:number|null}>();
 for(const value of Array.isArray(raw?.datastores)?raw.datastores:[]){
  if(!value||typeof value!=='object')continue;
  const entry=value as Record<string,unknown>,name=text(entry.name),site=text(entry.site),id=text(entry.id)||JSON.stringify([site,name]);
  if(name)unique.set(id,{id,name,site,capacityGib:numeric(entry.capacity_gib),provisionedGib:numeric(entry.provisioned_gib),usedGib:numeric(entry.used_gib),freeGib:numeric(entry.free_gib)});
 }
 const datastores=[...unique.values()].sort((a,b)=>a.name.localeCompare(b.name)||a.id.localeCompare(b.id));
 const sum=(key:'capacityGib'|'provisionedGib'|'usedGib'|'freeGib')=>datastores.length&&datastores.every(d=>d[key]!==null)?datastores.reduce((total,d)=>total+(d[key]||0),0):null;
 return {datastores,capacityGib:sum('capacityGib'),provisionedGib:sum('provisionedGib'),usedGib:sum('usedGib'),freeGib:sum('freeGib')};
}
export function sourceLicenseInventory(solution:Solution){
 const estate=solution.migration?.source_estate as unknown as Record<string,unknown>|undefined;
 const raw=(solution.intake?.license_inventory||estate?.license_inventory) as Record<string,unknown>|undefined;
 const licenses=Array.isArray(raw?.licenses)?raw.licenses.flatMap(value=>{
  if(!value||typeof value!=='object')return [];
  const entry=value as Record<string,unknown>,name=text(entry.name);
  return name?[{name,metric:text(entry.metric),total:numeric(entry.total),used:numeric(entry.used),expiry:text(entry.expiry)}]:[];
 }):[];
 return {sourceProduct:text(raw?.source_product),licenses};
}
export function architectureCoverage(solution:Solution,catalog:Item[],site='Primary'){
 const byId=new Map(catalog.map(i=>[i.id,i])),nodes=solution.nodes.filter(n=>site==='All'||n.zone===site);
 const workloads=nodes.filter(n=>!isPlatformComponent(solution,n)&&(isVmItem(byId.get(n.sku))||n.requirement_kind==='vm_capacity'||/^intake-\d+$/.test(n.recovery_of||n.id)));
 const contexts=workloads.map(n=>workloadContext(solution,n));
 return {components:nodes.length,workloads:workloads.reduce((count,n)=>count+n.quantity,0),platform:nodes.filter(n=>isPlatformComponent(solution,n)).length,sourceNetworks:uniqueNetworks(contexts.flatMap(c=>c.networks)).length,missingNetworks:contexts.filter(c=>!c.networks.length).length};
}
/** A presentation graph only: every group and arrow retains the original node/edge IDs. */
export function architectureView(solution:Solution,catalog:Item[],scope:ArchitectureScope,site='Primary',relationships='application'){
 const byId=new Map(catalog.map(i=>[i.id,i])),groups=new Map<string,ArchitectureGroup>(),membership=new Map<string,string>();
 const candidates=solution.nodes.filter(n=>{
  if(site!=='All'&&n.zone!==site)return false;
  if(scope==='overview')return true;
  if(scope==='networks')return !isPlatformComponent(solution,n)&&(isVmItem(byId.get(n.sku))||n.requirement_kind==='vm_capacity'||/^intake-\d+$/.test(n.recovery_of||n.id));
  return (scope==='platform')===isPlatformComponent(solution,n);
 });
 const sites=[...new Set(candidates.map(n=>n.zone))].sort((a,b)=>['Primary','Recovery','Edge'].indexOf(a)-['Primary','Recovery','Edge'].indexOf(b));
 for(const node of candidates){
  const platform=isPlatformComponent(solution,node),role=scope==='platform'?solution.management?.nodes[node.id]?.role||'other':componentRole(node,byId),context=workloadContext(solution,node);
  let config=scope==='platform'?(platformGroups[role]||['Other platform services','Services',3,2] as [string,string,number,number]):applicationRoles[role];
  let groupContext:ArchitectureGroup['context'],environment='',networks:SourceNetwork[]|undefined,identity='';
  if(scope==='overview'&&platform){
   const worker=solution.management?.nodes[node.id]?.role==='worker';
   config=worker?['Compute foundation','Compute',1,1]:['Management plane','Management',0,1];groupContext=worker?'foundation':'management';
  }else if((scope==='overview'||scope==='networks')&&(isVmItem(byId.get(node.sku))||node.requirement_kind==='vm_capacity'||context.imported)){
   environment=context.environment;networks=uniqueNetworks(context.networks);groupContext=scope==='networks'?'source_network':'workloads';
   if(scope==='networks'){
    identity=JSON.stringify(networks.map(networkIdentity));
    config=[networks.map(sourceNetworkLabel).join(' + ')||'Network not reported','Network',environmentOrder.indexOf(environment),0];
   }else config=[environment==='template'?'VM templates':environmentLabels[environment]+' workloads','Compute',3,environmentOrder.indexOf(environment)];
  }else if(scope==='overview'){
   const placement:Record<string,[number,number]>={storage:[4,1],backup:[2,1],replication:[2,2],managed_services:[0,2],other:[1,2],logging:[1,2]};
   if(placement[role])config=[config[0],config[1],...placement[role]];
  }
  const [name,category,col,row]=config;
  const security=(scope==='application'||(scope==='overview'&&!platform))?node.security_zone||'':'';
  const id=['view',scope,node.zone,name,security,environment,identity].map(encodeURIComponent).join(':');
  if(!groups.has(id)){
   const zoneLabel=security&&security!=='application'&&security!=='shared_services'?' · '+security.replaceAll('_',' '):'';
   groups.set(id,{id,label:name+zoneLabel,site:node.zone,category,members:[],position:{x:col*255,y:sites.indexOf(node.zone)*1000+row*230},context:groupContext,environment,networks});
  }
  groups.get(id)!.members.push(node);membership.set(node.id,id);
 }
 for(const group of groups.values()){
  group.members.sort((a,b)=>a.id.localeCompare(b.id,undefined,{numeric:true}));
  if(group.context==='workloads'||group.context==='source_network'){
   group.networks=uniqueNetworks(group.members.flatMap(n=>workloadContext(solution,n).networks));
   const count=group.members.reduce((total,n)=>total+n.quantity,0),networkCount=group.networks.length;
   group.summary=group.context==='source_network'?`${environmentLabels[group.environment||'unknown']} · ${count} VMs${networkCount>1?' · multi-NIC':''}`:`${count} VMs · ${networkCount?networkCount+' source network'+(networkCount===1?'':'s'):'source networks unknown'}`;
  }else if(group.context==='management')group.summary=[...new Set(group.members.map(n=>platformGroups[solution.management?.nodes[n.id]?.role||'']?.[0]||'Platform services'))].join(' · ');
  else if(group.context==='foundation')group.summary=group.members.reduce((total,n)=>total+n.quantity,0)+' worker hosts';
 }
 let siteOffset=0;
 for(const zone of sites){
  const members=[...groups.values()].filter(g=>g.site===zone);
  if(scope==='networks')members.sort((a,b)=>environmentOrder.indexOf(a.environment||'unknown')-environmentOrder.indexOf(b.environment||'unknown')||a.label.localeCompare(b.label,undefined,{numeric:true})||a.id.localeCompare(b.id)).forEach((g,i)=>{g.position={x:i%4*255,y:siteOffset+Math.floor(i/4)*230}});
  else for(const column of new Set(members.map(g=>g.position.x))){
    members.filter(g=>g.position.x===column).sort((a,b)=>a.position.y-b.position.y||a.id.localeCompare(b.id)).forEach((g,i)=>{g.position.y=siteOffset+i*230});
   }
  siteOffset=Math.max(siteOffset,...members.map(g=>g.position.y))+320;
 }
 const links=new Map<string,ArchitectureLink>();
 for(const edge of solution.edges){
  const source=membership.get(edge.source),target=membership.get(edge.target);
  if(!source||!target||source===target)continue;
  if(scope!=='platform'&&relationships==='application'&&['replication','backup','logging'].includes(edge.kind||''))continue;
  if(relationships==='protection'&&!['replication','backup'].includes(edge.kind||''))continue;
  const id=[source,target,edge.kind||'dependency'].join('|');
  if(!links.has(id))links.set(id,{id,source,target,kind:edge.kind,label:edge.label,members:[]});
  const link=links.get(id)!;link.members.push(edge);
  if(link.members.some(e=>e.label!==link.members[0].label))link.label=link.members.length+' connections';
 }
 return {groups:[...groups.values()],links:[...links.values()],componentCount:candidates.length};
}

const positions:Record<string,[number,number]>={internet:[0,0],firewall:[270,0],dmz:[270,280],load_balancer:[540,0],app:[810,0],database:[1080,0],messaging:[1080,280],service_host:[1080,560],storage:[810,560],logging:[270,560],backup:[0,280],replication:[0,560],other:[540,560]};
export function arrangeFlow(solution:Solution):Solution {
 const counts:Record<string,number>={};
 return {...solution,nodes:solution.nodes.map(n=>{const position=positions[n.architecture_role||''];if(!position)return n;const key=n.zone+':'+n.architecture_role,i=counts[key]||0;counts[key]=i+1;return {...n,position:{x:position[0],y:position[1]+i*210}}})};
}
export function removeComponents(solution:Solution,requested:string[]):Solution {
 const removed=new Set(requested),plan=solution.recovery_plan?{...solution.recovery_plan}:undefined;
 for(const n of solution.nodes){if(n.recovery_of&&removed.has(n.recovery_of))removed.add(n.id);if(removed.has(n.id)&&n.recovery_of&&plan?.[n.recovery_of])plan[n.recovery_of]={...plan[n.recovery_of],decision:'exclude',note:''};}
 if(plan)for(const id of removed)delete plan[id];
 return {...solution,...(solution.workload_inputs?{workload_inputs:Object.fromEntries(Object.entries(solution.workload_inputs).filter(([id])=>!removed.has(id)))}:{}),...(plan?{recovery_plan:plan}:{}),nodes:solution.nodes.filter(n=>!removed.has(n.id)),edges:solution.edges.filter(e=>!removed.has(e.source)&&!removed.has(e.target))};
}
