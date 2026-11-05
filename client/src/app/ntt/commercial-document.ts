import {includedCost,type Component,type Deal,type Item,type Solution} from './types';

export const commercialCategories=['Compute','Storage','Network','Security','Backup & DR','Database & Middleware','Platform & Licences','Managed Services','Professional Services','Other / Product Review'] as const;
export type CommercialCategory=typeof commercialCategories[number];
export function commercialCategory(item?:Item,node?:Component):CommercialCategory{
 const family=(item?.family||'').toLowerCase(),category=(item?.category||'').toLowerCase();
 if(family.startsWith('compute')||['compute','gpu'].includes(category))return 'Compute';
 if(family.startsWith('storage')||category==='storage')return 'Storage';
 if(['backup','dr'].includes(family)||['protection','backup','dr','backup & dr'].includes(category))return 'Backup & DR';
 if(family==='network'||category==='network')return 'Network';
 if(family==='security'||category==='security')return 'Security';
 if(family==='managed_service'||category==='managed services')return 'Managed Services';
 if(family==='professional_service'||['services','professional services'].includes(category))return 'Professional Services';
 if(['database','messaging','cache','analytics'].includes(family)||['database','messaging','analytics'].includes(category))return 'Database & Middleware';
 if(family.includes('licen')||family.startsWith('openshift')||['platform','licenses','licences'].includes(category))return 'Platform & Licences';
 const role=node?.architecture_role||node?.requirement_kind;
 if(['app','guest_allocation','kubernetes_guest','control_plane','infra','worker','management_host'].includes(role||''))return 'Compute';
 if(['storage','volume_allocation','pure_storage','portworx','odf'].includes(role||''))return 'Storage';
 if(['database','cache','messaging','service_host'].includes(role||''))return 'Database & Middleware';
 if(['firewall','waf','certificates','bastion','identity','keys'].includes(role||''))return 'Security';
 if(['backup','backup_allocation','dr','replication'].includes(role||''))return 'Backup & DR';
 if(['network','internet','dns','ingress_load_balancer','api_load_balancer','egress'].includes(role||''))return 'Network';
 return 'Other / Product Review';
}
export function commercialMoney(value:number|string|null|undefined,currency='INR'){
 if(value===null||value===undefined||value===''||!Number.isFinite(Number(value)))return 'Unpriced';
 return new Intl.NumberFormat(currency==='INR'?'en-IN':'en-US',{style:'currency',currency,minimumFractionDigits:2,maximumFractionDigits:2}).format(Number(value));
}
export function groupedBom(deal:Deal,solution:Solution,catalog:Item[],dirty=false){
 const items=new Map(catalog.map(item=>[item.id,item])),prices=new Map(deal.pricing.lines.map(line=>[line.node,line]));
 return commercialCategories.map(category=>{
  const rows=solution.nodes.filter(node=>commercialCategory(items.get(node.sku),node)===category).map(node=>{
   const item=items.get(node.sku),line=dirty?undefined:prices.get(node.id),included=includedCost(solution,node.id);
   return {node,item,line,included,total:included?0:line?.total??null,oneTime:line?.one_time??item?.one_time??false,status:included?'included':dirty?'pending':!line?'unpriced':item?.status==='estimated'?'estimated':'priced'};
  });
  const sum=(oneTime:boolean)=>rows.reduce((total,row)=>total+(!row.included&&row.oneTime===oneTime&&row.total!==null?Math.round(row.total*100):0),0)/100;
  return {category,rows,monthly:dirty?null:sum(false),setup:dirty?null:sum(true),unpriced:rows.filter(row=>row.status==='unpriced').length,included:rows.filter(row=>row.included).length};
 }).filter(group=>group.rows.length>0);
}
export type ProposalLine={id:string;name:string;sku:string;configuration:string;quantity:number;unit:string;zone:string;placement:string;commitment_months:number;category:string;status:string;one_time:boolean;unit_price:string|null;total:string|null;note:string;software?:string;currency:string};
export type ProposalDocument={rfp_response?:import('./types').Solution['rfp'];version:string;artifact_type:'draft_proposal';is_quote:false;status:string;disclaimer:string;reference:string;revision:number;updated_at?:string;title:string;customer:{name:string;industry?:string};executive_summary:string;environment:{mode:string;platform:string;primary_region:string;recovery_region?:string|null;term_months:number};requirements:{name:string;value:string}[];architecture:{zones:{name:string;region:string|null;components:{id:string;name:string;quantity:number;role:string}[]}[];relationships:{source:string;target:string;kind:string;label:string}[];node_count:number;edge_count:number};commercials:{currency:string;pricebook:string;complete:boolean;monthly:string;setup:string;contract:string;term_months:number;requested_discount_percent:number;estimated_lines:number;unpriced_lines:number;tax_note:string};bom:{category:string;lines:ProposalLine[];monthly:string;setup:string;unpriced:number;included:number}[];service_levels:{measure:string;target:string;basis:string;owner:string}[];managed_services:{status:string;catalog_lines:{name:string;sku:string;status:string}[];responsibilities:{activity:string;ntt:string;customer:string}[]};transition:{phase:string;deliverable:string}[];assumptions:string[];proposal_conditions?:import('./reviews').ProposalCondition[];exclusions:string[];terms:{subject:string;owner:string;status:string;detail:string}[];acceptance:string[];governance:{design_state:string;deal_status:string;rule_version:number;pending_reviews:string[];release_status:string;quote_ready:boolean;exception_conditions?:string|null;accepted_exceptions?:{id:string;title:string;finding:string}[];findings:{name:string;finding:string;owner:string}[]};references:{title:string;url:string;scope:string}[]};
