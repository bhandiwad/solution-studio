import type {Deal,Solution} from './types';

export type GuidedChoice={id:string;label:string;detail:string;request:string};
export type GuidedGroup={id:string;title:string;choices:GuidedChoice[]};
export type GuidedSelection=Record<string,string>;

export function inventorySummary(solution:Solution){
 const workloads=solution.workloads||[];
 const total=(field:string)=>workloads.reduce((sum,row)=>sum+(typeof row[field]==='number'?row[field] as number:0),0);
 const issues=Array.isArray(solution.intake?.issues)?solution.intake.issues:[];
 const plan=solution.intake?.storage_plan as Record<string,unknown>|undefined;
 return {count:workloads.length,vcpu:total('vcpu'),ram:total('ram_gib'),disk:total('disk_gib'),planningTb:typeof plan?.planning_tb==='number'?plan.planning_tb:null,poweredOff:workloads.filter(row=>/^(poweredoff|off)$/i.test(String(row.power_state||'').replace(/\s/g,''))).length,issues:issues.length,missingFields:workloads.filter(row=>['vcpu','ram_gib','disk_gib','guest_os','site'].some(field=>row[field]==null)).length};
}

export function guidedChoices(solution:Solution,discussed:string[]=[]):GuidedGroup[]{
 const summary=inventorySummary(solution),groups:GuidedGroup[]=[];
 const imported=summary.count>0,scope=imported?`all ${summary.count} imported workloads`:'the application workloads';
 const hasBackup=solution.nodes.some(node=>node.sku==='backup'||node.architecture_role==='backup');
 const pendingProducts=solution.nodes.filter(node=>node.sku==='custom').length;
 if(imported)groups.push({id:'inventory_scope',title:'Imported workload scope',choices:[
  {id:'keep_inventory',label:`Keep all ${summary.count} workloads`,detail:summary.poweredOff?`Includes ${summary.poweredOff} powered-off workloads until you choose otherwise.`:'Preserve every workload and its individual allocation.',request:`Retain all ${summary.count} imported workloads with their individual allocations, including powered-off workloads. Review dependencies without replacing the inventory with an aggregate VM count.`},
  summary.poweredOff?{id:'review_powered_off',label:`Review ${summary.poweredOff} powered-off workloads`,detail:'Identify candidates for exclusion; keep them until explicitly reviewed.',request:`Review the ${summary.poweredOff} powered-off imported workloads for possible exclusion. Show their names and impact, but retain all ${summary.count} workloads until an explicit scope change is reviewed.`}:{id:'review_sizing',label:'Assess sizing evidence',detail:'Compare allocated capacity with evidence needed for rightsizing.',request:'Assess the imported allocations and identify measured CPU, memory and disk evidence needed for rightsizing. Preserve each imported workload and do not infer utilization.'}
 ]});
 if(imported||solution.nodes.some(node=>node.sku==='block'))groups.push({id:'storage',title:'Storage performance',choices:[
  {id:'storage_inventory',label:summary.planningTb?`Review ${summary.planningTb} TB storage plan`:imported?'Plan from imported disks':'Review storage capacity',detail:imported?`${summary.disk.toLocaleString()} GiB allocated; confirm headroom and protection separately.`:'Keep capacity separate from backup and replication.',request:`Review a storage plan based on ${imported?summary.disk+' GiB of imported disk allocations':'the supplied capacity'}. State assumptions; do not treat allocations as used space or add an unconfirmed reduction ratio.`},
  {id:'storage_iops',label:'Review IOPS and latency',detail:'Identify performance tiers and measurements still needed.',request:'Review storage IOPS, latency and throughput requirements by application tier. Preserve capacity and identify measurements needed before choosing performance SKUs.'}
 ]});
 if((imported||hasBackup)&&!solution.answers.backup_scope)groups.push({id:'backup',title:'Backup coverage',choices:[
  {id:'backup_all',label:'Protect all workloads',detail:'Coverage proposal; retention and recoverability remain to be confirmed.',request:`Propose backup for ${scope}. Keep retention and change rate unknown until confirmed; include repository, protection licences and operations dependencies.`},
  {id:'backup_exceptions',label:'Review backup exceptions',detail:'Identify workloads that may need a different policy.',request:`Review backup policy groups and possible exceptions for ${scope}. Keep existing protection until exclusions are explicitly reviewed.`}
 ]});
 if(solution.answers.backup_scope&&!solution.answers.retention)groups.push({id:'backup_retention',title:'Backup retention',choices:[7,30,90].map(days=>({id:`retention_${days}`,label:`Keep backups for ${days} days`,detail:'Propose the policy; calculate capacity once change rate and copy count are known.',request:`Propose ${days}-day backup retention for the confirmed protection scope. Preserve all workloads. Keep daily change rate, copy count and measured reduction unknown unless supplied; explain the repository sizing impact.`}))});
 if(solution.answers.backup_scope)groups.push({id:'backup_resilience',title:'Backup recoverability',choices:[
  {id:'backup_immutable',label:'Review immutable backup',detail:'Assess a protected copy and retention requirements.',request:'Review an immutable backup copy for the confirmed workload scope. Identify required storage, retention lock, licence and managed-service dependencies; keep unconfirmed quantities and retention policies explicit.'},
  {id:'backup_restore',label:'Review restore testing',detail:'Check application-aware recovery and restore evidence.',request:'Review restore testing and application-aware backup requirements for the imported workloads. Distinguish guest OS inventory from verified database/application discovery; do not infer SQL or other software licences from VM names.'}
 ]});
 if(!solution.answers.dr_scope)groups.push({id:'recovery',title:'Disaster recovery',choices:[
  {id:'dr_all',label:'Plan DR for all workloads',detail:'Include standard network services; compare application recovery needs.',request:`Propose disaster recovery for ${scope}, with standard network, firewall and load balancing dependencies. Keep RPO, RTO and application standby capacity unconfirmed unless already supplied.`},
  {id:'dr_none',label:'No DR in this scope',detail:'Propose excluding recovery infrastructure while retaining backup.',request:'Propose no disaster recovery in this scope. Retain backup and show any recovery components proposed for removal.'}
 ]});
 if(!solution.answers.network)groups.push({id:'network',title:'Application exposure',choices:[
  {id:'network_private',label:'Private access only',detail:'Review private connectivity, segmentation and administrative access.',request:`Propose private application access for ${scope}. Review connectivity, app/data/management segmentation, DNS and security dependencies; do not remove administrative access.`},
  {id:'network_public',label:'Selected internet-facing apps',detail:'Identify public entry points and the protected application path.',request:`Review which applications among ${scope} need internet-facing access. Propose edge security and load-balancing dependencies while keeping databases private; do not expose all workloads.`}
 ]});
 if(imported)groups.push({id:'guest_licensing',title:'Guest support and licences',choices:[{id:'review_guest_support',label:'Review OS and licence evidence',detail:'Check support, ownership and entitlement without assuming approval.',request:'Review every imported guest OS, target-platform support and licence dependencies. Identify Windows, RHEL and other commercial entitlements that Product must confirm; do not assert licence compliance.'}]});
 if(pendingProducts)groups.push({id:'catalog',title:'Catalog gaps',choices:[{id:'review_catalog',label:`Review ${pendingProducts} unmapped components`,detail:'Separate missing mappings, dependencies and approved pricing.',request:'Review the current unmapped components and missing dependencies. Explain what Product must map or price, preserving existing workloads and without inventing SKUs or commercial approval.'}]});
 if(groups.reduce((count,group)=>count+group.choices.length,0)<5)groups.push({id:'design_review',title:'Explore the current design',choices:[
  {id:'review_dependencies',label:'Review application dependencies',detail:'Inspect the current traffic and data path.',request:'Review application, data, storage and network dependencies in the current design. Identify missing connections and services without changing workload quantities.'},
  {id:'review_operations',label:'Review managed services',detail:'Clarify infrastructure, OS and application operating boundaries.',request:'Review NTT-managed infrastructure and OS operations against the current scope. Identify application or specialist services needing an explicit service boundary.'},
  {id:'review_rollout',label:'Review deployment order',detail:'Sequence the current components and dependencies.',request:'Review the deployment sequence for the current design and identify dependency ordering, evidence and acceptance tasks. Do not invent a go-live date.'},
  {id:'review_alternatives',label:'Compare design alternatives',detail:'Identify trade-offs while preserving confirmed requirements.',request:'Identify design alternatives that preserve confirmed requirements. Explain capacity, resilience and operational trade-offs without promising savings or changing prices.'},
  {id:'review_commercials',label:'Review commercial readiness',detail:'Identify unpriced services and approvals needed for a quote.',request:'Review price completeness and the remaining Product, delivery and commercial dependencies for this design. Do not infer prices, discounts or approvals.'}
 ]});
 const seen=new Set(discussed);
 return groups.map(group=>({...group,choices:group.choices.filter(choice=>!seen.has(choice.id))})).filter(group=>group.choices.length);
}

export function discussedChoices(events:Deal['events']=[]):string[]{
 const result=new Set<string>();
 for(const event of events){
  if(event.action==='intake_apply')break;
  if(event.action!=='conversation')continue;
  for(const choice of Object.values(event.detail.guided_choices||{})){
   // Scope decisions remain driven by saved/proposed answers; discussion is not approval.
   if(!['backup_all','dr_all','dr_none','network_private'].includes(choice)&&!choice.startsWith('retention_'))result.add(choice);
  }
 }
 return [...result];
}

export function toggleGuidedChoice(selection:GuidedSelection,group:string,id:string):GuidedSelection{
 const next={...selection};if(next[group]===id)delete next[group];else next[group]=id;return next;
}
export function guidedRequest(groups:GuidedGroup[],selection:GuidedSelection,draft:string):string{
 const requests=groups.flatMap(group=>group.choices.filter(choice=>selection[group.id]===choice.id).map(choice=>choice.request));
 return [...requests,draft.trim()].filter(Boolean).join('\n\n');
}
