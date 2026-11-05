import type {DealSummary,Role} from './types';
import type {PendingOwner,WorkflowState,WorkflowTracking} from './workflow-types';

export const WORKFLOW_STATES:Record<WorkflowState,{label:string;stage:number;description:string}>={
 draft:{label:'Draft',stage:0,description:'Capture requirements and prepare the solution.'},
 changes_requested:{label:'Changes requested',stage:0,description:'Update the solution before resubmitting.'},
 in_review:{label:'In review',stage:1,description:'Required teams review in parallel.'},
 approved:{label:'Approved',stage:2,description:'Reviews complete; commercial release is pending.'},
 release_pending:{label:'CPQ pending',stage:3,description:'Release recorded; CPQ reconciliation is pending.'},
 release_failed:{label:'Release needs attention',stage:3,description:'Resolve the release or CPQ issue.'},
 quote_ready:{label:'Quote ready',stage:4,description:'The current quote is ready. This does not mean it has been sent.'},
 quote_expired:{label:'Quote expired',stage:4,description:'Revalidate and release a current quote.'},
};
export function stateLabel(state:string){return WORKFLOW_STATES[state as WorkflowState]?.label||'Status unavailable'}
export function elapsedSeconds(since:string|null|undefined,now:number,until?:string|null):number|null{
 const start=since?Date.parse(since):NaN,end=until?Date.parse(until):now;
 return Number.isFinite(start)&&Number.isFinite(end)&&end>=start?Math.floor((end-start)/1000):null;
}
export function formatElapsed(seconds:number|null):string{
 if(seconds===null||!Number.isFinite(seconds)||seconds<0)return 'Unknown';
 const minutes=Math.floor(seconds/60),hours=Math.floor(minutes/60),days=Math.floor(hours/24);
 return days?`${days}d${hours%24?' '+hours%24+'h':''}`:hours?`${hours}h${minutes%60?' '+minutes%60+'m':''}`:minutes?`${minutes}m`:'<1m';
}
export function ownerName(owner:PendingOwner):string{
 return owner.assignment_status==='unavailable'?(owner.name?`${owner.name} (Unavailable)`:'Needs reassignment'):owner.assignment_status==='assigned'?(owner.name||'Assigned reviewer'):'Unassigned';
}
export function pendingOwners(tracking?:WorkflowTracking):PendingOwner[]{
 return tracking?.state==='in_review'?tracking.pending:[];
}
export function reviewButton(status:string,pending:number){
 if(status==='draft')return 'Submit for review';
 if(status==='changes_requested')return 'Resubmit for review';
 if(status==='in_review')return `In review · ${pending} pending`;
 return 'Reviews complete';
}
export type WorkflowFilters={scope:'mine'|'queue'|'all';state:string;owner:string;search:string;sort:'updated'|'waiting'|'age'};
export function defaultReviewScope(deals:DealSummary[]):WorkflowFilters['scope']{
 return deals.some(deal=>deal.tracking?.can_view_all)?'all':deals.some(deal=>pendingOwners(deal.tracking).some(owner=>owner.is_mine))?'mine':'queue';
}
export function reviewQueueCount(deals:DealSummary[],role:Role):number{
 const scope=defaultReviewScope(deals);
 return deals.filter(deal=>pendingOwners(deal.tracking).some(owner=>scope==='all'||scope==='mine'&&owner.is_mine||scope==='queue'&&owner.role===role)).length;
}
export function filterOpportunities(deals:DealSummary[],filters:WorkflowFilters,role:Role,approvals:boolean,canViewAll:boolean):DealSummary[]{
 const query=filters.search.trim().toLowerCase();
 const rows=deals.filter(deal=>{
  const owners=pendingOwners(deal.tracking);
  if(approvals){
   if(filters.scope==='mine'&&!owners.some(owner=>owner.is_mine))return false;
   if(filters.scope==='queue'&&!owners.some(owner=>owner.role===role))return false;
   if(filters.scope==='all'&&(!canViewAll||!owners.length))return false;
  }
  if(filters.state&&deal.tracking?.state!==filters.state)return false;
  if(filters.owner==='unassigned'&&!owners.some(owner=>owner.assignment_status==='unassigned'))return false;
  if(filters.owner&&filters.owner!=='unassigned'&&!owners.some(owner=>owner.user_id===filters.owner))return false;
  return !query||[deal.solution.name,deal.customer.name,...owners.flatMap(owner=>[owner.name||'',owner.role])].join(' ').toLowerCase().includes(query);
 });
 const time=(value:string|null|undefined)=>value&&Number.isFinite(Date.parse(value))?Date.parse(value):Infinity;
 const wait=(deal:DealSummary)=>{
  const owners=pendingOwners(deal.tracking).filter(owner=>{
   if(approvals&&filters.scope==='mine'&&!owner.is_mine)return false;
   if(approvals&&filters.scope==='queue'&&owner.role!==role)return false;
   if(filters.owner==='unassigned')return owner.assignment_status==='unassigned';
   return !filters.owner||owner.user_id===filters.owner;
  });
  const individual=filters.scope==='mine'&&approvals||!!filters.owner&&filters.owner!=='unassigned';
  return Math.min(...owners.map(owner=>time(individual?owner.pending_since:owner.role_pending_since)));
 };
 return rows.sort((a,b)=>filters.sort==='waiting'?wait(a)-wait(b):filters.sort==='age'?time(a.tracking?.created_at)-time(b.tracking?.created_at):time(a.updated_at)===Infinity?1:time(b.updated_at)===Infinity?-1:time(b.updated_at)-time(a.updated_at));
}
