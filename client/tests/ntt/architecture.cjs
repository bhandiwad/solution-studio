const {test}=require('node:test'),assert=require('node:assert/strict'),fs=require('fs'),path=require('path'),Module=require('module'),ts=require('typescript');
const file=path.resolve(__dirname,'../../src/app/ntt/architecture.ts');
const compiled=ts.transpileModule(fs.readFileSync(file,'utf8'),{compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2022}}).outputText;
const mod=new Module(file);mod._compile(compiled,file);const {arrangeFlow,removeComponents}=mod.exports;
const s={nodes:[{id:'app',zone:'Primary',architecture_role:'app',position:{x:0,y:0}},{id:'db',zone:'Primary',architecture_role:'database',position:{x:0,y:0}},{id:'dr-app',zone:'Recovery',architecture_role:'app',recovery_of:'app',position:{x:0,y:0}}],edges:[{id:'sql',source:'app',target:'db'},{id:'rep',source:'app',target:'dr-app'}],recovery_plan:{app:{decision:'include',mode:'warm',note:'confirmed scope'}}};
test('flow layout preserves inventory across both sites',()=>{const result=arrangeFlow(s);assert.equal(result.nodes.length,3);assert.ok(result.nodes.find(n=>n.id==='app').position.x<result.nodes.find(n=>n.id==='db').position.x);assert.equal(s.nodes[0].position.x,0)});
test('removing a primary service removes only its recovery counterpart and edges',()=>{const result=removeComponents(s,['app']);assert.deepEqual(result.nodes.map(n=>n.id),['db']);assert.deepEqual(result.edges,[]);assert.deepEqual(result.recovery_plan,{});assert.equal(s.nodes.length,3)});
test('removing recovery records an exclusion and preserves primary inventory',()=>{const result=removeComponents(s,['dr-app']);assert.deepEqual(result.nodes.map(n=>n.id),['app','db']);assert.equal(result.recovery_plan.app.decision,'exclude');assert.equal(result.recovery_plan.app.note,'');assert.equal(result.edges[0].id,'sql')});

const {architectureView,capacitySummary,isPlatformComponent}=mod.exports;
function importedEstate(){
 const flavors=[['NTT-VM-C2x4',13],['NTT-VM-C4x8',10],['vm-s',8],['NTT-VM-C8x16',8],['vm-l',3]];
 const catalog=flavors.map(([id])=>({id,category:'Compute',family:'compute_vm',price:null}));
 const workloads=[],nodes=[],edges=[],management={version:4,target:'openshift_virtualization',nodes:{}};
 for(const [sku,count] of flavors)for(let i=0;i<count;i++){
  const id='intake-'+(workloads.length+1);workloads.push({name:id});nodes.push({id,sku,label:id,quantity:1,zone:'Primary',architecture_role:'app',position:{x:0,y:workloads.length*200}});
 }
 for(const [sku,role] of [['internet','internet'],['firewall','firewall'],['lb','load_balancer']])nodes.push({id:sku,sku,label:sku,quantity:1,zone:'Primary',position:{x:0,y:0}});
 edges.push({id:'internet-fw',source:'internet',target:'firewall',label:'Traffic',kind:'traffic'},{id:'fw-lb',source:'firewall',target:'lb',label:'Private ingress',kind:'traffic'});
 for(const n of nodes.filter(n=>n.id.startsWith('intake-')))edges.push({id:'route-'+n.id,source:'lb',target:n.id,label:'Application route',kind:'traffic'});
 for(const [role,count] of [['control_plane',3],['infra',3],['worker',4],['api_load_balancer',1],['ingress_load_balancer',1],['dns',1],['certificates',1],['bastion',1],['monitoring',1],['logging',1],['backup',1],['openshift_subscription',1]])for(let i=0;i<count;i++){
  const id='platform-'+role+'-'+i;nodes.push({id,sku:'custom',label:id,quantity:1,zone:'Primary',architecture_role:'other',position:{x:1800,y:0}});management.nodes[id]={role,generated:true};
 }
 return {solution:{name:'Imported workloads',nodes,edges,workloads,facts:{vm_count:42},management},catalog};
}
test('42 imported VMs across source SKU families are all counted; platform hosts are excluded',()=>{
 const {solution,catalog}=importedEstate();const result=capacitySummary(solution,catalog);
 assert.deepEqual(result,{requested:42,mapped:42,imported:42,unresolved:0,missing:0});
 assert.ok(solution.nodes.filter(n=>n.sku==='custom').length>0);
});
test('unknown intake sizing stays visible rather than being called unallocated or mapped',()=>{
 const {solution,catalog}=importedEstate();solution.nodes[0].sku='custom';solution.nodes[0].requirement_kind='vm_capacity';
 assert.deepEqual(capacitySummary(solution,catalog),{requested:42,mapped:41,imported:42,unresolved:1,missing:0});
 solution.nodes=solution.nodes.filter(n=>n.id!=='intake-2');assert.equal(capacitySummary(solution,catalog).missing,1);
});
test('application overview is compact, preserves every workload, and maintains traffic order',()=>{
 const {solution,catalog}=importedEstate(),before=structuredClone(solution),view=architectureView(solution,catalog,'application');
 assert.equal(view.groups.length,4);assert.equal(view.componentCount,45);
 const workloads=view.groups.find(g=>g.label==='Application workloads');assert.equal(workloads.members.length,42);
 assert.ok(view.groups.find(g=>g.label==='Internet').position.x<view.groups.find(g=>g.label==='Firewall & perimeter').position.x);
 assert.equal(view.links.length,3);assert.equal(view.links.find(l=>l.target===workloads.id).members.length,42);
 assert.ok(Math.max(...view.groups.map(g=>g.position.y))<500);assert.deepEqual(solution,before);
});
test('application and platform views together cover exactly the source graph; grouping invents no edges',()=>{
 const {solution,catalog}=importedEstate();const app=architectureView(solution,catalog,'application'),platform=architectureView(solution,catalog,'platform');
 const covered=[...app.groups,...platform.groups].flatMap(g=>g.members.map(n=>n.id));
 assert.equal(new Set(covered).size,solution.nodes.length);assert.equal(covered.length,solution.nodes.length);
 assert.equal(platform.groups.find(g=>g.label==='Control plane').members.length,3);
 assert.equal(platform.groups.find(g=>g.label==='Infrastructure nodes').members.length,3);
 assert.equal(platform.groups.find(g=>g.label==='Dedicated worker pools').members.length,4);
 const known=new Set(solution.edges.map(e=>e.id));for(const link of [...app.links,...platform.links])for(const edge of link.members)assert.ok(known.has(edge.id));
 const again=architectureView({...solution,nodes:[...solution.nodes].reverse()},catalog,'application');assert.deepEqual(app.groups.map(g=>g.id).sort(),again.groups.map(g=>g.id).sort());
});
test('cloud workload metadata does not misclassify application VMs as management',()=>{
 const {solution,catalog}=importedEstate();solution.management.nodes['intake-1']={role:'app',generated:false,parent:'app-subnet'};
 assert.equal(isPlatformComponent(solution,solution.nodes[0]),false);assert.equal(capacitySummary(solution,catalog).mapped,42);
});
test('recovery and edge components remain accessible; all-site view carries real replication',()=>{
 const {solution,catalog}=importedEstate();solution.nodes.push({...solution.nodes[0],id:'dr-vm',zone:'Recovery',recovery_of:'intake-1'});
 solution.nodes.push({...solution.nodes[1],id:'edge-vm',zone:'Edge'});
 solution.edges.push({id:'repl',source:'intake-1',target:'dr-vm',label:'Replication',kind:'replication'});
 const recovery=architectureView(solution,catalog,'application','Recovery','all');assert.equal(recovery.componentCount,1);
 const all=architectureView(solution,catalog,'application','All','all');assert.equal(all.componentCount,47);
 assert.ok(all.links.some(link=>link.members.some(e=>e.id==='repl')));
 assert.ok(all.groups.find(g=>g.site==='Recovery').position.y>all.groups.find(g=>g.site==='Primary').position.y);
 assert.equal(architectureView(solution,catalog,'application','Edge').componentCount,1);
});
test('security zones and platform groups cannot overlap in dense columns',()=>{
 const {solution,catalog}=importedEstate();solution.nodes[0].security_zone='partner_dmz';solution.nodes[1].security_zone='application';solution.nodes[2].security_zone='database';
 for(const scope of ['application','platform']){
  const view=architectureView(solution,catalog,scope);
  for(const a of view.groups)for(const b of view.groups)if(a.id!==b.id&&a.position.x===b.position.x)assert.ok(Math.abs(a.position.y-b.position.y)>=220);
 }
});
test('managed service ownership is named explicitly and retains real workload dependency edges',()=>{
 const {solution,catalog}=importedEstate();
 for(const [id,sku] of [['managed-os','managed-24'],['managed-network','managed-network'],['managed-platform','managed-platform'],['managed-extra','NTT-MS-DB']]){
  solution.nodes.push({id,sku,label:id,quantity:42,zone:'Primary',architecture_role:'other',position:{x:0,y:0}});
 }
 catalog.push({id:'NTT-MS-DB',category:'Managed Services',family:'managed_service',price:null});
 solution.edges.push({id:'operations',source:'intake-1',target:'managed-os',label:'NTT-managed operating system',kind:'dependency'});
 const view=architectureView(solution,catalog,'application');
 const group=view.groups.find(g=>g.label==='NTT-managed operations');
 assert.equal(group.members.length,4);assert.equal(group.site,'Primary');
 assert.ok(view.links.some(link=>link.target===group.id&&link.members.some(edge=>edge.id==='operations')));
 assert.equal(capacitySummary(solution,catalog).mapped,42);
});

test('DPC application view retains vendor network and protection nodes without double counting management hosts',()=>{
 const {solution,catalog}=importedEstate();solution.management.profile='ntt_dpc';
 for(const [id,role] of [['internet','internet'],['firewall','firewall'],['lb','ingress_load_balancer']])solution.management.nodes[id]={role,generated:true};
 const app=architectureView(solution,catalog,'application');const ids=new Set(app.groups.flatMap(g=>g.members.map(n=>n.id)));
 for(const id of ['internet','firewall','lb'])assert.ok(ids.has(id));
 assert.equal(capacitySummary(solution,catalog).mapped,42);
});

const {architectureCoverage,workloadContext,sourceNetworkLabel,sourceStorageInventory,sourceLicenseInventory}=mod.exports;
function labeledEstate(){
 const estate=importedEstate();
 const names=[...Array(4).fill('VLAN100-Web'),...Array(15).fill('VLAN110-App'),...Array(3).fill('VLAN120-DB'),...Array(6).fill('VLAN10-Mgmt'),...Array(8).fill('VLAN210-Test'),...Array(4).fill('VLAN200-Dev'),...Array(2).fill('VLAN10-Mgmt')];
 estate.solution.workloads.forEach((workload,index)=>Object.assign(workload,{
  environment:index<28?'production':index<40?'nonproduction':'template',environment_label:index<28?'PRD':index<40?'DEV':'TPL',
  environment_source:'annotation',environment_status:'reported',cluster_label:index<28||index>=40?'Prod':'NonProd',source_folder:index<28?'/Production':index<40?'/Development':'/Templates',
  networks:[{name:names[index],nic_label:'Network adapter 1',vlan_id:names[index].match(/VLAN(\d+)/)[1],vlan_source:'network_name',vlan_status:'assumed',connected:true,source:'vNetwork'}],
  storage:[{datastore_id:'source-store-1',datastore_name:'Primary datastore',disk_label:'Hard disk 1',allocated_gib:100,source:'vDisk'}]
 }));
 return estate;
}
test('default overview exposes management and every VM, with 28 production, 12 non-production and 2 templates',()=>{
 const {solution,catalog}=labeledEstate(),before=structuredClone(solution),view=architectureView(solution,catalog,'overview');
 const contexts=Object.fromEntries(view.groups.filter(g=>g.context==='workloads').map(g=>[g.environment,g.members.length]));
 assert.deepEqual(contexts,{production:28,nonproduction:12,template:2});
 const management=view.groups.find(g=>g.context==='management'),workers=view.groups.find(g=>g.context==='foundation');
 assert.equal(management.label,'Management plane');assert.equal(workers.members.length,4);
 for(const role of ['dns','bastion','control_plane','infra','monitoring','logging','backup','openshift_subscription'])assert.ok(management.members.some(n=>solution.management.nodes[n.id].role===role));
 const ids=view.groups.flatMap(g=>g.members.map(n=>n.id));assert.equal(ids.length,solution.nodes.length);assert.equal(new Set(ids).size,solution.nodes.length);
 assert.deepEqual(solution,before);assert.equal(architectureCoverage(solution,catalog).sourceNetworks,6);
 assert.ok(Math.max(...view.groups.map(g=>g.position.y))<=460);
});
test('network view preserves NIC VLAN provenance and explicit VLANs take precedence over names',()=>{
 const {solution,catalog}=labeledEstate();
 Object.assign(solution.workloads[0].networks[0],{vlan_id:'999',vlan_source:'vlan_column',vlan_status:'reported'});
 const context=workloadContext(solution,solution.nodes[0]);
 assert.equal(context.networks[0].vlanId,'999');assert.equal(context.networks[0].vlanStatus,'reported');
 assert.equal(sourceNetworkLabel(context.networks[0]),'VLAN100-Web · VLAN 999');
 const derived=workloadContext(solution,solution.nodes[1]).networks[0];
 assert.equal(sourceNetworkLabel(derived),'VLAN 100 · Web');assert.equal(derived.vlanSource,'network_name');assert.equal(derived.vlanStatus,'assumed');
 const view=architectureView(solution,catalog,'networks');assert.ok(view.groups.some(g=>g.label==='VLAN100-Web · VLAN 999'));
 assert.ok(view.groups.some(g=>g.label==='VLAN 100 · Web'));
});
test('multi-NIC VMs appear once in an attachment-set group and source grouping invents no connections',()=>{
 const {solution,catalog}=labeledEstate();
 solution.workloads[0].networks.push({name:'Management',nic_label:'Network adapter 2',vlan_id:'10',vlan_source:'vlan_column',vlan_status:'reported',connected:false,source:'vNetwork'});
 const view=architectureView(solution,catalog,'networks'),ids=view.groups.flatMap(g=>g.members.map(n=>n.id));
 assert.equal(ids.length,42);assert.equal(new Set(ids).size,42);
 const multihomed=view.groups.find(g=>g.members.some(n=>n.id==='intake-1'));
 assert.equal(multihomed.members.length,1);assert.equal(multihomed.networks.length,2);assert.match(multihomed.summary,/multi-NIC/);
 assert.equal(view.links.length,0);assert.equal(solution.edges.length,44);
 assert.equal(workloadContext(solution,solution.nodes[0]).networks[1].connected,false);
});
test('network and environment grouping retain site boundaries and recovery source metadata',()=>{
 const {solution,catalog}=labeledEstate();solution.nodes.push({...solution.nodes[0],id:'recovery-app',zone:'Recovery',recovery_of:'intake-1'});
 solution.edges.push({id:'real-replication',source:'intake-1',target:'recovery-app',label:'Replication',kind:'replication'});
 const view=architectureView(solution,catalog,'networks','All','all');
 assert.equal(view.componentCount,43);assert.equal(view.groups.find(g=>g.site==='Recovery').environment,'production');
 assert.equal(view.groups.find(g=>g.site==='Recovery').members.length,1);assert.equal(view.links.length,1);
 assert.equal(view.links[0].members[0].id,'real-replication');
 assert.equal(workloadContext(solution,solution.nodes.at(-1)).networks[0].vlanId,'100');
});
test('missing import metadata remains unclassified, and templates in a Prod cluster are not reclassified',()=>{
 const {solution,catalog}=labeledEstate();delete solution.workloads[0].environment;solution.workloads[0].networks=[];
 const context=workloadContext(solution,solution.nodes[0]);assert.equal(context.environment,'unknown');assert.deepEqual(context.networks,[]);
 const view=architectureView(solution,catalog,'overview');assert.equal(view.groups.find(g=>g.environment==='unknown').members.length,1);
 const templates=view.groups.find(g=>g.environment==='template');assert.equal(templates.members.length,2);
 assert.equal(workloadContext(solution,templates.members[0]).clusterLabel,'Prod');
 assert.ok(architectureView(solution,catalog,'networks').groups.some(g=>g.label==='Network not reported'));
});
test('overview relationships retain actual management edges and layout is stable across node ordering',()=>{
 const {solution,catalog}=labeledEstate();solution.edges.push({id:'actual-management',source:'platform-dns-0',target:'platform-worker-0',label:'Name resolution',kind:'dependency'});
 for(const scope of ['overview','networks']){
  const view=architectureView(solution,catalog,scope),reordered=architectureView({...solution,nodes:[...solution.nodes].reverse()},catalog,scope);
  const layout=v=>Object.fromEntries(v.groups.map(g=>[g.id,{position:g.position,members:g.members.map(n=>n.id)}]));
  assert.deepEqual(layout(view),layout(reordered));
  const originalIds=new Set(solution.edges.map(e=>e.id));for(const link of view.links)for(const edge of link.members)assert.ok(originalIds.has(edge.id));
  if(scope==='overview')assert.ok(view.links.some(link=>link.members.some(e=>e.id==='actual-management')));
 }
});
test('source storage capacity is counted once per datastore and never summed from VM allocations',()=>{
 const {solution}=labeledEstate();
 const first={id:'store-1',name:'Primary datastore',site:'Mumbai',capacity_gib:1000,provisioned_gib:800,used_gib:450,free_gib:550};
 solution.intake={storage_inventory:{datastores:[first,{...first},{id:'store-2',name:'Secondary datastore',site:'Mumbai',capacity_gib:2000,provisioned_gib:500,used_gib:300,free_gib:1700}]}};
 const storage=sourceStorageInventory(solution);
 assert.equal(storage.datastores.length,2);assert.equal(storage.capacityGib,3000);assert.equal(storage.provisionedGib,1300);assert.equal(storage.usedGib,750);
 assert.equal(workloadContext(solution,solution.nodes[0]).storage[0].allocatedGib,100);
 assert.notEqual(storage.provisionedGib,solution.workloads.reduce((total,w)=>total+w.storage[0].allocated_gib,0));
 solution.intake.storage_inventory.datastores[2].used_gib=null;assert.equal(sourceStorageInventory(solution).usedGib,null);
});
test('source licensing uses reported metrics without exposing keys or inferring physical cores',()=>{
 const {solution}=labeledEstate();solution.migration={source_estate:{license_inventory:{source_product:'unknown',licenses:[{name:'vSphere Enterprise Plus',metric:'CPU',total:10,used:8,expiry:'Never',license_key:'not-for-ui'},{name:'vCenter Standard',metric:'Instance',total:1,used:0}]}}};
 const inventory=sourceLicenseInventory(solution);assert.equal(inventory.sourceProduct,'unknown');assert.equal(inventory.licenses[0].metric,'CPU');assert.equal(inventory.licenses[1].used,0);
 assert.equal(JSON.stringify(inventory).includes('not-for-ui'),false);assert.equal(JSON.stringify(inventory).includes('physical_cores'),false);
});
