'use client';
import {useState} from 'react';
import ReviewJourney from './review-journey';
import type {WorkflowAction} from './workflow-types';
import {WorkflowDetails} from './workflow-tracker';
import {ownerName,pendingOwners} from './workflow-model';
import {api,label,money as formatMoney,solutionCurrency,type Deal,type Role} from './types';
export type ReviewTask={id:string;rule_id?:string;title:string;finding:string;owner:Role;status:string;blocking:boolean;waivable:boolean;action:string;target:string;reason:string;missing?:string[]};
export type ReviewGroup={id:string;title:string;owner:Role;items:ReviewTask[];blocking_count:number};
export type ProposalCondition={id:string;owner:Role;title:string;items:{id:string;obligation:string;technical_status:string;missing:string[]}[]};
export type ReviewWork={conditions?:ProposalCondition[];my_conditions?:ProposalCondition[];groups?:ReviewGroup[];my_groups?:ReviewGroup[];title:string;instruction:string;assigned:boolean;status:string;items:ReviewTask[];my_items:ReviewTask[];blocking_count:number;can_approve:boolean;can_decide?:boolean;exception?:{price_acceptance?:{discount:number;currency:string;monthly:number;setup:number;contract:number;below_floor_nodes:string[]};status:string;justification?:string;note?:string;items?:ReviewTask[]};roles:{role:Role;title:string;instruction:string;status:string;open_count:number}[]};
export default function Reviews({deal,role,dirty,onUpdate,onNavigate,onRule,onPolicy,onAction,administrator=false,navigationBusy=false}:{onAction?:(action:WorkflowAction)=>void;administrator?:boolean;navigationBusy?:boolean;deal:Deal;role:Role;dirty:boolean;onUpdate:(d:Deal)=>Promise<void>;onNavigate:(s:string)=>void;onRule:(id:string)=>void;onPolicy:()=>void}){
 const currency=deal.pricing.currency||solutionCurrency(deal.solution),money=(value:number|null|undefined)=>formatMoney(value,currency);
 const work=deal.review_work;const [all,setAll]=useState(false),[note,setNote]=useState(''),[selected,setSelected]=useState<string[]>([]),[outcome,setOutcome]=useState(''),[mapping,setMapping]=useState<Record<string,{sku:string;quantity:number}>>({}),[error,setError]=useState(''),[busy,setBusy]=useState(false);
 if(!work)return null;
 const run=async(action:string,extra:Record<string,unknown>={})=>{setBusy(true);setError('');setOutcome('');try{await onUpdate(await api<Deal>('/deals/'+deal.id,{action,revision:deal.revision,role,note,...extra}));setSelected([]);setNote('');setOutcome(action==='approve'||action==='approve_exception'?label(role)+' decision recorded.':action==='return'?'Returned to Sales for changes.':'Request saved.');requestAnimationFrame(()=>document.getElementById('ntt-review-progress')?.scrollIntoView({behavior:'smooth',block:'start'}))}catch(e){setError((e as Error).message)}finally{setBusy(false)}};
 const assignedOwner=pendingOwners(deal.tracking).find(owner=>owner.role===role);
 const canDecide=work.can_decide===true;
 const groups=all||role==='sales'?work.groups||[]:work.my_groups||[];
 const items=(all||role==='sales'?work.items:work.my_items).filter(t=>t.status==='open');const eligible=items.filter(t=>t.waivable&&t.blocking);const pending=work.status==='pending'&&deal.status==='in_review';
 const blockingTotal=(work.items||[]).filter(t=>t.status==='open'&&t.blocking).length;
 const pendingTeams=pendingOwners(deal.tracking);
 const otherPending=pendingTeams.filter(o=>o.role!==role);
 const conditionCount=(work.conditions||[]).reduce((sum,g)=>sum+g.items.length,0);
 const clearedCount=(deal.rule_results||[]).filter(r=>['satisfied','not_applicable'].includes(r.gate_status||r.status)).length;
 const assumptionCount=deal.review_plan?.assumptions?.length||deal.assumptions?.length||0;
 const belowFloorLines=deal.pricing.lines.filter(l=>l.below_floor);
 const nextHandoff=deal.status==='approved'?'Quote release & proposal export (Sales)':otherPending.length?`Parallel pending: ${otherPending.map(o=>`${label(o.role)} (${ownerName(o)})`).join(', ')}`:deal.status==='in_review'?'All remaining teams complete → Quote release (Sales)':'Submit revision to route to reviewers';
 return <div className="ntt-review-work"><ReviewJourney deal={deal} role={role} administrator={administrator} dirty={dirty||busy||navigationBusy} onAction={onAction} onNavigate={onNavigate}/>{outcome&&<div className="ntt-notice" role="status">{outcome}</div>}
 <section id="ntt-role-review" tabIndex={-1} className="ntt-panel ntt-role-action">
  <header>
   <div><small className="ntt-eyebrow">YOUR ROLE · {label(role)}</small><h2>{role==='sales'?'Sales Actions':work.title}</h2></div>
   <span className={'ntt-pill '+(work.status==='approved'?'ntt-pill-ok':pending&&canDecide?'ntt-pill-info':'ntt-pill-warning')}>{pending&&!canDecide?assignedOwner?'Pending with '+ownerName(assignedOwner):'Review ownership required':pending?work.blocking_count?(()=>{const n=(work.my_groups||[]).filter(g=>g.blocking_count>0).length;return `${n} ${n===1?'decision':'decisions'} before approval`})():'Ready for your decision':work.status==='approved'?'Decision recorded':deal.status==='draft'?'Submit this revision for review.':role==='sales'&&deal.status==='in_review'?'Submitted · pending with reviewers':'No review assigned'}</span>
  </header>
  <p>{work.instruction}</p>
  <div className="ntt-review-buckets" aria-label="Review findings breakdown">
   <div className={'ntt-review-bucket'+(blockingTotal>0?' blocking':'')}><strong>{blockingTotal}</strong><small>Blocking checks</small></div>
   <div className="ntt-review-bucket"><strong>{pendingTeams.length}</strong><small>Pending approvals</small></div>
   <div className={'ntt-review-bucket'+(conditionCount>0?' condition':'')}><strong>{conditionCount}</strong><small>Delivery &amp; proposal conditions</small></div>
   <div className="ntt-review-bucket"><strong>{clearedCount}</strong><small>Informational / cleared{assumptionCount?` · ${assumptionCount} assumptions`:''}</small></div>
  </div>
  <small><b>Next after decision:</b> {nextHandoff}</small>
  {dirty&&<p className="ntt-warning">Save changes before review.</p>}{error&&<p role="alert" className="ntt-alert">{error}</p>}
 </section>

 {(pending||eligible.length>0||role==='product')&&<section className="ntt-panel ntt-decision-box">
  <header><h2>{role==='business_head'?'Business Head decision':'Review decision'}</h2><small>{canDecide?'Your server-verified role can record this decision.':'Only the assigned reviewer can record this decision.'}</small></header>
  <label>Rationale<textarea aria-label="Review action rationale" rows={3} value={note} onChange={e=>setNote(e.target.value)} placeholder={role==='business_head'?'Conditions, mitigation, owner and deadline (min 15 chars)…':'Reason for this decision, return or escalation (min 5 chars)…'}/></label>
  <div className="ntt-actions">
   {selected.length>0&&<button type="button" disabled={busy||dirty||note.trim().length<15||deal.status!=='in_review'} onClick={()=>void run('request_exception',{finding_ids:selected})}>Request Exception · {selected.length} {selected.length===1?'finding':'findings'}</button>}
   {pending&&role==='finance'&&<button type="button" disabled={busy||dirty||!canDecide||note.trim().length<15||!deal.pricing.complete} onClick={()=>void run('request_price_exception')}>Escalate for Business Head Price Acceptance</button>}
   {pending&&<><button disabled={busy||dirty||!canDecide||note.trim().length<5} onClick={()=>void run('return')}>Return to Sales</button><button className="ntt-primary" disabled={busy||dirty||!canDecide||!work.can_approve||note.trim().length<(role==='business_head'?15:5)} onClick={()=>void run(role==='business_head'?'approve_exception':'approve')}>{role==='business_head'?'Accept with Conditions':'Approve '+label(role)+(work.my_conditions?.length?' scope & conditions':' review')}</button></>}
  </div>
 </section>}

 {role==='business_head'&&work.exception&&<section className="ntt-panel">
  <header><h2>{work.exception.price_acceptance?'Specific Price Exception Request':'Requested Exceptions'}</h2><span className="ntt-pill ntt-pill-warning">Executive acceptance</span></header>
  {work.exception.price_acceptance&&<div className="ntt-review-buckets">
   <div className="ntt-review-bucket condition"><strong>{work.exception.price_acceptance.discount}%</strong><small>Requested discount</small></div>
   <div className="ntt-review-bucket"><strong>{formatMoney(work.exception.price_acceptance.monthly,work.exception.price_acceptance.currency)}</strong><small>Discounted monthly</small></div>
   <div className="ntt-review-bucket blocking"><strong>{work.exception.price_acceptance.below_floor_nodes.length}</strong><small>Lines below floor</small></div>
  </div>}
  <p><b>Business justification:</b> {work.exception.justification}</p>
  <small>Scope, price or policy changes require reapproval. Unpriced items and arithmetic errors cannot be waived.</small>
  <ul>{work.exception.items?.map(t=><li key={t.id}><b>{t.id} · {t.title}</b>{t.finding.trim()!==t.title.trim()&&<p>{t.finding}</p>}</li>)}</ul>
  {work.exception.note&&<p><b>Recorded conditions:</b> {work.exception.note}</p>}
 </section>}

 {role!=='customer'&&<section className="ntt-panel">
  <header>
   <div><h2>Commercial Request · {deal.solution.discount}% Discount</h2><small>{belowFloorLines.length} {belowFloorLines.length===1?'line':'lines'} below floor · Monthly {money(deal.pricing.monthly)} · Contract {money(deal.pricing.contract)}</small></div>
   <button type="button" onClick={()=>onNavigate('commercials')}>{['sales','architect'].includes(role)?'Request / Change Discount':'Inspect Prices & Floors'} →</button>
  </header>
  {deal.discount_request&&<p><b>Requested change rationale:</b> {deal.discount_request.reason}</p>}
  {role==='finance'&&belowFloorLines.length>0&&<div className="ntt-table-wrap" style={{marginTop:10}}><table><thead><tr><th>Affected Line</th><th className="ntt-num">Qty</th><th className="ntt-num">Requested / Unit</th><th className="ntt-num">Floor / Unit</th><th className="ntt-num">Monthly Total</th></tr></thead><tbody>{belowFloorLines.map(l=><tr key={l.node}><td><strong>{l.name}</strong><small>{l.sku}</small></td><td className="ntt-number">{l.quantity}</td><td className="ntt-number">{money(l.unit_price)}</td><td className="ntt-number">{l.floor!=null?money(l.floor):'Pending'}</td><td className="ntt-number">{money(l.total)}</td></tr>)}</tbody></table></div>}
 </section>}

 {(work.my_conditions?.length||role==='sales'&&work.conditions?.length)?<section className="ntt-panel"><h2>{role==='sales'?'Delivery & Proposal Conditions':'Conditions Covered by Your Approval'}</h2>{(role==='sales'?work.conditions:work.my_conditions)?.map(group=><details className="ntt-review-group" key={group.id}><summary><strong>{group.title}</strong><span>{pendingOwners(deal.tracking).find(o=>o.role===group.owner)?.name||label(group.owner)} · {group.items.length} {group.items.length===1?'control':'controls'}</span></summary><ul>{group.items.map(item=><li key={item.id}>{item.obligation}</li>)}</ul></details>)}<small>Approval accepts proposed scope and conditions. Deployment evidence remains due before service acceptance.</small></section>:null}

 {role==='product'&&<section className="ntt-panel"><h2>Resolve Catalog Coverage</h2><p>Map each uncatalogued request to an approved offering or return it to Sales. Mapping changes reset prior approvals.</p>{deal.solution.nodes.filter(n=>n.sku==='custom'&&deal.solution.management?.nodes[n.id]?.cost_treatment!=='included').map(n=>{const m=mapping[n.id]||{sku:'',quantity:n.quantity};return <div className="ntt-product-map" key={n.id}><strong>{n.label} · {n.zone}</strong><p>{n.note}</p><label>Catalog offering<select aria-label={'Catalog offering for '+n.label} value={m.sku} onChange={e=>setMapping({...mapping,[n.id]:{...m,sku:e.target.value}})}><option value="">Choose offering</option>{deal.catalog.filter(i=>i.tenancy==='both'||i.tenancy===n.placement).map(i=><option key={i.id} value={i.id}>{i.name} · {formatMoney(i.price,i.currency||currency)} / {i.unit}</option>)}</select></label><label>Purchasable quantity<input type="number" min={1} max={10000} value={m.quantity} onChange={e=>setMapping({...mapping,[n.id]:{...m,quantity:Number(e.target.value)}})}/></label><button type="button" disabled={busy||dirty||!m.sku||note.trim().length<15} onClick={()=>void run('map_product',{node_id:n.id,...m})}>Save Catalog Mapping</button></div>})}{deal.solution.answers.catalog_requests&&<><p><b>Outstanding service request:</b> {deal.solution.answers.catalog_requests}</p><button type="button" disabled={busy||dirty||deal.solution.nodes.some(n=>n.sku==='custom'&&deal.solution.management?.nodes[n.id]?.cost_treatment!=='included')||note.trim().length<15} onClick={()=>void run('map_product',{resolve_catalog_scope:true})}>Confirm Service Coverage</button></>}{!deal.solution.nodes.some(n=>n.sku==='custom'&&deal.solution.management?.nodes[n.id]?.cost_treatment!=='included')&&!deal.solution.answers.catalog_requests&&<p className="ntt-muted">All lines mapped. Unpriced items still require approved prices and floors.</p>}</section>}

 {role!=='business_head'&&<section className="ntt-panel"><header><div><h2>{all||role==='sales'?'All Team Review Actions':'My Review Actions'}</h2><small>{clearedCount} {clearedCount===1?'check':'checks'} cleared · {groups.length} open {groups.length===1?'area':'areas'}</small></div><div style={{display:'flex',gap:8}}>{eligible.length>0&&<button type="button" disabled={busy||dirty||deal.status!=='in_review'} onClick={()=>setSelected(eligible.map(t=>t.id))}>Select {eligible.length} Eligible Exceptions</button>}<button type="button" onClick={()=>setAll(!all)}>{all?'Show My Actions':'Show All Teams’ Actions'}</button></div></header>{!items.length&&<p className="ntt-muted">No open blocking actions for this view. {pending?'Record your decision above.':''}</p>}{groups.map(group=><details className="ntt-review-group" key={group.id} open={group.blocking_count>0}><summary><strong>{group.title}</strong><span>{pendingOwners(deal.tracking).find(o=>o.role===group.owner)?.name||label(group.owner)} · {group.items.length} {group.items.length===1?'item':'items'}</span></summary>{group.items.map(t=><article className="ntt-review-task" key={t.id}><header><strong>{t.title}</strong><span className={'ntt-pill '+(t.blocking?'ntt-pill-danger':'ntt-pill-warning')}>{label(t.owner)} · {t.blocking?'Blocker':'Review'}</span></header>{t.finding.trim()!==t.title.trim()&&<p>{t.finding}</p>}<p><b>Action required:</b> {t.action}.</p>{t.reason&&<details className="ntt-copy-details"><summary>Why this needs approval</summary><p>{t.reason}</p></details>}<div className="ntt-actions">{t.target==='policy'?<button type="button" onClick={onPolicy}>Open Rules &amp; Ownership →</button>:t.rule_id?<button type="button" onClick={()=>onRule(t.rule_id!)}>Inspect Check →</button>:<button type="button" onClick={()=>t.target==='product'?setAll(false):onNavigate(t.target==='rfp'?'rfp':t.target==='commercials'?'commercials':'architecture')}>{t.target==='product'?'Resolve Catalog Coverage':t.target==='rfp'?'Open RFP Review →':t.target==='commercials'?'Inspect Commercials →':'Inspect Architecture →'}</button>}{t.waivable&&t.blocking?<label style={{display:'inline-flex',alignItems:'center',gap:6,margin:0}}><input type="checkbox" disabled={deal.status!=='in_review'||busy||dirty} checked={selected.includes(t.id)} onChange={e=>setSelected(s=>e.target.checked?[...s,t.id]:s.filter(k=>k!==t.id))}/>Request Business Head exception</label>:<small>{t.blocking?'Cannot be waived':'Resolved by Finance decision'}</small>}</div></article>)}</details>)}</section>}

 {work.items.some(t=>t.status==='accepted_exception')&&<section className="ntt-panel"><h2>Accepted Risk Exceptions</h2><p>{work.exception?.note}</p><ul>{work.items.filter(t=>t.status==='accepted_exception').map(t=><li key={t.id}>{t.title} · Technical finding remains unresolved</li>)}</ul></section>}
 <details className="ntt-review-timeline"><summary>Proposal timeline &amp; assignments</summary><WorkflowDetails deal={deal} role={role} dirty={dirty} onUpdate={onUpdate} onNavigate={onNavigate}/></details></div>
}
