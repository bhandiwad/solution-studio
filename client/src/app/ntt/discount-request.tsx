'use client';
import {useState} from 'react';
import {BadgePercent,LoaderCircle,ShieldCheck} from 'lucide-react';
import {api,money,unitPrice,includedCost,type Deal,type Role} from './types';
import {ownerName,pendingOwners} from './workflow-model';

export default function DiscountRequest({deal,role,dirty,onSaved}:{deal:Deal;role:Role;dirty:boolean;onSaved:(next:Deal)=>Promise<void>}){
 const [percentage,setPercentage]=useState(String(deal.solution.discount)),[reason,setReason]=useState(''),[busy,setBusy]=useState(false),[error,setError]=useState('');
 const allowed=['sales','architect'].includes(role),value=Number(percentage),valid=percentage.trim()!==''&&Number.isFinite(value)&&value>=0&&value<=50;
 const currency=deal.pricing.currency||'INR',format=(amount:number)=>money(amount,currency);
 const catalog=new Map(deal.catalog.map(item=>[item.id,item]));
 let monthly=0,belowFloor=0,missingFloor=0;
 for(const node of deal.solution.nodes){
  const item=catalog.get(node.sku);if(!item||item.price===null||includedCost(deal.solution,node.id))continue;
  const unit=unitPrice(item,node,valid?value:deal.solution.discount);
  if(!item.one_time)monthly+=Math.round(unit*100)/100*node.quantity;
  if(item.floor==null)missingFloor++;else if(unit<item.floor)belowFloor++;
 }
 if(valid&&value===deal.solution.discount){monthly=deal.pricing.monthly;belowFloor=deal.pricing.lines.filter(line=>line.below_floor).length;}
 const finance=pendingOwners(deal.tracking).find(owner=>owner.role==='finance');
 const status=deal.approvals?.finance?.status,changed=valid&&value!==deal.solution.discount;
 const approvalLabel=!changed&&status==='approved'?'Finance approved':'Finance approval required';
 const save=async()=>{if(!allowed||dirty||busy||!valid||value===deal.solution.discount||reason.trim().length<5)return;setBusy(true);setError('');try{
  await onSaved(await api<Deal>('/deals/'+deal.id,{role,revision:deal.revision,action:'discount',discount:value,note:reason.trim()}));
 }catch(e){setError(e instanceof Error?e.message:'Discount request could not be saved.')}finally{setBusy(false)}};
 return <section className="ntt-panel ntt-discount-request" id="ntt-discount-request" aria-label="Discount request">
  <header><div><BadgePercent size={22}/><h2>{allowed?'Request a discount':'Requested discount'}</h2></div><span className="ntt-pill">{changed?'Unsaved request':status==='approved'?'Finance approved':finance?'Pending · '+ownerName(finance):deal.status==='draft'||deal.status==='changes_requested'?'Not submitted':'Within standard pricing policy'}</span></header>
  <div className="ntt-discount-grid"><div><label>Discount (%)<input aria-label="Requested discount percentage" type="number" min={0} max={50} step="0.5" value={percentage} disabled={!allowed||dirty||busy} onChange={event=>setPercentage(event.target.value)}/></label>{allowed&&<label>Business reason<textarea aria-label="Discount request reason" rows={2} maxLength={1000} placeholder="Competitive offer, contract value or customer commitment…" value={reason} disabled={dirty||busy} onChange={event=>setReason(event.target.value)}/></label>}{deal.discount_request&&<p className="ntt-muted"><b>Saved request:</b> {deal.discount_request.reason}</p>}</div>
  <div className="ntt-discount-preview"><span>Estimated monthly after discount</span><strong>{valid?format(monthly):'—'}</strong><small>{belowFloor?`${belowFloor} lines below floor · ${approvalLabel}`:missingFloor?`${missingFloor} floors need confirmation`:value>10?approvalLabel:'Within standard discount threshold'}</small><small><ShieldCheck size={14}/>Final prices are calculated when saved.</small></div></div>
  {dirty&&<p className="ntt-warning">Save the design before requesting a discount.</p>}{!valid&&<p role="alert" className="ntt-warning">Enter a discount between 0% and 50%.</p>}{error&&<p role="alert" className="ntt-warning">{error}</p>}
  {allowed&&<footer><small>{deal.status==='in_review'||deal.status==='approved'?'A price change opens a new revision and resets approvals.':'Save the request, then submit the revision for review.'}</small><button className="ntt-primary" disabled={busy||dirty||!valid||value===deal.solution.discount||reason.trim().length<5} onClick={()=>void save()}>{busy?<LoaderCircle size={15} className="ntt-spin"/>:<BadgePercent size={15}/>}Save discount request</button></footer>}
 </section>;
}
