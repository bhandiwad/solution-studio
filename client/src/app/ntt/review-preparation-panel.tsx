'use client';
import {BadgePercent,ChevronRight,LoaderCircle,Send,UsersRound} from 'lucide-react';
import {label,money,solutionCurrency,type Deal} from './types';
import './review-preparation.css';

export default function ReviewPreparation({deal,busy,confirmed,error,onConfirm,onClose,onSubmit,onNavigate}:{
 deal:Deal;busy:boolean;confirmed:boolean;error:string;onConfirm:(value:boolean)=>void;
 onClose:()=>void;onSubmit:()=>void;onNavigate:(tab:string)=>void;
}){
 const plan=deal.review_plan;
 if(!plan)return null;
 const format=(amount:number)=>money(amount,deal.pricing.currency||solutionCurrency(deal.solution));
 const roles=plan.review_roles||[...new Set((plan.groups||[]).map(group=>group.owner))];
 const descriptions:Record<string,string>={architect:'Solution design',product:'Catalog & pricing',delivery:'Delivery readiness',finance:'Commercials & discount',business_head:'Business exceptions',sales:'Customer requirements'};
 const count=plan.checks.length+plan.rules.length;
 return <div className="ntt-modal-backdrop"><section className="ntt-modal ntt-review-summary" role="dialog" aria-modal="true" aria-labelledby="review-title">
  <small>REVISION {deal.revision} · {deal.customer.name}</small>
  <h2 id="review-title">Submit for review</h2>
  <p className="ntt-review-instruction">{plan.assumptions.length?'Confirm the assumptions below, then submit.':'Review the commercials below, then submit.'}</p>
  <div className="ntt-review-commercials">
   <div><small>Monthly after discount</small><strong>{format(plan.monthly_after)}</strong>{plan.monthly_before!==plan.monthly_after&&<small>Currently {format(plan.monthly_before)}</small>}</div>
   <div><small><BadgePercent size={14}/>Requested discount</small><strong>{deal.solution.discount}%</strong><small>{roles.includes('finance')?'Routed to Finance':deal.solution.discount?'Within standard pricing policy':'No discount requested'}</small></div>
  </div>
  {deal.discount_request&&<p className="ntt-review-reason">{deal.discount_request.reason}</p>}
  {plan.assumptions.length>0&&<div className="ntt-review-assumptions"><h3>Confirm assumptions</h3><ul>{plan.assumptions.map(assumption=><li key={assumption}>{assumption}</li>)}</ul><label className="ntt-confirm"><input type="checkbox" checked={confirmed} disabled={busy} onChange={event=>onConfirm(event.target.checked)}/>I confirm these assumptions and their price impact.</label></div>}
  <h3 className="ntt-review-team-title"><UsersRound size={16}/>Next: stakeholder reviews</h3>
  <div className="ntt-review-teams">{roles.map(role=><div key={role}><b>{label(role)}</b><small>{descriptions[role]||'Assigned review'}</small></div>)}</div>
  {count>0&&<details className="ntt-review-findings"><summary>{count} checks routed to reviewers <ChevronRight size={15}/></summary>
   <div className="ntt-review-area-list">{plan.groups?.map(group=><div key={group.id}><strong>{group.title}</strong><span>{label(group.owner)}</span></div>)}</div>
   <ul>{plan.checks.map(check=><li key={check.key}><button onClick={()=>onNavigate(check.key==='catalog-requests'||check.key.startsWith('custom-')?'catalog-gaps':['question-workload','question-management'].includes(check.key)?'requirements':'architecture')}>{check.message} →</button></li>)}{plan.rules.map(rule=><li key={rule.id}><b>{rule.id} · {rule.name}</b><br/>{rule.finding}<button onClick={()=>onNavigate('rules')}>Open Design checks →</button></li>)}</ul>
  </details>}
  {error&&<p role="alert" className="ntt-warning">{error}</p>}
  <div className="ntt-actions"><button disabled={busy} onClick={onClose}>Back</button><button className="ntt-primary" disabled={busy||!!plan.assumptions.length&&!confirmed} onClick={onSubmit}>{busy?<LoaderCircle size={15} className="ntt-spin"/>:<Send size={15}/>}Confirm & submit</button></div>
 </section></div>;
}
