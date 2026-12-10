'use client';
import {useEffect,useState,useCallback,useMemo,useRef} from 'react';
import {BadgePercent,LoaderCircle,ArrowLeft,ArrowRight,Plus,Search,ChevronRight,CheckCircle2,Clock3,Layers3,Building2,ShieldCheck,FileText,Send,Sparkles,Globe,Download,AlertCircle,RefreshCw,BriefcaseBusiness,Network,BookOpen,History,PanelRightClose,PanelRightOpen} from 'lucide-react';
import dynamic from 'next/dynamic';
import PanelLoading from './panel-loading';
import ValidationPanel from './validation-panel';
import WorkspaceNavigation from './workspace-navigation';
import Customers from './customers';
import Operations from './operations';
import AiAudit from './ai-audit';
import ArchitectureReview from './architecture-review';
import './assurance.css';
import AgentActivity, {type HarnessReceipt} from './agent-activity';
import Launchpad from './launchpad';
import {createWorkspaceLoader} from './workspace-loader';
import {WorkflowStatus,WorkflowOwners} from './workflow-tracker';
import OpportunityList from './opportunity-list';
import {reviewQueueCount,reviewButton,pendingOwners,ownerName} from './workflow-model';
import DiscountRequest from './discount-request';
import type {WorkflowAction} from './workflow-types';
import {capacitySummary} from './architecture';

import LifecyclePanel from './lifecycle-panel';
import type {StartRequest} from './start-experience';


import BomPanel from './bom-panel';

import {groupedBom} from './commercial-document';
import RVToolsIntake from './intake-panel';
import {defaultMigrationSettings,type MigrationAssessment,type MigrationOptions,type MigrationStep} from './migration-types';
import './migration.css';
import './journey.css';
import './rfp.css';

import './entry.css';
import Reviews from './reviews';
import {loadReviewPreparation} from './review-preparation';
import ReviewPreparation from './review-preparation-panel';
import {loadDealUpdate} from './deal-update';

import DesignDecisions from './design-decisions';
import ChangePlan from './change-plan';
import RecoveryScope from './recovery-scope';
import CatalogGaps from './catalog-gaps';
import TemplateLibrary from './template-library';

import {catalogSpec,unitPrice,environmentName,api,money as formatMoney,includedCost,solutionCurrency,label,csvCell,type Snapshot,type Deal,type Solution,type Role,type Item} from './types';
import './studio.css';
import './interface.css';
const ArchitectureCanvas=dynamic(()=>import('./canvas'),{loading:PanelLoading,ssr:false});
const Discovery=dynamic(()=>import('./discovery'),{loading:PanelLoading});
const StartExperience=dynamic(()=>import('./start-experience'),{loading:PanelLoading});
const MigrationPanel=dynamic(()=>import('./migration-panel'),{loading:PanelLoading});
const CostExplorer=dynamic(()=>import('./cost-explorer'),{loading:PanelLoading});
const ProposalPanel=dynamic(()=>import('./proposal-panel'),{loading:PanelLoading});
const RfpAnalyst=dynamic(()=>import('./rfp-analyst'),{loading:PanelLoading});
const Connections=dynamic(()=>import('./connections'),{loading:PanelLoading});
const ContextLibrary=dynamic(()=>import('./context-library'),{loading:PanelLoading});
const RuleLibrary=dynamic(()=>import('./rule-authoring').then(module=>module.RuleLibrary),{loading:PanelLoading});
const RuleReview=dynamic(()=>import('./rule-panels').then(module=>module.RuleReview),{loading:PanelLoading});
const roles:Role[]=['sales','architect','product','finance','delivery','business_head','customer'];
function download(name:string,text:BlobPart,type='text/plain'){const url=URL.createObjectURL(new Blob([text],{type}));const a=document.createElement('a');a.href=url;a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);}
function Status({value}:{value:string}){return <span className={'ntt-status '+value}><span/>{label(value)}</span>}
export default function Studio(){
 const [data,setData]=useState<Snapshot|null>(null),[role,setRole]=useState<Role>('sales'),[page,setPage]=useState('opportunities'),[deal,setDeal]=useState<Deal|null>(null),[solution,setSolution]=useState<Solution|null>(null),[tab,setTab]=useState('architecture'),[busy,setBusy]=useState(false),[error,setError]=useState(''),[notice,setNotice]=useState(''),[search,setSearch]=useState(''),[creating,setCreating]=useState(false),[assistant,setAssistant]=useState(false),[question,setQuestion]=useState(''),[answer,setAnswer]=useState(''),[answerReceipt,setAnswerReceipt]=useState<HarnessReceipt|undefined>(),[sources,setSources]=useState<{title:string;url:string;summary:string}[]>([]),[decision,setDecision]=useState('');
 const [migrationPreview,setMigrationPreview]=useState<{assessment:MigrationAssessment;assessment_id:string;revision:number}|null>(null);
 const currency=solution?solutionCurrency(solution):'INR';
 const money=(value:number|null|undefined)=>formatMoney(value,currency);
 const [form,setForm]=useState({name:'',customer_id:'acme',mode:'shared',brief:'',source:'new'});
 const [focusRule,setFocusRule]=useState(''),[toolsOpen,setToolsOpen]=useState(false);
 const startOpportunity=async(payload:StartRequest)=>{await act(async()=>{const next=await api<Deal>('/deals',{...payload,role});setDeal(next);setSolution(next.solution);setPage('opportunities');setMigrationPreview(null);setTab(payload.entry_intent==='migration'?'migration':payload.template_id?'architecture':'requirements');await refresh(role);setNotice(payload.template_id?'Template applied.':'Requirement saved.');})};
 const [requestId,setRequestId]=useState('');
 const [contextOpen,setContextOpen]=useState(false),[contextPrompt,setContextPrompt]=useState(''),[contextVersion,setContextVersion]=useState(0);
 const [rfpId,setRfpId]=useState('');
 const openRfp=()=>{if(solution?.rfp){setRfpId(solution.rfp.id);navigate('rfp');}};
 const [workspaceError,setWorkspaceError]=useState(''),[workspaceLoading,setWorkspaceLoading]=useState(true);
 const workspaceRequest=useRef(0),viewRequest=useRef(0);
 const loadWorkspace=useMemo(()=>createWorkspaceLoader(),[]);
 useEffect(()=>{window.scrollTo({top:0,behavior:'instant'})},[tab]);
 const [reviewOpen,setReviewOpen]=useState(false),[confirmedDefaults,setConfirmedDefaults]=useState(false);
 const refresh=useCallback(async(r:Role)=>{const request=++workspaceRequest.current;setWorkspaceLoading(true);setWorkspaceError('');try{const next=await loadWorkspace(r);if(request===workspaceRequest.current)setData(next);}catch(e){if(request===workspaceRequest.current)setWorkspaceError(e instanceof Error?e.message:'Unable to load workspace.');throw e;}finally{if(request===workspaceRequest.current)setWorkspaceLoading(false)}},[loadWorkspace]);
 useEffect(()=>{void refresh('sales').catch(()=>{});},[refresh]);
 const dirty=useMemo(()=>!!deal&&!!solution&&deal.solution!==solution&&JSON.stringify(deal.solution)!==JSON.stringify(solution),[deal?.solution,solution]);
 useEffect(()=>{const prevent=(e:BeforeUnloadEvent)=>{if(dirty){e.preventDefault();}};window.addEventListener('beforeunload',prevent);return()=>window.removeEventListener('beforeunload',prevent)},[dirty]);
 const act=async(fn:()=>Promise<void>)=>{if(busy)return;setBusy(true);setError('');setNotice('');try{await fn()}catch(e){setError(e instanceof Error?e.message:'Unable to complete request.')}finally{setBusy(false)}};
 const open=async(id:string,destination?:string)=>{if(dirty&&!window.confirm('Discard unsaved solution changes?'))return;await act(async()=>{const request=++viewRequest.current;const next=await api<Deal>('/deals/'+id+'?role='+role);if(request!==viewRequest.current)return;setDeal(next);setSolution(next.solution);setMigrationPreview(next.migration_preview||null);setTab(destination||(role==='sales'?((next.solution.migration?.intent==='migration'||next.migration_context)?'migration':'requirements'):'reviews'));setPage('opportunities');setAnswer('');setAnswerReceipt(undefined);setSources([]);setAssistant(false)})};
 const navigate=(next:string)=>{if(dirty&&!window.confirm('Discard unsaved solution changes?'))return;viewRequest.current++;setPage(next);setDeal(null);setSolution(null);setNotice('');setError('')};
 const changeRole=(next:Role)=>{if(dirty&&!window.confirm('Discard unsaved solution changes?'))return;void act(async()=>{const request=++viewRequest.current;const current=deal?.id;workspaceRequest.current++;const snapshot=await loadWorkspace(next);if(request!==viewRequest.current)return;setRole(next);setData(snapshot);if(current){const updated=await api<Deal>('/deals/'+current+'?role='+next);if(request!==viewRequest.current)return;setDeal(updated);setSolution(updated.solution);setTab('reviews');setPage('opportunities');requestAnimationFrame(()=>document.getElementById('ntt-role-review')?.scrollIntoView({block:'start'}))}else{setDeal(null);setSolution(null);setPage(page==='rfp'?'rfp':next==='sales'?'opportunities':'approvals')}})};
 const workflowAction=(action:WorkflowAction)=>{if(action.action==='prepare_review'){if(['sales','architect'].includes(role))void openReview();else if(data?.administrator)changeRole('sales');return}if(action.action==='reopen_review'){if(!['sales','architect'].includes(role)){if(data?.administrator)changeRole('sales');return}void act(async()=>{if(!deal||dirty)throw new Error('Save changes before reopening review.');await updateDeal(await api<Deal>('/deals/'+deal.id,{role,revision:deal.revision,action:'reopen_review'}));setTab('reviews');setNotice('New revision opened for review.');});return}if(action.target==='connections'){navigate('connections');return}if(action.target==='reviews'&&action.role===role){setTab('reviews');requestAnimationFrame(()=>{const panel=document.getElementById('ntt-role-review');panel?.scrollIntoView({block:'start',behavior:'smooth'});panel?.focus({preventScroll:true})});return}if(action.target==='reviews'&&action.role&&action.role!==role&&data?.administrator){changeRole(action.role);return}setTab(action.target==='quote'?(role!=='customer'&&['approved','release_pending','release_failed'].includes(deal?.tracking?.state||'')?'commercials':'proposal'):action.target)};
 const change=useCallback((next:Solution)=>setSolution(next),[]);
 const save=()=>act(async()=>{if(!deal||!solution)return;const next=await api<Deal>('/deals/'+deal.id,{action:'save',revision:deal.revision,role,solution});setDeal(next);setSolution(next.solution);await refresh(role);setNotice('Solution saved. BoM and pricing recalculated.')});
 const openReview=()=>act(async()=>{if(!deal)return;setReviewOpen(false);setConfirmedDefaults(false);const current=await loadReviewPreparation(deal,dirty,role);setDeal(current);setSolution(current.solution);if(current.revision!==deal.revision){setMigrationPreview(current.migration_preview||null);setNotice('Latest saved revision loaded for review.');}setReviewOpen(true)});
 const transition=(action:string,reviewToken?:string)=>act(async()=>{try{if(!deal)return;if(dirty)throw new Error('Save the solution before requesting a review.');const next=await api<Deal>('/deals/'+deal.id,{action,revision:deal.revision,role,note:decision,...(reviewToken?{review_token:reviewToken,confirm_defaults:confirmedDefaults}:{})});setReviewOpen(false);setTab('reviews');setDeal(next);setSolution(next.solution);setDecision('');await refresh(role);setNotice(action==='submit'?'Submitted · pending with '+pendingOwners(next.tracking).map(owner=>ownerName(owner)+' ('+label(owner.role)+')').join(', ')+'.':'Review decision recorded.')}catch(e){setReviewOpen(false);setTab('rules');throw e}});
 const updateDeal=async(next:Deal)=>{const full=await loadDealUpdate(deal,next,role);setMigrationPreview(null);setDeal(full);setSolution(full.solution);void refresh(role).catch(e=>setError(e instanceof Error?e.message:'Unable to refresh opportunities.'))};
 const discountSaved=async(next:Deal)=>{await updateDeal(next);setNotice('Discount request saved. Submit this revision to route it for approval.');};
 const approvalCount=useMemo(()=>reviewQueueCount(data?.deals||[],role),[data?.deals,role]);
 const catalog=deal?.catalog||data?.catalog||[];const byId=useMemo(()=>Object.fromEntries(catalog.map(i=>[i.id,i])),[catalog]);
 const totals=useMemo(()=>{if(deal&&!dirty)return {monthly:deal.pricing.monthly,setup:deal.pricing.setup,contract:deal.pricing.contract};let monthly=0,setup=0;solution?.nodes.forEach(n=>{const i=byId[n.sku];if(i&&i.price!==null&&!includedCost(solution!,n.id)){const total=unitPrice(i,n,solution!.discount)*n.quantity;if(i.one_time)setup+=total;else monthly+=total}});return {monthly,setup,contract:monthly*(solution?.term||36)+setup}},[solution,byId,deal,dirty]);
 const assessMigration=(options:MigrationOptions)=>act(async()=>{if(!deal||dirty)throw new Error('Save your design before calculating an assessment.');const preview=await api<{assessment:MigrationAssessment;assessment_id:string;revision:number}>('/deals/'+deal.id+'/migration/assess',{role,revision:deal.revision,options});setMigrationPreview(preview)});
 const applyMigration=(options:MigrationOptions)=>act(async()=>{if(!deal||dirty)throw new Error('Save your design before applying an assessment.');const preview=migrationPreview?.revision===deal.revision?migrationPreview:await api<{assessment:MigrationAssessment;assessment_id:string;revision:number}>('/deals/'+deal.id+'/migration/assess',{role,revision:deal.revision,options});await updateDeal(await api<Deal>('/deals/'+deal.id,{role,revision:deal.revision,action:'migration_apply',assessment_id:preview.assessment_id}));setTab('architecture');setNotice('Target architecture and BoM applied.');});
 const migrationNavigate=(step:MigrationStep)=>setTab(({estate:'requirements',assessment:'migration',architecture:'architecture',bom:'bom',review:'reviews'} as const)[step]);
 const capacity=useMemo(()=>solution?capacitySummary(solution,catalog):null,[solution,catalog]);
 const editable=['sales','architect'].includes(role)&&!busy;
 const exportMermaid=()=>act(async()=>{if(!deal)return;if(dirty)throw new Error('Save your changes before exporting.');const out=await api<{mermaid:string}>('/deals/'+deal.id+'/export?role='+role);download('solution-architecture.mmd',out.mermaid)});
 const quote=(format:'pdf'|'docx'='pdf')=>{if(!deal)return;if(dirty){setError('Save your changes before exporting.');return}const link=document.createElement('a');link.href='/api/platform/ntt/deals/'+encodeURIComponent(deal.id)+'/proposal-file?format='+format+'&role='+encodeURIComponent(role);link.download='proposal.'+format;document.body.appendChild(link);link.click();link.remove();setNotice((format==='pdf'?'PDF':'Word')+' download requested.');};
 const ask=(kind:string)=>act(async()=>{if(!deal)return;const out=await api<{message:string;harness?:HarnessReceipt;sources:{title:string;url:string;summary:string}[]}>('/deals/'+deal.id+'/research',{role,kind,query:question});setAnswer(out.message);setAnswerReceipt(out.harness);setSources(out.sources)});
 const similar=data?.deals?.filter(d=>d.id!==deal?.id&&d.status==='approved'&&d.solution.mode===solution?.mode)||[];
 const primaryAction=useMemo(()=>{
  if(!deal)return null;
  const tracking=deal.tracking,canSubmit=['sales','architect'].includes(role);
  if(['draft','changes_requested'].includes(deal.status)){
   return {
    label:canSubmit?reviewButton(deal.status,deal.pending.length):data?.administrator?'Switch to Sales':'Sales action required',
    disabled:busy||dirty||(!canSubmit&&!data?.administrator),
    icon:'submit' as const,
    run:()=>canSubmit?void openReview():data?.administrator?changeRole('sales'):undefined,
   };
  }
  const action=tracking?.next_actions.find(item=>item.role===role)||tracking?.next_actions[0];
  if(action){
   const text=action.action?(canSubmit?action.label:data?.administrator?'Switch to Sales':'Sales action required'):action.role&&action.role!==role&&action.target==='reviews'?(data?.administrator?`Open ${label(action.role)} review`:'View pending reviews'):action.role===role&&action.target==='reviews'?'Review your decision':action.label;
   return {
    label:text,
    disabled:busy||(!!action.action&&(dirty||(!canSubmit&&!data?.administrator))),
    icon:(deal.status==='approved'?'approved':deal.status==='in_review'?'review':'next') as 'approved'|'review'|'next',
    run:()=>workflowAction(action),
   };
  }
  return {label:reviewButton(deal.status,deal.pending.length),disabled:busy,icon:(deal.status==='approved'?'approved':'review') as 'approved'|'review',run:()=>setTab('reviews')};
 },[deal,role,data?.administrator,busy,dirty]);
 const journeySteps=useMemo(()=>{
  if(!deal||!solution)return [];
  return [
   ['requirements','Design Together',Sparkles],
   ...(solution.migration?.intent==='migration'||deal.migration_context||solution.migration?.source_estate?[['migration','Migration',Globe]]:[]),
   ['architecture','Architecture',Network],
   ['bom','BoM & Pricing',Layers3],
   ['reviews','Review',ShieldCheck],
   ['proposal','Proposal',FileText],
  ] as [string,string,typeof FileText][];
 },[deal,solution]);
 return <div className="ntt-app"><WorkspaceNavigation busy={busy} page={page} role={role} administrator={!!data?.administrator} approvalCount={approvalCount} roles={roles} onNavigate={navigate} onRoleChange={changeRole}/>
 {reviewOpen&&deal?.review_plan&&<ReviewPreparation deal={deal} busy={busy} confirmed={confirmedDefaults} error={error} onConfirm={setConfirmedDefaults} onClose={()=>setReviewOpen(false)} onSubmit={()=>transition('submit',deal.review_plan!.token)} onNavigate={next=>{setReviewOpen(false);setTab(next)}}/>}
 {contextOpen&&data&&deal&&<div className="ntt-modal-backdrop"><div className="ntt-context-dialog"><ContextLibrary key={deal.id+role} role={role} data={data} dealId={deal.id} customerId={deal.customer_id} onClose={()=>setContextOpen(false)} onUse={()=>{setContextVersion(v=>v+1);setContextOpen(false);setTab('requirements');setContextPrompt('Review the published context for this opportunity. Identify missing dependencies and conflicts with our confirmed requirements, then propose changes for review.')}}/></div></div>}
 <main className="ntt-main">{error&&<div className="ntt-alert" role="alert"><AlertCircle size={16}/><span>{error}</span><button type="button" onClick={()=>setError('')} aria-label="Dismiss error">×</button></div>}{notice&&<div className="ntt-notice" role="status"><CheckCircle2 size={16}/><span>{notice}</span><button type="button" onClick={()=>setNotice('')} aria-label="Dismiss notice">×</button></div>}
 {!data?<div className="ntt-empty" role={workspaceError?"alert":"status"} aria-busy={workspaceLoading}>{workspaceLoading?<LoaderCircle size={32} className="ntt-spin"/>:<AlertCircle size={32}/>}<h2>{workspaceError?"Unable to load workspace":"Loading workspace…"}</h2>{workspaceError&&<><p>{workspaceError}</p><button className="ntt-primary" disabled={workspaceLoading} onClick={()=>void refresh(role).catch(()=>{})}><RefreshCw size={15}/>Retry</button></>}</div>:data.needs_setup?<div className="ntt-empty"><Layers3 size={36}/><h1>Solution Studio</h1>{data.can_setup?<button className="ntt-primary" disabled={busy} onClick={()=>void act(async()=>{await api('/setup',{});await refresh(role)})}>Create workspace <ArrowRight size={15}/></button>:<p>Ask your workspace administrator for access.</p>}</div>:page==='start'||page==='templates'||page==='migration'?<StartExperience key={page} kind={page} data={data} role={role} busy={busy} onBack={()=>navigate('opportunities')} onCreate={startOpportunity}/>:page==='rfp'?<RfpAnalyst role={role} customers={data.customers} initialId={rfpId} onSelect={setRfpId} onBack={()=>navigate('opportunities')} onOpenDeal={id=>{void open(id);void refresh(role);}}/>:page==='ai-audit'?<AiAudit role={role} deals={data.deals} customers={data.customers}/>:page==='operations'?<Operations role={role} administrator={!!data.administrator}/>:page==='customers'?<Customers role={role} onSaved={()=>void refresh(role)}/>:page==='connections'?<Connections role={role} data={data} onOpenDeal={id=>void open(id)}/>:page==='knowledge'?<ContextLibrary key={role} role={role} data={data}/>:page==='rules'?<RuleLibrary data={data} role={role} onRefresh={()=>refresh(role)}/>:deal&&solution?<>
 <header className="ntt-deal-header">
  <div className="ntt-deal-header-top">
   <div className="ntt-deal-identity">
    <div className="ntt-breadcrumb"><button type="button" onClick={()=>navigate('opportunities')}>Opportunities</button><ChevronRight size={12}/><span>{deal.customer.name}</span><span className="ntt-breadcrumb-ref">· {deal.id.slice(0,8).toUpperCase()}</span></div>
    <div className="ntt-deal-heading-row">
     <h1 title={solution.name}>{solution.name}</h1>
     <span className="ntt-pill">Rev {deal.revision}</span>
     {dirty&&<span className="ntt-pill ntt-pill-warning">Unsaved changes</span>}
    </div>
    <div className="ntt-deal-meta">
     <span><Building2 size={13}/>{deal.customer.name}</span>
     <span>{solution.region}{solution.recovery_region?` / ${solution.recovery_region}`:''}</span>
     <span>{solution.term}-month term</span>
     {capacity&&capacity.requested>0&&<span className="ntt-capacity-chip" title="Primary VM sizing summary"><b>{capacity.requested} VMs</b>{capacity.mapped>0?` · ${capacity.mapped} sized`:''}{capacity.unresolved>0?` · ${capacity.unresolved} awaiting sizing`:''}{capacity.missing>0?` · ${capacity.missing} unallocated`:''}</span>}
     {solution.rfp&&<button type="button" className="ntt-rfp-chip" onClick={openRfp}><FileText size={12}/>RFP · {solution.rfp.customer}<ArrowRight size={11}/></button>}
    </div>
   </div>
   <div className="ntt-deal-actions">
    <div className="ntt-action-group" role="group" aria-label="Deal actions">
     {role!=='customer'&&<button type="button" onClick={()=>setContextOpen(true)}><BookOpen size={14}/>Context</button>}
     {['sales','architect'].includes(role)&&<button type="button" disabled={busy||dirty} onClick={()=>setTab('commercials')}><BadgePercent size={14}/>Request Discount</button>}
     <button type="button" disabled={busy||dirty} onClick={()=>quote()}><Download size={14}/>Export Proposal</button>
    </div>
    {editable&&dirty&&<button type="button" className="ntt-save-btn" disabled={busy} onClick={save}>{busy?<LoaderCircle size={14} className="ntt-spin"/>:<CheckCircle2 size={14}/>}{busy?'Saving…':'Save Changes'}</button>}
    {primaryAction&&<button type="button" className="ntt-primary" disabled={primaryAction.disabled} title={dirty?'Save changes before continuing':undefined} onClick={primaryAction.run}>{primaryAction.icon==='approved'?<CheckCircle2 size={14}/>:primaryAction.icon==='review'?<Clock3 size={14}/>:primaryAction.icon==='submit'?<Send size={14}/>:<ArrowRight size={14}/>}{primaryAction.label}</button>}
   </div>
  </div>
  <WorkflowStatus tracking={deal.tracking} role={role} administrator={data.administrator} dirty={dirty} busy={busy} hideAction onAction={workflowAction} onTrack={()=>setTab('reviews')}/>
  {deal.exception_conditions&&<div className="ntt-exception-banner" role="note"><AlertCircle size={15}/><div><strong>Business Head risk acceptance:</strong> {deal.exception_conditions}</div><span className="ntt-pill ntt-pill-warning">Accepted with conditions</span></div>}
  <div className="ntt-deal-nav-bar">
   <nav className="ntt-journey-tabs" aria-label="Solution progress">{journeySteps.map(([key,title],index)=>{const active=tab===key;const pendingBadge=key==='reviews'&&deal.status==='in_review'&&deal.pending.length>0?deal.pending.length:0;return <button type="button" key={key} aria-current={active?'step':undefined} onClick={()=>setTab(key)}><span className="ntt-step-num">{index+1}</span><span>{title}</span>{pendingBadge>0&&<b>{pendingBadge}</b>}</button>})}</nav>
   <div className="ntt-deal-utilities">
    {(solution.migration?.intent==='migration'||deal.migration_context)&&role!=='customer'&&<button type="button" onClick={()=>setTab('costs')} aria-pressed={tab==='costs'}><Layers3 size={14}/>Cost Explorer</button>}
    <button type="button" aria-expanded={toolsOpen} aria-pressed={toolsOpen} onClick={()=>setToolsOpen(!toolsOpen)}><Layers3 size={14}/>Design Tools</button>
    <button type="button" aria-pressed={assistant} onClick={()=>setAssistant(!assistant)}><Sparkles size={14}/>Assistant</button>
   </div>
  </div>
  {toolsOpen&&<div className="ntt-support-tools" role="navigation" aria-label="Design tools">{[['templates','SKU Templates'],['catalog-gaps','Catalog Coverage'],['commercials','Prices & Discounts'],['rules','Design Checks'],['changes','Current & Proposed'],['activity','Activity']].map(([key,title])=><button type="button" aria-pressed={tab===key} key={key} onClick={()=>setTab(key)}>{title}</button>)}</div>}
 </header>
 <div className={'ntt-working '+(assistant?'with-assistant':'')}><div className="ntt-work-main">
 {tab==='migration'&&<MigrationPanel key={deal.id+'-'+deal.revision} opportunity={deal} applied={!migrationPreview||migrationPreview.revision!==deal.revision} assessment={migrationPreview?.revision===deal.revision?migrationPreview.assessment:solution.migration?.assessment} sourceEstate={solution.migration?.source_estate||deal.migration_source||undefined} canConfirmCores={!!data.administrator||role==='architect'} initialSettings={{...defaultMigrationSettings(),...deal.migration_context?.settings,...solution.migration?.settings,...migrationPreview?.assessment.settings}} busy={busy} error={error} editable={editable&&!dirty} onAssess={assessMigration} onApply={applyMigration} onNavigate={migrationNavigate} onChat={()=>setTab('requirements')} onSaveHosts={!solution.migration?.source_estate||solution.migration.source_estate.input_format==='manual'?async(hosts)=>{await act(async()=>{await updateDeal(await api<Deal>('/deals/'+deal.id,{role,revision:deal.revision,action:'migration_source',hosts}));setNotice('Source inventory saved.');})}:undefined}><RVToolsIntake deal={deal} role={role} editable={editable} dirty={dirty} onApplied={async(next)=>{await updateDeal(next);setNotice('Inventory captured. Review scope and calculate the assessment.');}}/></MigrationPanel>}
 {tab==='costs'&&<CostExplorer key={deal.id+'-'+deal.revision+'-'+(migrationPreview?.assessment_id||'saved')} deal={deal} role={role} assessment={migrationPreview?.revision===deal.revision?migrationPreview.assessment:solution.migration?.assessment} assessmentId={migrationPreview?.revision===deal.revision?migrationPreview.assessment_id:undefined} dirty={dirty} onBack={()=>setTab('migration')} onSaved={scenario=>setDeal(current=>current?.id===deal.id&&current.revision===scenario.revision?{...current,cost_scenarios:[scenario,...(current.cost_scenarios||[])].slice(0,12)}:current)}/>}
 {tab==='proposal'&&<><ProposalPanel deal={deal} role={role} dirty={dirty} onExport={quote} onNavigate={setTab}/><LifecyclePanel section="release" deal={deal} role={role} dirty={dirty} editable={editable} onApplied={updateDeal}/></>}
 {tab==='reviews'&&<Reviews key={deal.id+role} navigationBusy={busy} administrator={data.administrator} onAction={workflowAction} deal={deal} role={role} dirty={dirty} onUpdate={updateDeal} onNavigate={target=>target==='rfp'?openRfp():setTab(target)} onRule={id=>{setFocusRule(id);setTab('rules')}} onPolicy={()=>navigate('rules')}/>}
 {tab==='changes'&&<ChangePlan baselineMonthly={deal.change_plan?.monthly_before} solution={solution} catalog={catalog} onChange={change} editable={editable} onApply={async(s)=>{await updateDeal(await api<Deal>('/deals/'+deal.id,{action:'save',revision:deal.revision,role,solution:s}));setNotice('Proposed estate saved. Baseline preserved.')}}/>}
 {tab==='templates'&&<TemplateLibrary templates={data.builder?.sku_catalog_template||[]} deal={deal} role={role} editable={editable&&!dirty} onApplied={async(next)=>{await updateDeal(next);setTab('architecture');setNotice('Components added · Sizing and pricing pending.')}}/>}
 {tab==='catalog-gaps'&&<CatalogGaps solution={solution} catalog={catalog} editable={editable} onArchitecture={()=>setTab('architecture')} onApply={async(s)=>{const next=await api<Deal>('/deals/'+deal.id,{action:'save',revision:deal.revision,role,solution:s});await updateDeal(next);setNotice('VM alternative added · Product review pending.');setTab('architecture')}}/>}
 {tab==='architecture'&&<><ArchitectureCanvas rebuildDisabled={!editable||dirty||busy} onRebuild={()=>void act(async()=>{const result=await api<{solution:Solution}>('/deals/'+deal.id+'/architecture-plan',{role,revision:deal.revision});setSolution(result.solution);setNotice('Connections rebuilt · Save changes to keep them.');})} solution={solution} catalog={catalog} onChange={change} readOnly={!editable} onExport={exportMermaid} onViewBom={()=>setTab('bom')} onApply={async(s)=>{const next=await api<Deal>('/deals/'+deal.id,{action:'save',revision:deal.revision,role,solution:s});await updateDeal(next);setNotice('Component and relationships saved. BoM and pricing recalculated.');setTab('bom')}}/><div className="ntt-arch-footer"><div className="ntt-arch-footer-totals"><div><small>{solution.nodes.some(n=>!includedCost(solution,n.id)&&(n.sku==='custom'||!byId[n.sku]||byId[n.sku].price===null))?'Priced monthly subtotal':'Monthly recurring'}</small><strong>{money(totals.monthly)}<span style={{fontSize:12,fontWeight:400,color:'var(--ntt-muted)'}}>/mo</span></strong></div><div><small>Implementation</small><strong>{money(totals.setup)}</strong></div><div><small>{solution.term}-month value</small><strong>{money(totals.contract)}</strong></div></div><div className="ntt-arch-footer-actions"><span className={'ntt-pill '+(deal.checks.filter(c=>c.level==='blocking').length+deal.rule_results.filter(r=>!r.disposition&&r.severity==='blocking'&&['unknown','violated'].includes(r.gate_status||r.status)).length>0?'ntt-pill-danger':'ntt-pill-ok')}>{dirty?'Save to refresh validation':`${deal.checks.filter(c=>c.level==='blocking').length+deal.rule_results.filter(r=>!r.disposition&&r.severity==='blocking'&&['unknown','violated'].includes(r.gate_status||r.status)).length} deterministic blockers · ${deal.review_work?.conditions?.length||0} conditions`}</span><button type="button" onClick={()=>setTab('rules')}>Design Checks</button><button type="button" className="ntt-primary" onClick={()=>setTab('bom')}>View BoM <ArrowRight size={14}/></button></div></div>{role!=='customer'&&<ArchitectureReview key={deal.id+deal.revision} deal={deal} role={role} dirty={dirty}/>}<details className="ntt-architecture-settings"><summary>Platform settings &amp; SVG/D2 exports</summary><LifecyclePanel key={deal.id+'-'+deal.revision} deal={deal} role={role} dirty={dirty} editable={editable} onApplied={updateDeal}/></details><details className="ntt-architecture-settings"><summary>Deployment &amp; database decisions</summary><DesignDecisions solution={solution} editable={editable} onChange={change}/></details><details className="ntt-architecture-settings"><summary>Disaster recovery workload scope</summary><RecoveryScope solution={solution} editable={editable} onChange={change}/></details></>}
 {tab==='requirements'&&<><Discovery onContext={()=>setContextOpen(true)} contextPrompt={contextPrompt} contextVersion={contextVersion} key={deal.id} deal={deal} solution={solution} data={data} role={role} editable={editable} dirty={dirty} onChange={change} onUpdate={updateDeal} onNavigate={()=>setTab((solution.migration?.intent==='migration'||deal.migration_context)?'migration':'architecture')} onApplied={next=>{setTab((next.solution.migration?.intent==='migration'||next.migration_context)?'migration':'architecture');setNotice('Proposal applied.')}}/></>}
 {tab==='rules'&&deal.validation&&<ValidationPanel report={deal.validation} dirty={dirty} revision={deal.revision}/>}
 {tab==='rules'&&<RuleReview focusRule={focusRule} deal={deal} solution={solution} data={data} role={role} editable={editable} dirty={dirty} onChange={change} onUpdate={updateDeal}/>}
 {tab==='bom'&&<BomPanel deal={deal} solution={solution} catalog={catalog} dirty={dirty} onNavigate={setTab} onExport={()=>download('bill-of-materials.csv','Category,Component,SKU,Zone,Quantity,Unit,Currency,Price status,Monthly,One-time\n'+groupedBom(deal,solution,catalog,false).flatMap(g=>g.rows.map(r=>[g.category,r.node.label,r.item?.sku||r.node.template_sku||'Pending',r.node.zone,r.node.quantity,r.item?.unit||'',currency,r.status,r.included?'Included':r.oneTime?'':r.total??'Unpriced',r.oneTime?r.total??'Unpriced':''].map(csvCell).join(','))).join('\n'),'text/csv')}/>}
 {tab==='commercials'&&<><DiscountRequest key={deal.id+'-'+deal.revision+'-'+role} deal={deal} role={role} dirty={dirty} onSaved={discountSaved}/><div className="ntt-commercials"><section className="ntt-panel"><h2>Prices & discounts</h2><div className="ntt-fields"><label>Contract term<select disabled={!editable} value={solution.term} onChange={e=>change({...solution,term:Number(e.target.value),nodes:solution.nodes.map(n=>({...n,commitment_months:(n.commitment_months||0)>Number(e.target.value)?0:n.commitment_months}))})}>{[12,24,36,60].map(n=><option key={n} value={n}>{n} months</option>)}</select></label></div><div className="ntt-price-hero"><span>Monthly recurring charges</span><strong>{money(totals.monthly)}</strong><p>Implementation {money(totals.setup)} · {solution.term}-month value {money(totals.contract)}</p><small>Taxes and variable consumption excluded. Subject to the agreed service scope.</small></div>{role!=='customer'&&<><details className="ntt-copy-details"><summary>Pricebook & policy</summary><p>{deal.pricing.pricebook}</p><p>Reservation rates are not supplied. Historical rates require confirmation.</p><p>Finance approval: discounts above 10% or below a line’s floor.</p></details>{editable&&solution.management?.profile!=='ntt_dpc'&&deal.pricing.pricebook!==(data.active_pricebook||'NTT-SOURCE-2026-10-08')&&<button disabled={busy||dirty} onClick={()=>void act(async()=>{await updateDeal(await api<Deal>('/deals/'+deal.id,{role,action:'reprice',revision:deal.revision}));setNotice('Current pricebook applied. Prior approvals reset.')})}>Apply current catalog prices</button>}<div className="ntt-table-wrap"><table><thead><tr><th>Component</th><th>Purchase option</th><th>Requested / unit</th><th>Floor / unit</th><th>Review</th></tr></thead><tbody>{solution.nodes.filter(n=>byId[n.sku]&&!includedCost(solution,n.id)).map(n=>{const i=byId[n.sku];const requested=unitPrice(i,n,solution.discount);return <tr key={n.id}><td>{n.label}</td><td><select aria-label={'Purchase option for '+n.label} disabled={!editable} value={n.commitment_months||0} onChange={e=>change({...solution,nodes:solution.nodes.map(c=>c.id===n.id?{...c,commitment_months:Number(e.target.value)}:c)})}><option value={0}>On demand</option>{Object.keys(i.reservation_rates||{}).map(t=><option key={t} value={t} disabled={Number(t)>solution.term}>{t}-month reserved</option>)}</select></td><td>{money(requested)}</td><td>{i.floor==null?'—':money(i.floor)}</td><td>{i.floor==null?'Floor pending':requested<i.floor?<span className="ntt-warning">Finance required</span>:'Within floor'}</td></tr>})}</tbody></table></div></>}</section><WorkflowOwners tracking={deal.tracking} onOpen={()=>setTab('reviews')}/></div><LifecyclePanel section="release" deal={deal} role={role} dirty={dirty} editable={editable} onApplied={updateDeal}/></>}
 {tab==='activity'&&<section className="ntt-panel"><div className="ntt-section-title"><div><h2>Activity</h2></div><button disabled={busy} onClick={()=>void act(async()=>{const next=await api<Deal>('/deals/'+deal.id+'?role='+role);setDeal(next)})}><RefreshCw size={14}/>Refresh</button></div>{deal.events?.length?deal.events.map((e,i)=><article className="ntt-event" key={i}><span className="ntt-event-dot"/><div><strong>{e.detail.message||label(e.action)}</strong><p>{label(e.role)} · Revision {e.revision} · {new Date(e.at).toLocaleString()}</p>{e.detail.note&&<blockquote>{e.detail.note}</blockquote>}{e.detail.sources?.map(s=><a key={s.url} href={s.url} target="_blank" rel="noreferrer">{s.title} ↗</a>)}</div></article>):<p>No activity loaded.</p>}</section>}
 </div>{assistant&&<aside className="ntt-assistant"><div className="ntt-assistant-header"><Sparkles size={19}/><div><strong>Solution Assistant</strong></div></div><div className="ntt-assistant-content"><button className="ntt-suggestion" onClick={()=>{setTab('requirements');setAssistant(false)}}>Continue designing together<ArrowRight size={13}/></button><button className="ntt-suggestion" onClick={()=>setTab('rules')}>Review applicable rules<ArrowRight size={13}/></button><h4>Similar approved solutions</h4>{similar.length?similar.map(d=><button className="ntt-suggestion" key={d.id} onClick={()=>void open(d.id)}>{d.solution.name}<ArrowRight size={13}/></button>):<p className="ntt-muted">No matching approved solutions.</p>}{answer&&<div className="ntt-assistant-answer">{answer}<AgentActivity receipt={answerReceipt}/></div>}{sources.map(s=><article className="ntt-source" key={s.url}><a href={s.url} target="_blank" rel="noreferrer">{s.title} ↗</a><p>{s.summary}</p></article>)}</div><div className="ntt-assistant-composer"><textarea aria-label="Ask the solution assistant" maxLength={1500} onKeyDown={e=>{if(e.key==='Enter'&&!e.shiftKey&&!e.nativeEvent.isComposing){e.preventDefault();if(!busy&&question.trim())void ask('assistant')}}} value={question} onChange={e=>setQuestion(e.target.value)} placeholder="Ask about this solution…" rows={3}/><div><button disabled={busy||!question.trim()} onClick={()=>ask('web')}><Globe size={14}/>Research web</button><button className="ntt-primary" disabled={busy||!question.trim()} onClick={()=>ask('assistant')}>{busy?<LoaderCircle size={14} className="ntt-spin"/>:<Send size={14}/>} {busy?'Thinking…':'Ask'}</button></div></div></aside>}</div>

 </>:<>
 <div className="ntt-page-title"><div><h1>{page==='opportunities'?'Opportunities':page==='approvals'?'My Work':'Service Catalog'}</h1></div>{page==='opportunities'&&editable&&<button type="button" className="ntt-primary" onClick={()=>navigate('start')}><Plus size={15}/>New Opportunity</button>}</div>
 {page==='opportunities'&&<Launchpad editable={editable} onSelect={navigate}/>}
 {page==='catalog'&&<div className="ntt-list-heading"><h2>Offerings</h2><div className="ntt-search"><Search size={15}/><input aria-label="Search catalog" value={search} onChange={e=>setSearch(e.target.value)} placeholder="Search offerings…"/></div></div>}
 {page==='catalog'?<TemplateLibrary templates={(data.builder?.sku_catalog_template||[]).filter(i=>`${i.sku} ${i.name} ${i.family}`.toLowerCase().includes(search.toLowerCase()))} role={role}/>:<OpportunityList busy={busy} key={page+'-'+role} deals={data.deals} role={role} approvals={page==='approvals'} onRefresh={()=>refresh(role)} onOpen={(id,destination)=>void open(id,destination)}/>}
 </>}
 </main>{creating&&data&&<div className="ntt-modal-backdrop"><form className="ntt-modal" onSubmit={e=>{e.preventDefault();void act(async()=>{const next=await api<Deal>('/deals',{...form,role,request_id:requestId});setCreating(false);setDeal(next);setSolution(next.solution);setTab('requirements');await refresh(role)})}}><small>NEW OPPORTUNITY</small><h2>New opportunity</h2><label>Customer<select value={form.customer_id} onChange={e=>setForm({...form,customer_id:e.target.value})}>{data.customers.map(c=><option key={c.id} value={c.id}>{c.name}</option>)}</select></label><label>Starting point<select value={form.source} onChange={e=>setForm({...form,source:e.target.value})}><option value="new">New environment</option><option value="cmdb">Existing customer · Import current inventory</option></select></label>{form.source==='cmdb'&&<p>ServiceNow sample inventory · Read-only baseline</p>}<label>Opportunity name<input required value={form.name} onChange={e=>setForm({...form,name:e.target.value})} placeholder="e.g. ERP modernization and recovery"/></label><label>Environment<select value={form.mode} onChange={e=>setForm({...form,mode:e.target.value})}><option value="hybrid">Hybrid · Shared & dedicated</option><option value="shared">Shared cloud</option><option value="dedicated">Dedicated infrastructure / GPU</option></select></label><label>What does the customer need?<textarea rows={4} value={form.brief} onChange={e=>setForm({...form,brief:e.target.value})}/></label><div className="ntt-actions"><button type="button" onClick={()=>setCreating(false)}>Cancel</button><button disabled={busy} className="ntt-primary">Create opportunity <ArrowRight size={15}/></button></div></form></div>}
 </div>
}
function CatalogCard({item}:{item:Item}){return <article className="ntt-catalog-card"><span className="ntt-pill">{item.category}</span><h3>{item.name}</h3><p>{catalogSpec(item)}</p><small>{item.tenancy==='both'?'Shared & dedicated':label(item.tenancy)}</small><footer><strong>{formatMoney(item.price,item.currency)}</strong><span>{item.unit}</span></footer><code>{item.sku}</code></article>}
