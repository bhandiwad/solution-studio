'use client';
import {useState,useEffect,useRef} from 'react';
import AgentActivity,{type HarnessReceipt} from './agent-activity';
import FactInput from './fact-input';
import WorkloadProposalChanges from './proposal-workload-changes';
import VoiceInput from './voice-input';
import RVToolsIntake from './intake-panel';
import './guided-choices.css';
import {discussedChoices,guidedChoices,guidedRequest,inventorySummary,toggleGuidedChoice,type GuidedSelection} from './guided-choices';
import {LoaderCircle,ArrowRight,Check,Send,SlidersHorizontal,MessageSquare,Upload,Paperclip} from 'lucide-react';
import {unitPrice,environmentName,api,label,money as formatMoney,includedCost,solutionCurrency,type Deal,type Solution,type Snapshot,type Role,type Proposal} from './types';

type Props={onContext?:()=>void;contextPrompt?:string;contextVersion?:number;deal:Deal;solution:Solution;data:Snapshot;role:Role;editable:boolean;dirty:boolean;onChange:(s:Solution)=>void;onUpdate:(d:Deal)=>Promise<void>;onApplied:(next:Deal)=>void;onNavigate:()=>void};
export default function Discovery({deal,solution,data,role,editable,dirty,onChange,onUpdate,onApplied,onNavigate,onContext,contextPrompt,contextVersion}:Props){
 const money=(value:number|null|undefined)=>formatMoney(value,solutionCurrency(solution));
 const [query,setQuery]=useState(''),[pending,setPending]=useState(false),[error,setError]=useState('');
 useEffect(()=>{if(contextPrompt)setQuery(contextPrompt)},[contextPrompt,contextVersion]);
 const [retry,setRetry]=useState<{initial:boolean;text:string;choices:GuidedSelection;draft:string}|null>(null);
 const sending=useRef(false);
 const [reply,setReply]=useState<{harness?:HarnessReceipt;message:string;proposal:Proposal;proposal_id:string;preview_solution?:Solution;query?:string;guided_choices?:GuidedSelection}|null>(()=>{const e=deal.events?.find(e=>e.action==='conversation'&&e.revision===deal.revision&&e.detail.proposal);return e?{harness:e.detail.harness,message:e.detail.message||'',proposal:e.detail.proposal!,proposal_id:e.id,preview_solution:e.detail.preview_solution,query:e.detail.query,guided_choices:e.detail.guided_choices}:null});
 const [advanced,setAdvanced]=useState(false);
 const [selected,setSelected]=useState<GuidedSelection>({});
 const [revisit,setRevisit]=useState(false);
 const discussion=discussedChoices(deal.events);
 const proposedChoices=reply?.guided_choices||{};
 const choiceSolution=reply?.preview_solution||solution;
 const choices=guidedChoices(revisit?{...solution,answers:{}}:choiceSolution,revisit?[]:[...discussion,...Object.values(proposedChoices).filter(id=>id.startsWith('review_')||id.startsWith('storage_')||id==='backup_exceptions'||id==='backup_immutable'||id==='backup_restore'||id==='network_public'||id==='keep_inventory')]),inventory=inventorySummary(solution);
 const requestText=guidedRequest(choices,selected,query);
 const selectedCount=choices.filter(group=>group.choices.some(choice=>choice.id===selected[group.id])).length;
 const importedGaps=solution.nodes.filter(node=>node.sku==='custom');
 const [inventoryOpen,setInventoryOpen]=useState(false),[inventoryNotice,setInventoryNotice]=useState(''),[inventoryBusy,setInventoryBusy]=useState(false);
 const [panels,setPanels]=useState({chat:true,proposal:true,understanding:false});
 const toggle=(key:keyof typeof panels)=>setPanels(p=>({...p,[key]:!p[key]}));
 const history=(deal.events||[]).filter(e=>e.action==='conversation'&&e.id!==reply?.proposal_id).slice(0,8).reverse();
 const hasConversation=history.length>0||Boolean(reply);
 const missing=deal.rule_results.filter(r=>!r.disposition&&(r.gate_status||r.status)==='unknown'&&r.severity==='blocking');
 const started=useRef(false);
 const dialogue=useRef<HTMLDivElement>(null);
 const composer=useRef<HTMLTextAreaElement>(null);
 useEffect(()=>{if(inventoryNotice&&!inventoryOpen)composer.current?.focus()},[inventoryNotice,inventoryOpen]);
 useEffect(()=>{if(dialogue.current)dialogue.current.scrollTop=dialogue.current.scrollHeight},[reply,pending]);
 const submit=async(initial=false,retryText?:string,retryChoices?:GuidedSelection,retryDraft?:string)=>{
  const text=retryText??requestText.trim();
  const sentChoices=retryChoices||Object.fromEntries(choices.flatMap(group=>group.choices.filter(choice=>selected[group.id]===choice.id).map(choice=>[group.id,choice.id])));
  if(sending.current||pending||inventoryBusy||!editable||dirty||(!initial&&!text))return;
  if(!initial&&text.length>1500){setError('Your selected choices and message exceed 1,500 characters. Send fewer choices or shorten the message.');return;}
  sending.current=true;setPending(true);setError('');setRetry(null);let received=false;
  try{
   const result=await api<{harness?:HarnessReceipt;message:string;proposal:Proposal;proposal_id:string;preview_solution?:Solution;query?:string;guided_choices?:GuidedSelection}>('/deals/'+deal.id+'/research',{role,kind:'design',query:initial?'Analyze the customer brief':text,analyze_brief:initial,draft:retryDraft??query.trim(),guided_choices:initial?{}:sentChoices});
   received=true;setReply(result);if(!initial){setQuery('');setSelected({});setRevisit(false)}await onUpdate(deal);
  }catch(e){setError((e as Error).message);if(!received)setRetry({initial,text,choices:sentChoices,draft:retryDraft??query.trim()});}
  finally{sending.current=false;setPending(false)}
 };
 useEffect(()=>{if(!started.current&&editable&&!dirty&&solution.brief.trim()&&!solution.intake&&!deal.events?.some(e=>e.action==='conversation')){started.current=true;void submit(true)}},[deal.id,editable,dirty]);
 const apply=async(stayInChat=false)=>{if(!reply||pending||inventoryBusy||!editable||dirty)return;setPending(true);setError('');try{const d=await api<Deal>('/deals/'+deal.id,{role,action:'apply',revision:deal.revision,proposal_id:reply.proposal_id});await onUpdate(d);setReply(null);setSelected({});setRevisit(false);if(!stayInChat)onApplied(d)}catch(e){setError((e as Error).message)}finally{setPending(false)}};
 const proposal=reply?.proposal;
 const proposedCatalog=deal.catalog;
 const previewNodes=solution.nodes.filter(n=>!proposal?.remove_components?.includes(n.id)).map(n=>({...n,placement:(proposal?.mode&&proposal.mode!=='hybrid'?proposal.mode:n.placement||(proposedCatalog.find(i=>i.id===n.sku)?.tenancy==='dedicated'?'dedicated':solution.mode==='dedicated'?'dedicated':'shared')) as 'shared'|'dedicated'|undefined}));
 for(const c of proposal?.components||[]){const existing=previewNodes.find(n=>!solution.management?.nodes[n.id]?.generated&&!(solution.intake&&n.id.startsWith('intake-'))&&n.sku===c.sku&&n.zone===c.zone&&(!c.placement||n.placement===c.placement)&&n.software===(c.software||undefined));if(existing)existing.quantity=c.quantity;else previewNodes.push({software:c.software||undefined,id:'preview-'+c.sku,placement:c.placement||undefined,sku:c.sku,label:c.sku,quantity:c.quantity,zone:c.zone,position:{x:0,y:0},note:c.reason})}
 const proposedMonthly=(reply?.preview_solution?.nodes||previewNodes).reduce((sum,n)=>{const item=proposedCatalog.find(i=>i.id===n.sku);return sum+(item&&item.price!==null&&!item.one_time&&!includedCost(reply?.preview_solution||solution,n.id)?unitPrice(item,n,solution.discount)*n.quantity:0)},0);
 const monthlyDelta=proposedMonthly-deal.pricing.monthly;
 const hasChanges=proposal&&((reply?.preview_solution?.migration?.intent==='migration'&&solution.migration?.intent!=='migration'?1:0)+(proposal.workload_updates?.length||0)+(proposal.node_updates?.length||0)+(proposal.platform&&proposal.platform!==solution.platform?1:0)+Object.keys(proposal.answers).length+Object.keys(proposal.facts).length+(proposal.region&&proposal.region!==solution.region?1:0)+(proposal.recovery_region&&proposal.recovery_region!==solution.recovery_region?1:0)+proposal.components.length+(proposal.unpriced_components?.length||0)+(proposal.mode&&proposal.mode!==solution.mode?1:0)+(proposal.remove_components?.length||0)>0);
 const visiblePanels=Object.values(panels).filter(Boolean).length;
 return <>
 <div className="ntt-discovery-bar" role="region" aria-label="Design Together controls">
  <div className="ntt-discovery-modes" role="group" aria-label="Requirement input options">
   <button type="button" disabled={inventoryBusy} aria-pressed={!inventoryOpen} aria-controls="ntt-conversation-input" onClick={()=>setInventoryOpen(false)}><MessageSquare size={14}/>Chat &amp; Voice</button>
   <button type="button" disabled={inventoryBusy} aria-pressed={inventoryOpen} aria-controls="ntt-inventory-input" onClick={()=>setInventoryOpen(true)}><Upload size={14}/>Import RVTools</button>
  </div>
  <div className="ntt-discovery-toggles" aria-label="Design panels">
   {!inventoryOpen&&<>
    <button type="button" aria-pressed={panels.proposal} onClick={()=>toggle('proposal')}>Proposed Update{hasChanges?' · 1':''}</button>
    <button type="button" aria-pressed={panels.understanding} onClick={()=>toggle('understanding')}>Shared Understanding</button>
   </>}
   {onContext&&<button type="button" onClick={onContext}><Paperclip size={14}/>Context</button>}
   <button type="button" onClick={onNavigate}>{(solution.migration?.intent==='migration'||deal.migration_context)?'Assessment & Savings':'Architecture'} <ArrowRight size={14}/></button>
  </div>
 </div>
 {inventoryNotice&&<p className="ntt-notice" role="status">{inventoryNotice}</p>}
 <div id="ntt-inventory-input" hidden={!inventoryOpen}>{pending&&<p role="status">Import available when processing finishes.</p>}<RVToolsIntake deal={deal} role={role} dirty={dirty} editable={editable&&!pending} onBusyChange={setInventoryBusy} onApplied={async next=>{await onUpdate(next);setReply(null);setSelected({});setInventoryOpen(false);setPanels(current=>({...current,chat:true}));const summary=inventorySummary(next.solution);setInventoryNotice(`${summary.count} workloads imported. Draft preserved.`)}}/></div>
 <div id="ntt-conversation-input" hidden={inventoryOpen}>
  {inventory.count>0&&<div className="ntt-inventory-strip" role="region" aria-label="Imported inventory summary"><span><b>{inventory.count} imported workloads</b> · {inventory.vcpu.toLocaleString()} vCPU · {inventory.ram.toLocaleString()} GiB RAM · {inventory.disk.toLocaleString()} GiB disk{inventory.planningTb?` · ${inventory.planningTb} TB assumed`:''}</span><span>{inventory.issues} inventory issues · {importedGaps.length} unmapped</span></div>}
  <div className={`ntt-discovery-grid cols-${Math.max(1,visiblePanels)}${pending?' ntt-processing':''}`}>
   {panels.chat&&<section className="ntt-panel ntt-conversation">
    <div className="ntt-panel-heading"><div><h2>Design Conversation</h2></div>{hasConversation&&solution.brief&&<details className="ntt-copy-details" style={{margin:0}}><summary>Initial brief</summary><p>{solution.brief}</p></details>}</div>
    <div className="ntt-dialogue" ref={dialogue}>
     {!hasConversation&&<div className="ntt-dialogue-message architect"><b>{solution.brief?'Your brief':'Solution Architect'}</b><p>{solution.brief||'Describe workloads, regions, recovery targets or constraints to propose an architecture.'}</p></div>}
     {history.map(e=><div key={e.id}><div className="ntt-dialogue-message customer"><b>You</b><p>{e.detail.query}</p></div><div className="ntt-dialogue-message architect"><b>Solution Architect</b><p>{e.detail.message}</p><AgentActivity receipt={e.detail.harness}/><small>Applied / Revision {e.revision} · {new Date(e.at).toLocaleTimeString()}</small></div></div>)}
     {reply?.query&&<div className="ntt-dialogue-message customer"><b>You</b><p>{reply.query}</p></div>}
     {reply&&<div className="ntt-dialogue-message architect"><b>Solution Architect · Proposal pending</b><p>{reply.message}</p><AgentActivity receipt={reply.harness}/></div>}
     {pending&&<div className="ntt-dialogue-message architect" role="status" aria-live="polite"><LoaderCircle size={15} className="ntt-spin" aria-hidden="true"/> Preparing proposed solution update…</div>}
    </div>

    <div className="ntt-guided-decisions" aria-label="Suggested design decisions">
     <div className="ntt-panel-heading"><div><h3>Clarifications &amp; Next Decisions</h3><small>{Object.keys(proposedChoices).length&&hasChanges?'Apply the proposed update before selecting more options.':'Select options to include in your next message.'}</small></div>
     <div style={{display:'flex',gap:6}}>{selectedCount>0&&<button type="button" disabled={pending} onClick={()=>setSelected({})}>Clear ({selectedCount})</button>}{(discussion.length>0||Object.keys(solution.answers).length>0||Object.keys(proposedChoices).length>0)&&<button type="button" disabled={pending} onClick={()=>{if(Object.keys(proposedChoices).length){setSelected(proposedChoices);setReply(null)}setRevisit(value=>!value)}}>{revisit?'Next decisions':Object.keys(proposedChoices).length?'Change choices':'Revisit earlier'}</button>}</div></div>
     {Object.keys(proposedChoices).length>0&&hasChanges&&<div className="ntt-choice-progress" role="status"><span><Check size={15}/>{Object.keys(proposedChoices).length} choices proposed · ready to apply</span><button type="button" className="ntt-primary" disabled={pending||dirty||!editable} onClick={()=>void apply(true)}>Apply Choices <ArrowRight size={14}/></button></div>}
     {!choices.length&&<p className="ntt-muted">All guided decisions addressed. Continue in chat or inspect the architecture.</p>}
     {choices.map(group=><fieldset key={group.id}><legend>{group.title}</legend><div>{group.choices.map(choice=><label key={choice.id} className={selected[group.id]===choice.id?'is-selected':''} title={choice.detail}><input type="checkbox" aria-describedby={'ntt-choice-detail-'+choice.id} checked={selected[group.id]===choice.id} disabled={!editable||pending||inventoryBusy||!!(Object.keys(proposedChoices).length&&hasChanges)} onChange={()=>setSelected(current=>toggleGuidedChoice(current,group.id,choice.id))}/><span><strong>{choice.label}</strong></span></label>)}</div><details className="ntt-copy-details" style={{margin:'4px 0 0'}}><summary>Option details</summary><dl>{group.choices.map(choice=><div key={choice.id}><dt>{choice.label}</dt><dd id={'ntt-choice-detail-'+choice.id}>{choice.detail}</dd></div>)}</dl></details></fieldset>)}
    </div>

    {error&&<div role="alert" className="ntt-alert"><span>{error}</span>{retry&&<button type="button" disabled={pending||dirty||!editable||inventoryBusy} onClick={()=>void submit(retry.initial,retry.text,retry.choices,retry.draft)}>{retry.initial?'Retry Brief Analysis':'Retry Message'}</button>}</div>}
    {requestText.length>1500&&<p role="alert" className="ntt-warning">Selections and message use {requestText.length.toLocaleString()} characters. Choose fewer options or shorten your message to fit 1,500 characters.</p>}
    <form className="ntt-conversation-compose" onSubmit={e=>{e.preventDefault();void submit()}}><textarea ref={composer} aria-label="Describe your solution" rows={3} maxLength={1500} onKeyDown={e=>{if(e.key==='Enter'&&!e.shiftKey&&!e.nativeEvent.isComposing){e.preventDefault();void submit()}}} value={query} onChange={e=>setQuery(e.target.value)} placeholder={hasConversation?'Ask for a change, add DR/storage, or clarify a requirement…':'Describe workloads, sites, storage, backup and DR…'} disabled={!editable||pending}/><div><small>{dirty?'Save edits to continue.':'Enter to send · Shift+Enter for new line'}</small><div style={{display:'flex',alignItems:'center',gap:8}}>{onContext&&<button type="button" aria-label="Add context" title="Attach deal or customer context" onClick={onContext}><Paperclip size={15}/></button>}{!inventoryOpen&&<VoiceInput role={role} disabled={!editable||pending||dirty||inventoryBusy} onTranscript={text=>setQuery(q=>(q? q+' ' :'')+text)}/>}<button type="submit" className="ntt-primary" disabled={!editable||pending||dirty||inventoryBusy||!requestText.trim()||requestText.length>1500}>{pending?<LoaderCircle size={14} className="ntt-spin"/>:<Send size={14}/>} {pending?'Processing…':selectedCount?`Send (${selectedCount})`:'Send'}</button></div></div></form>
   </section>}

   {panels.proposal&&<section className={'ntt-panel ntt-proposal'+(hasChanges?' has-changes':'')} aria-label="Proposed solution update">
    <div className="ntt-panel-heading"><div><h2>Proposed Update</h2><small>{hasChanges?'Review before applying to the saved solution':'Saved revision '+deal.revision+' is current'}</small></div><span className={'ntt-pill '+(hasChanges?'ntt-pill-warning':'ntt-pill-ok')}>{hasChanges?'Not yet applied':'Applied'}</span></div>
    {hasChanges?<>
     <div className="ntt-proposal-delta">
      <div><small>Saved monthly</small><strong>{money(deal.pricing.monthly)}</strong></div>
      <ArrowRight size={15}/>
      <div><small>Proposed monthly</small><strong>{money(proposedMonthly)}</strong><small>{monthlyDelta===0?'No priced change':(monthlyDelta>0?'+':'')+money(monthlyDelta)+'/mo'}</small></div>
     </div>
     <div className="ntt-proposal-change-list">
      {reply?.preview_solution?.migration?.intent==='migration'&&solution.migration?.intent!=='migration'&&<div className="ntt-proposal-change-item"><Check size={14}/> <b>Enable VMware Migration Assessment</b></div>}
      {proposal!.region&&proposal!.region!==solution.region&&<div className="ntt-proposal-change-item"><b>Primary region:</b> {solution.region} → {proposal!.region}</div>}
      {proposal!.recovery_region&&proposal!.recovery_region!==solution.recovery_region&&<div className="ntt-proposal-change-item"><b>Recovery region:</b> {solution.recovery_region||'None'} → {proposal!.recovery_region}</div>}
      {proposal!.mode&&proposal!.mode!==solution.mode&&<div className="ntt-proposal-change-item"><b>Environment:</b> {label(solution.mode)} → {label(proposal!.mode)}</div>}
      {proposal!.platform&&proposal!.platform!==solution.platform&&<div className="ntt-proposal-change-item"><b>Platform:</b> {label(proposal!.platform)}</div>}
      {solution.nodes.filter(n=>proposal!.remove_components?.includes(n.id)).map(n=><div className="ntt-proposal-change-item removal" key={n.id}><b>Remove {n.quantity} × {n.label}</b><small>Related connections will also be removed.</small></div>)}
      {proposal!.components.map((c,i)=>{const item=proposedCatalog.find(x=>x.id===c.sku);return <div className="ntt-proposal-change-item" key={i}><b>{c.quantity} × {c.software?c.software+' on ':''}{item?.name||c.sku}</b><small>{c.zone}{c.placement?' · '+label(c.placement):''} · List: {item&&money(item.price==null?null:item.price*c.quantity)} {item?.one_time?'one-time':'/mo'}</small><small>{c.reason}</small></div>})}
      {proposal!.unpriced_components?.map((c,i)=><div className="ntt-proposal-change-item unpriced" key={'unpriced-'+i}><b>{c.quantity} × {c.name} · Unpriced</b><small>{c.reason} · Requires Product catalog mapping.</small></div>)}
      {proposal!.node_updates?.map(u=><div className="ntt-proposal-change-item" key={u.id}><b>Update {solution.nodes.find(n=>n.id===u.id)?.label}</b>{u.commitment_months!=null&&<small>Purchase: {u.commitment_months?u.commitment_months+'-month reserved':'On demand'}</small>}{u.security_zone&&<small>Zone: {label(u.security_zone)}</small>}{u.platform&&<small>Platform: {label(u.platform)}</small>}{u.database_config&&<small>Database: {label(u.database_config.topology)} · {u.database_config.replicas} replicas</small>}</div>)}
      {Object.entries(proposal!.answers).map(([k,v])=><div className="ntt-proposal-change-item" key={k}><b>{data.questions.find(q=>q.key===k)?.label||label(k)}:</b> {v}</div>)}
      {Object.entries(proposal!.facts).map(([k,v])=><div className="ntt-proposal-change-item" key={k}><b>{data.fact_fields[k]?.[0]||label(k)}:</b> {Array.isArray(v)?v.join(', '):String(v)}</div>)}
      <WorkloadProposalChanges proposal={proposal!} solution={solution} schema={data.fact_schema}/>
     </div>
     {solution.pricebook?.startsWith('cloud/')&&<small>Pinned cloud estimates; selling prices require approval.</small>}
     <small>Applying updates the saved solution and resets prior approvals. Imported workloads remain intact.</small>
     <div className="ntt-actions"><button type="button" className="ntt-primary" style={{width:'100%'}} disabled={pending||!editable||dirty} onClick={()=>void apply()}>{pending?<LoaderCircle size={14} className="ntt-spin"/>:<Check size={14}/>}Apply to Solution <ArrowRight size={14}/></button></div>
    </>:<p className="ntt-muted">Send a message or select guided options to preview proposed scope, component and cost changes before applying.</p>}
   </section>}

   {panels.understanding&&<aside><section className="ntt-panel"><div className="ntt-panel-heading"><h2>Shared Understanding</h2><button type="button" className="ntt-icon-btn" aria-label="Hide shared understanding" onClick={()=>toggle('understanding')}>×</button></div><span className="ntt-pill">{label(deal.design_state)}</span><p>{environmentName(solution.mode)} · {solution.region}{solution.recovery_region?' / '+solution.recovery_region:''}</p><p>{solution.nodes.length} components · {money(deal.pricing.monthly)}/month</p>{Object.entries(solution.answers).filter(([,v])=>v).map(([k,v])=><div className="ntt-captured" key={k}><strong>{data.questions.find(q=>q.key===k)?.label||label(k)}</strong><p>{v}</p></div>)}{Object.entries(solution.facts||{}).map(([k,v])=><div className="ntt-captured" key={k}><strong>{data.fact_fields[k]?.[0]||label(k)}</strong><p>{Array.isArray(v)?v.join(', '):String(v)}</p></div>)}{!Object.keys(solution.answers).length&&<p className="ntt-muted">No requirements captured yet.</p>}<hr/><p>{missing.length} rules need evidence or sizing.</p><button type="button" onClick={()=>setAdvanced(!advanced)}><SlidersHorizontal size={14}/>{advanced?'Hide':'Edit'} Captured Details</button></section>
   {advanced&&<section className="ntt-panel"><h3>Captured Details</h3><label>Environment<select disabled={!editable} value={solution.mode} onChange={e=>onChange({...solution,mode:e.target.value as 'shared'|'dedicated'|'hybrid'})}><option value="hybrid">Hybrid · Shared &amp; dedicated</option><option value="shared">Shared cloud</option><option value="dedicated">Dedicated infrastructure</option></select></label><label>Primary region<select disabled={!editable} value={solution.region} onChange={e=>onChange({...solution,region:e.target.value})}>{Array.from(new Set(['Mumbai','Chennai','Bengaluru',...(solution.rfp?.locations||[])])).map(r=><option key={r}>{r}</option>)}</select></label><label>Customer brief<textarea value={solution.brief} disabled={!editable} onChange={e=>onChange({...solution,brief:e.target.value})}/></label>{data.questions.filter(q=>solution.answers[q.key]).map(q=><label key={q.key}>{q.label}<textarea disabled={!editable} value={solution.answers[q.key]} onChange={e=>onChange({...solution,answers:{...solution.answers,[q.key]:e.target.value}})}/></label>)}{Object.entries(solution.facts||{}).map(([k,v])=><label key={k}>{data.fact_fields[k]?.[0]||label(k)}<FactInput schema={data.fact_schema?.[k]||{label:data.fact_fields[k]?.[0]||label(k),type:data.fact_fields[k]?.[1]||'text'}} disabled={!editable} value={v} onChange={value=>{const facts={...solution.facts};if(value===undefined)delete facts[k];else facts[k]=value;onChange({...solution,facts})}}/></label>)}</section>}</aside>}
  </div>
 </div></>
}
