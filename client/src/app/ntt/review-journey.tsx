'use client';
import {ArrowRight,CheckCircle2,Clock3,UserRound} from 'lucide-react';
import {label,type Deal,type Role} from './types';
import type {WorkflowAction} from './workflow-types';
import {elapsedSeconds,formatElapsed,ownerName,pendingOwners} from './workflow-model';
import {useWorkflowClock} from './workflow-clock';

export default function ReviewJourney({deal,role,administrator=false,dirty,onAction,onNavigate}:{deal:Deal;role:Role;administrator?:boolean;dirty:boolean;onAction?:(action:WorkflowAction)=>void;onNavigate:(tab:string)=>void}){
 const now=useWorkflowClock(deal.tracking?.as_of),pending=pendingOwners(deal.tracking);
 const rows=(deal.review_work?.roles||[]).filter(row=>row.status!=='not_required'),complete=rows.filter(row=>row.status==='approved').length;
 const next=pending.find(owner=>owner.role===role)||pending[0];
 if(!rows.length)return null;
 const done=deal.status==='approved';
 return <section className="ntt-panel ntt-review-journey" id="ntt-review-progress" tabIndex={-1} aria-label="Review progress">
  <header><div><h2>{done?'Reviews complete':'Review progress'}</h2><span>{complete} of {rows.length} complete{pending.length>1?' · Teams review in parallel':''}</span></div>{done?<button className="ntt-primary" onClick={()=>onNavigate('proposal')}>Continue to proposal<ArrowRight size={15}/></button>:next&&onAction&&(administrator||next.role===role)?<button disabled={dirty} className="ntt-primary" onClick={()=>onAction({label:'Open '+label(next.role)+' review',target:'reviews',role:next.role})}>{next.role===role?'Review your decision':(deal.approvals?.[role]?.status==='approved'?'Continue to ':'Open ')+label(next.role)+' review'}<ArrowRight size={15}/></button>:null}</header>
  <div className="ntt-review-cards">{rows.map(row=>{
   const owner=pending.find(item=>item.role===row.role),approval=deal.approvals?.[row.role];
   const name=owner?ownerName(owner):approval?.assignment?.name||label(row.role)+' team';
   const actionable=!!onAction&&(administrator||row.role===role);
   return <article key={row.role} className={row.status+(row.role===role?' current':'')}><div>{row.status==='approved'?<CheckCircle2 size={17}/>:<Clock3 size={17}/>}<strong>{label(row.role)}</strong><span className={'ntt-pill '+(row.status==='approved'?'ntt-pill-ok':'ntt-pill-warning')}>{row.status==='pending'?'Pending':label(row.status)}</span></div><p><UserRound size={13}/>{name}</p>{owner&&<small>{formatElapsed(elapsedSeconds(owner.pending_since||owner.role_pending_since,now))} waiting</small>}<small>{row.status==='approved'?'Decision recorded':row.open_count?`${row.open_count} ${row.open_count===1?'action':'actions'} to resolve`:row.title}</small>{actionable&&<button type="button" disabled={dirty} aria-label={'Open '+label(row.role)+' review card'} onClick={()=>onAction?.({label:'Open '+label(row.role)+' review',target:'reviews',role:row.role})}>{row.role===role?'Your review':'Open review'}<ArrowRight size={13}/></button>}</article>;
  })}</div>
  {['sales','architect'].includes(role)&&deal.solution.migration?.source_estate&&<div className="ntt-actions"><button disabled={dirty} onClick={()=>onNavigate('migration')}>Edit DR scope<ArrowRight size={15}/></button><small>Recalculate costs and resubmit changed scope for approval.</small></div>}
 </section>;
}
