'use client';
import {useCallback,useEffect,useMemo,useState} from 'react';
import {Plus,LoaderCircle,FlaskConical,Send,Archive,X,ShieldCheck,CheckCircle2,Users,FileEdit,ArrowRight} from 'lucide-react';
import {api,label,type Snapshot,type Rule,type Role} from './types';
import {canPublishDraft,type Automation,type AuthoringState,type RuleDraft,type RuleTestReport,type RuleCondition,type ConditionSchema} from './rule-authoring-types';
import {EmptyState,FilterBar,MetricStrip,PageHeader,SectionCard,StatusBadge,type BadgeTone} from './ui';
import './rule-authoring.css';

const scopes=['all','shared','dedicated','hybrid','gpu','database','dr','backup','protection','immutable','licenses','managed','oracle','sap','openshift','openshift_virtualization','messaging','analytics'];
const kinds=['evidence','required','minimum','maximum','requires_sku','replication','backup_capacity','restore','host_resilience','managed_coverage','units','priced'];

function formatScope(scope:string){
 const upper:Record<string,string>={dr:'DR',gpu:'GPU',sap:'SAP',all:'All workloads'};
 return upper[scope.toLowerCase()]||label(scope);
}

export function executionLabel(metadata?:Automation|null,pending=false){
 if(!metadata)return pending?'Loading evaluator…':'Evaluator unavailable';
 if(metadata.mode==='deterministic')return metadata.supported?(metadata.partial?'Calculated · Partial coverage':'Calculated checks'):'Review required';
 return ({manual:'Manual review',reference:'Reference check',customer_confirmation:'Customer input',advisory:'Advisory'} as Record<string,string>)[metadata.mode]||'Evaluator unavailable';
}

export function testedScope(report?:RuleTestReport|null){
 return report?{dealIds:[...new Set(report.cases.filter(c=>c.kind==='deal').map(c=>c.id))],fixtureIds:[...new Set(report.cases.filter(c=>c.kind==='fixture').map(c=>c.id))]}:{dealIds:[],fixtureIds:['shared','dedicated','recovery']};
}

export function matchesTestedScope(report:RuleTestReport,dealIds:string[],fixtureIds:string[]){
 const tested=testedScope(report),same=(a:string[],b:string[])=>a.length===b.length&&a.every(id=>b.includes(id));
 return same(tested.dealIds,dealIds)&&same(tested.fixtureIds,fixtureIds);
}

export function RuleLibrary({data,role,onRefresh}:{data:Snapshot;role:Role;onRefresh:()=>Promise<void>}){
 const book=data.rulebook;
 const [library,setLibrary]=useState<AuthoringState|null>(null),[selected,setSelected]=useState<Rule|null>(null),[draft,setDraft]=useState<RuleDraft|null>(null),[report,setReport]=useState<RuleTestReport|null>(null);
 const [filter,setFilter]=useState(''),[category,setCategory]=useState('all'),[severityFilter,setSeverityFilter]=useState('all'),[busy,setBusy]=useState(''),[error,setError]=useState(''),[operation,setOperation]=useState<'upsert'|'retire'>('upsert'),[reason,setReason]=useState(''),[references,setReferences]=useState('[]');
 const [expectations,setExpectations]=useState<Record<string,string>>({});
 const [dealIds,setDealIds]=useState<string[]>([]),[fixtureIds,setFixtureIds]=useState<string[]>(['shared','dedicated','recovery']);

 const reload=useCallback(async()=>{try{setLibrary(await api<AuthoringState>('/rules/drafts?role='+role))}catch(e){setError((e as Error).message)}},[role]);
 useEffect(()=>{void reload()},[reload,book?.version]);
 useEffect(()=>{setSelected(null);setDraft(null);setReport(null)},[role]);

 const categories=useMemo(()=>book?Array.from(new Set(book.rules.map(r=>r.category))).sort():[],[book]);
 const filteredRules=useMemo(()=>book?book.rules.filter(r=>(category==='all'||r.category===category)&&(severityFilter==='all'||r.severity===severityFilter)&&`${r.id} ${r.name} ${r.category} ${r.owner||''}`.toLowerCase().includes(filter.toLowerCase())):[],[book,category,severityFilter,filter]);

 if(!book)return null;

 const canEdit=(rule:Rule)=>{const text=(rule.category+' '+rule.scope).toLowerCase(),finance=rule.kind==='discount'||text.includes('commercial');const assigned=finance?'finance':['priced','requires_sku','units'].includes(rule.kind)||['licens','oracle','vmware','openshift'].some(v=>text.includes(v))?'product':['replication','backup_capacity','restore','host_resilience','retained_backup','managed_coverage'].includes(rule.kind)||['managed','backup','recovery','protection'].some(v=>text.includes(v))?'delivery':'architect';return data.administrator||role===assigned||role==='architect'&&!finance};
 const edit=(rule:Rule,saved:RuleDraft|null=null,restoreScope=true)=>{setSelected(structuredClone(rule));setDraft(saved);setReport(saved?.report||null);setExpectations(saved?.report?.expectations||{});setOperation(saved?.operation||'upsert');setReason(saved?.reason||'');setReferences(JSON.stringify(rule.reference_records||[],null,2));setError('');if(restoreScope){const scope=testedScope(saved?.report);setDealIds(scope.dealIds);setFixtureIds(scope.fixtureIds)}};
 const changed=Boolean(selected&&(!draft||JSON.stringify(selected)!==JSON.stringify(draft.rule)||operation!==draft.operation||reason!==draft.reason||references!==JSON.stringify(draft.rule.reference_records||[],null,2)));
 const metadata=selected?library?.automation[selected.id]:null;
 const audit=library?.audit;
 const activeDrafts=library?.drafts.filter(d=>d.status==='draft')||[];
 const publishedHistory=library?.drafts.filter(d=>d.status==='published')||[];
 const scopeChanged=Boolean(report&&!matchesTestedScope(report,dealIds,fixtureIds));
 const savedCasesOutsideList=report?.cases.filter(c=>c.kind==='deal'&&!data.deals.some(d=>d.id===c.id))||[];

 const save=async()=>{
  if(!selected)return;setBusy('save');setError('');
  try{
   const refs=JSON.parse(references);
   if(!Array.isArray(refs))throw new Error('Reference records must be a JSON array.');
   const rule={...selected,...(refs.length?{reference_records:refs}:{})};
   if(!refs.length)delete rule.reference_records;
   const result=await api<{draft:RuleDraft}>('/rules',{action:'draft_save',role,base_version:book.version,operation,rule,rule_id:rule.id,reason,...(draft?{draft_id:draft.id,draft_revision:draft.revision}:{})});
   edit(result.draft.rule,result.draft,false);await reload();
  }catch(e){setError((e as Error).message)}finally{setBusy('')}
 };
 const test=async()=>{
  if(!draft)return;setBusy('test');setError('');
  try{
   const result=await api<{report:RuleTestReport}>('/rules',{action:'draft_test',role,draft_id:draft.id,draft_revision:draft.revision,deal_ids:dealIds,fixture_ids:fixtureIds,expectations:Object.fromEntries(Object.entries(expectations).filter(([key,value])=>value&&(fixtureIds.some(id=>key===`fixture:${id}`)||dealIds.some(id=>key===`deal:${id}`))))});
   setReport(result.report);await reload();
  }catch(e){setError((e as Error).message)}finally{setBusy('')}
 };
 const publish=async()=>{
  if(!draft||!report)return;setBusy('publish');setError('');
  try{
   await api('/rules',{action:'publish',role,draft_id:draft.id,draft_revision:draft.revision,report_id:report.id});
   await onRefresh();await reload();setSelected(null);setDraft(null);setReport(null);
  }catch(e){setError((e as Error).message)}finally{setBusy('')}
 };
 const toggle=(items:string[],key:string)=>items.includes(key)?items.filter(i=>i!==key):[...items,key];

 return (
  <>
   <PageHeader
    eyebrow={`POLICY · VERSION ${book.version}`}
    icon={<ShieldCheck size={18}/>}
    title="Rules"
    subtitle="Draft → Test → Publish — deterministic checks and human review gates governing solution approval."
    meta={<StatusBadge tone="info">Policy v{book.version}</StatusBadge>}
    actions={(data.administrator||['architect','product','finance','delivery'].includes(role))?(
     <button
      type="button"
      className="ntt-primary"
      onClick={()=>edit({id:'',name:'',category:role==='finance'?'commercial':role==='delivery'?'backup':'Custom',scope:role==='delivery'?'backup':'all',kind:role==='product'?'requires_sku':'evidence',owner:'',review_due:'',review_note:'',field:'',threshold:0,sku:'',severity:'blocking',enabled:true,question:'',rationale:'',source:'',basis:'configurable_default'})}
     >
      <Plus size={15}/>Add rule
     </button>
    ):undefined}
   />

   <MetricStrip
    items={[
     {label:'Published Rules',value:book.rules.length,detail:`${book.excluded_rule_ids?.length||0} outside target scope`,icon:<ShieldCheck size={15}/>,tone:'info'},
     {label:'Automated Checks',value:audit?audit.coverage.automated:'—',detail:audit?`${audit.coverage.partial} partial coverage`:'Deterministic evaluators',icon:<CheckCircle2 size={15}/>,tone:'ok'},
     {label:'Human Review Gates',value:audit?audit.coverage.human:'—',detail:audit?`${audit.coverage.reference} reference only`:'Manual sign-off required',icon:<Users size={15}/>,tone:'neutral'},
     {label:'Active Drafts',value:activeDrafts.length,detail:'Unpublished policy changes',icon:<FileEdit size={15}/>,tone:activeDrafts.length?'warning':'neutral'},
    ]}
   />

   {error&&!selected&&<p className="ntt-alert" role="alert">{error}</p>}

   {activeDrafts.length>0&&(
    <SectionCard
     flush
     title="Drafts"
     subtitle="Unpublished changes awaiting testing and explicit publication."
     badge={<StatusBadge tone="warning" dot>{activeDrafts.length} pending</StatusBadge>}
    >
     <div className="ntt-ui-table-wrap">
      <table className="ntt-ui-table ntt-ui-table-clickable">
       <thead>
        <tr>
         <th>Rule ID</th>
         <th>Rule Name</th>
         <th>Change Type</th>
         <th>Status</th>
         <th style={{width:44}}/>
        </tr>
       </thead>
       <tbody>
        {activeDrafts.map(d=>(
         <tr key={d.id} tabIndex={0} onClick={()=>edit(d.rule,d)} onKeyDown={e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();edit(d.rule,d)}}}>
          <td><span className="ntt-table-code">{d.rule_id}</span></td>
          <td>
           <div className="ntt-table-primary-text">
            <span className="ntt-table-primary-title">{d.rule.name}</span>
            {d.reason&&<span className="ntt-table-primary-sub">{d.reason}</span>}
           </div>
          </td>
          <td><StatusBadge tone="neutral">{d.operation==='retire'?'Retirement':'Policy edit'}</StatusBadge></td>
          <td>
           <StatusBadge tone={d.base_version!==book.version?'danger':d.report?'ok':'warning'} dot>
            {d.base_version!==book.version?'Rebase required':d.report?'Tested':'Draft'} · v{d.base_version}
           </StatusBadge>
          </td>
          <td style={{textAlign:'right'}}><span className="ntt-row-chevron" aria-hidden="true"><ArrowRight size={15}/></span></td>
         </tr>
        ))}
       </tbody>
      </table>
     </div>
    </SectionCard>
   )}

   <SectionCard
    flush
    title="Published Policy Rules"
    badge={<StatusBadge tone="neutral">{filteredRules.length} of {book.rules.length}</StatusBadge>}
   >
    <FilterBar
     search={{
      value:filter,
      onChange:setFilter,
      placeholder:'Search rule ID, topic or owner…',
      ariaLabel:'Search rules',
     }}
     meta={`${book.rules.length} published rules · ${book.excluded_rule_ids?.length||0} outside target scope`}
     actions={
      <>
       <select aria-label="Area" value={category} onChange={e=>setCategory(e.target.value)}>
        <option value="all">All areas</option>
        {categories.map(c=><option key={c} value={c}>{label(c)}</option>)}
       </select>
       <select aria-label="Severity" value={severityFilter} onChange={e=>setSeverityFilter(e.target.value)}>
        <option value="all">All severities</option>
        <option value="blocking">Blocking</option>
        <option value="warning">Warning</option>
        <option value="info">Advisory</option>
       </select>
      </>
     }
    />

    {filteredRules.length>0?(
     <div className="ntt-ui-table-wrap">
      <table className="ntt-ui-table ntt-ui-table-clickable">
       <thead>
        <tr>
         <th>Rule ID</th>
         <th>Rule &amp; Scope</th>
         <th>Area</th>
         <th>Severity</th>
         <th>Evaluator</th>
         <th>Owner &amp; Review</th>
         <th style={{width:44}}/>
        </tr>
       </thead>
       <tbody>
        {filteredRules.map(r=>{
         const isRef=Boolean(book.excluded_rule_ids?.includes(r.id));
         const tone:BadgeTone=isRef||!r.enabled?'neutral':r.severity==='blocking'?'danger':r.severity==='warning'?'warning':'info';
         const sevText=isRef?'Reference only':r.enabled?label(r.severity):'Inactive';
         const evalText=r.definition?executionLabel(library?.automation[r.id],!library):library?.automation[r.id]?executionLabel(library.automation[r.id]):label(r.kind);
         return (
          <tr key={r.id} tabIndex={0} onClick={()=>edit(r)} onKeyDown={e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();edit(r)}}}>
           <td><span className="ntt-table-code">{r.id}</span></td>
           <td>
            <div className="ntt-table-primary-text">
             <span className="ntt-table-primary-title">{r.name}</span>
             <span className="ntt-table-primary-sub">Scope: {formatScope(r.scope)} · Policy v{book.version}</span>
            </div>
           </td>
           <td><StatusBadge tone="neutral">{label(r.category)}</StatusBadge></td>
           <td><StatusBadge tone={tone} dot>{sevText}</StatusBadge></td>
           <td style={{color:'var(--ntt-ink-2)',fontSize:12.5}}>{evalText}</td>
           <td>
            <div className="ntt-stage-cell">
             <strong>{r.owner||'Unassigned'}</strong>
             {r.review_due&&<small style={{whiteSpace:'nowrap'}}>Review {r.review_due}</small>}
            </div>
           </td>
           <td style={{textAlign:'right'}}><span className="ntt-row-chevron" aria-hidden="true"><ArrowRight size={15}/></span></td>
          </tr>
         );
        })}
       </tbody>
      </table>
     </div>
    ):(
     <EmptyState
      icon={<ShieldCheck size={22}/>}
      title="No matching rules"
      description="Clear the search filter or select All areas to view all published rules."
      action={<button type="button" onClick={()=>{setFilter('');setCategory('all');setSeverityFilter('all')}}>Clear filters</button>}
     />
    )}
   </SectionCard>

   <div style={{display:'grid',gap:10}}>
    {audit&&(
     <SectionCard>
      <details className="ntt-copy-details" style={{margin:0}}>
       <summary>Rule coverage · {audit.coverage.automated} automated · {audit.coverage.partial} partial · {audit.coverage.human} human review · {audit.coverage.reference} reference</summary>
       <div style={{display:'flex',flexWrap:'wrap',gap:8,marginTop:10}}>
        {audit.items.map(item=>(
         <button type="button" key={item.id} onClick={()=>{const rule=book.rules.find(r=>r.id===item.id);if(rule)edit(rule)}}>
          {item.id} · {item.actions.join(' · ')}
         </button>
        ))}
       </div>
      </details>
     </SectionCard>
    )}
    <SectionCard>
     <details className="ntt-copy-details" style={{margin:0}}>
      <summary>Publication history ({publishedHistory.length})</summary>
      {publishedHistory.length>0?publishedHistory.map(d=>(
       <p key={d.id}><b>v{d.published_version} · {d.rule_id}</b> {d.operation==='retire'?'Retired':'Published'} · {d.created_by} · {new Date(d.created_at).toLocaleDateString()}</p>
      )):<p className="ntt-muted" style={{marginTop:8}}>No recent publications recorded in this view.</p>}
     </details>
    </SectionCard>
   </div>

   {selected&&(
    <div className="ntt-modal-backdrop">
     <section className="ntt-modal ntt-rule-modal ntt-rule-editor" role="dialog" aria-modal="true" aria-labelledby="rule-editor-title">
      <header>
       <div>
        <small className="ntt-eyebrow">{draft?'EDITING DRAFT '+draft.revision:'NEW UNSAVED DRAFT'} · PUBLISHED POLICY V{book.version}</small>
        <h2 id="rule-editor-title">{selected.name||'Add a rule'}</h2>
       </div>
       <button type="button" aria-label="Close rule editor" disabled={!!busy} onClick={()=>setSelected(null)}><X size={18}/></button>
      </header>
      <div className="ntt-rule-draft-banner" role="note"><strong>Draft mode:</strong> Changes stay in draft until tested and explicitly published. Active Policy v{book.version} is unaffected while editing.</div>
      <fieldset disabled={!!busy||!canEdit(selected)}>
       <div className="ntt-fields">
        <label>Action<select value={operation} disabled={selected.id==='F01'||!book.rules.some(r=>r.id===selected.id)} onChange={e=>setOperation(e.target.value as 'upsert'|'retire')}><option value="upsert">Edit rule</option><option value="retire">Retire rule</option></select></label>
        <label>Rule ID<input value={selected.id} disabled={!!draft||book.rules.some(r=>r.id===selected.id)} onChange={e=>setSelected({...selected,id:e.target.value.toUpperCase()})}/></label>
       </div>
       {operation==='retire'?<label>Retirement reason<textarea minLength={15} maxLength={2000} value={reason} onChange={e=>setReason(e.target.value)}/></label>:<>
        <label>Name<input maxLength={200} value={selected.name} onChange={e=>setSelected({...selected,name:e.target.value})}/></label>
        <div className="ntt-fields"><label>Named owner<input value={selected.owner||''} maxLength={160} onChange={e=>setSelected({...selected,owner:e.target.value})}/></label><label>Next policy review<input type="date" value={selected.review_due||''} onChange={e=>setSelected({...selected,review_due:e.target.value})}/></label></div>
        <div className="ntt-fields"><label>Applies to<select value={selected.scope} disabled={!!selected.definition} onChange={e=>setSelected({...selected,scope:e.target.value})}>{Array.from(new Set([...scopes,selected.scope])).map(s=><option key={s} value={s}>{formatScope(s)}</option>)}</select></label><label>Evaluator{selected.definition?<input readOnly aria-label="Rule evaluator" value={book.excluded_rule_ids?.includes(selected.id)?'Reference only':executionLabel(metadata,!library)}/>:<select value={selected.kind} disabled={selected.id==='F01'} onChange={e=>setSelected({...selected,kind:e.target.value})}>{Array.from(new Set([...kinds,selected.kind])).map(k=><option key={k} value={k}>{label(k)}</option>)}</select>}</label></div>
        {metadata?.coverage&&<p className="ntt-rule-adapter">{metadata.coverage}</p>}{metadata&&<p className="ntt-rule-adapter">{executionLabel(metadata)}{metadata.adapter?' · '+metadata.adapter:''}</p>}
        <details className="ntt-copy-details"><summary>Applicability filters</summary><p>Additional typed filters narrow the rule’s scope.</p><fieldset disabled={selected.id==='F01'}>{library&&<ConditionEditor value={selected.condition} schema={library.condition_schema} onChange={condition=>{const next={...selected};if(condition)next.condition=condition;else delete next.condition;setSelected(next)}}/>}</fieldset></details>
        {!!metadata?.parameter_schema.length&&<section className="ntt-rule-parameters"><h3>Calculation parameters</h3><div className="ntt-fields">{metadata.parameter_schema.map(p=><label key={p.key}>{p.label} <small>{p.unit}</small><input type="number" min={p.minimum} max={p.maximum} step={p.type==='integer'?1:'any'} value={selected.execution_parameters?.[p.key]===null?'':selected.execution_parameters?.[p.key]??p.default??''} onChange={e=>setSelected({...selected,execution_parameters:{...selected.execution_parameters,[p.key]:e.target.value===''?null:Number(e.target.value)}})}/></label>)}</div></section>}
        {['required','minimum','maximum'].includes(selected.kind)&&<label>Input<select value={selected.field} onChange={e=>setSelected({...selected,field:e.target.value})}><option value="">Select input</option>{selected.kind==='required'&&data.questions.map(q=><option key={q.key} value={q.key}>{q.label}</option>)}{Object.entries(data.fact_fields).filter(([,v])=>selected.kind==='required'||v[1]==='number').map(([k,v])=><option key={k} value={k}>{v[0]}</option>)}</select></label>}
        {['minimum','maximum','discount'].includes(selected.kind)&&<label>Threshold<input type="number" min={0} step="any" value={selected.threshold} onChange={e=>setSelected({...selected,threshold:Number(e.target.value)})}/></label>}
        {selected.kind==='requires_sku'&&<label>Required catalog item<select value={selected.sku} onChange={e=>setSelected({...selected,sku:e.target.value})}><option value="">Select item</option>{data.catalog.map(i=><option key={i.id} value={i.id}>{i.name}</option>)}</select></label>}
        <div className="ntt-fields"><label>Severity<select value={selected.severity} onChange={e=>setSelected({...selected,severity:e.target.value})}><option value="blocking">Blocking</option><option value="warning">Warning</option><option value="info">Advisory</option></select></label><label>State<select value={String(selected.enabled)} disabled={selected.id==='F01'} onChange={e=>setSelected({...selected,enabled:e.target.value==='true'})}><option value="true">Active</option><option value="false">Inactive</option></select></label></div>
        <label>Required by<select disabled={selected.id==='F01'} value={selected.gate_stage||'review'} onChange={e=>setSelected({...selected,gate_stage:e.target.value})}><option value="design">Design</option><option value="review">Review</option><option value="release">Release</option></select></label>
        <label>Question when information is missing<textarea value={selected.question} onChange={e=>setSelected({...selected,question:e.target.value})}/></label><label>Rationale<textarea rows={2} value={selected.rationale} onChange={e=>setSelected({...selected,rationale:e.target.value})}/></label><label>Source and version<input value={selected.source} onChange={e=>setSelected({...selected,source:e.target.value})}/></label><label>Policy review reference<textarea rows={2} value={selected.review_note||''} onChange={e=>setSelected({...selected,review_note:e.target.value})}/></label>
        <details className="ntt-copy-details"><summary>Reusable reference records · {selected.reference_records?.length||0}</summary><p>Scope, source, review date and expiry are required. Reuse is currently supported for OpenShift guest and backup compatibility (OCV-003 / OCV-009). Other records remain review references.</p><textarea aria-label="Scoped reference records JSON" rows={9} spellCheck={false} value={references} onChange={e=>setReferences(e.target.value)}/><small>Fields: id, source, reviewed_on, expires_on, scope: target, regions; optional profile, platform_version, backup_product, backup_version, guest_os, max_hosts, max_vms.</small></details>
        {selected.definition&&<details className="ntt-copy-details"><summary>Source definition</summary><p><b>When:</b> {selected.definition.when}</p><p><b>Then:</b> {selected.definition.then}</p>{selected.definition.verify_before_production&&<p className="ntt-warning">{selected.definition.verify_before_production}</p>}<pre>{JSON.stringify(selected.parameter_values||{},null,2)}</pre></details>}
       </>}
      </fieldset>
      {error&&<p className="ntt-alert" role="alert">{error}</p>}
      {canEdit(selected)&&<div className="ntt-rule-stage"><div className="ntt-actions"><button type="button" disabled={!!busy||(!changed&&draft?.base_version===book.version)} onClick={()=>void save()}>{busy==='save'?<LoaderCircle className="ntt-spin" size={15}/>:null}Save draft</button><small>Published policy is unchanged.</small></div>
       {draft&&<section className="ntt-panel"><h3>Expected outcomes</h3><div className="ntt-rule-test-selection">{[...fixtureIds.map(id=>({key:`fixture:${id}`,name:library?.fixtures.find(f=>f.id===id)?.name||id})),...dealIds.map(id=>({key:`deal:${id}`,name:data.deals.find(d=>d.id===id)?.solution.name||id}))].map(c=><label key={c.key}>{c.name}<select value={expectations[c.key]||''} disabled={!!busy} onChange={e=>{setExpectations(x=>({...x,[c.key]:e.target.value}));setReport(null)}}><option value="">Choose expected result</option><option value="satisfied">Pass</option><option value="violated">Fail</option><option value="unknown">Missing evidence</option><option value="not_applicable">Not applicable</option></select></label>)}</div></section>}
       {draft&&<><details className="ntt-copy-details" open={!report}><summary>Test scope · {fixtureIds.length+dealIds.length} cases</summary><div className="ntt-rule-test-selection">{library?.fixtures.map(f=><label key={f.id}><input type="checkbox" disabled={!!busy} checked={fixtureIds.includes(f.id)} onChange={()=>setFixtureIds(toggle(fixtureIds,f.id))}/>{f.name}</label>)}{data.deals.map(d=><label key={d.id}><input type="checkbox" disabled={!!busy} checked={dealIds.includes(d.id)} onChange={()=>setDealIds(toggle(dealIds,d.id))}/>{d.solution.name} · revision {d.revision}</label>)}{savedCasesOutsideList.map(c=><label key={c.id}><input type="checkbox" disabled={!!busy} checked={dealIds.includes(c.id)} onChange={()=>setDealIds(toggle(dealIds,c.id))}/>{c.name} · tested revision {c.revision}</label>)}</div>{scopeChanged&&<small>Selection changed. Run the test again before publishing.</small>}</details><button type="button" disabled={!!busy||changed||draft.base_version!==book.version||fixtureIds.length+dealIds.length<1||fixtureIds.length+dealIds.length>10} onClick={()=>void test()}>{busy==='test'?<LoaderCircle className="ntt-spin" size={15}/>:<FlaskConical size={15}/>}Test draft</button></>}
       {report&&<RuleImpact report={report} stale={changed||scopeChanged||draft?.base_version!==book.version}/>}
       {report&&<div className="ntt-rule-publish"><p>{report.affected_deals?.length||0} opportunities need renewed review. Other approvals remain unchanged.</p><button type="button" className="ntt-primary" disabled={!!busy||!canPublishDraft(draft,report,book.version,changed||scopeChanged)} onClick={()=>void publish()}>{busy==='publish'?<LoaderCircle className="ntt-spin" size={15}/>:operation==='retire'?<Archive size={15}/>:<Send size={15}/>}Publish {operation==='retire'?'retirement':'version '+(book.version+1)}</button></div>}
      </div>}
     </section>
    </div>
   )}
  </>
 );
}

export function RuleImpact({report,stale=false}:{report:RuleTestReport;stale?:boolean}){
 return <section className="ntt-rule-impact"><h3>Test results {stale&&<span className="ntt-pill">Retest required</span>}</h3><small>{report.changed_cases} of {report.cases.length} cases changed · {report.binding.evaluator_version}</small>{report.publication_issue&&<p className="ntt-warning">{report.publication_issue}</p>}{report.affected_deals?.map(d=><p key={d.id}><b>{d.name}</b> · Review required · {d.rule_ids.join(', ')}</p>)}{report.cases.map(c=><details key={c.kind+c.id}><summary>{c.name}<span>{c.changes.length} rule changes</span></summary><div className="ntt-rule-counts">{['satisfied','violated','unknown','not_applicable'].map(s=><span key={s}>{label(s)}: {c.before[s]||0} → {c.after[s]||0}</span>)}</div>{c.changes.map(change=><article key={change.rule_id}><b>{change.rule_id}</b><small>Technical: {label(change.before?.status||'absent')} → {label(change.after?.status||'retired')}</small><p>Review gate: {label(change.before?.gate_status||change.before?.status||'absent')} → {label(change.after?.gate_status||change.after?.status||'retired')}</p><small>{change.after?.finding||'Removed from the active policy.'}</small>{!!change.after?.missing.length&&<p>Missing: {change.after.missing.map(label).join(', ')}</p>}</article>)}</details>)}</section>;
}

function ConditionEditor({value,schema,onChange,depth=1}:{value?:RuleCondition;schema:ConditionSchema;onChange:(v?:RuleCondition)=>void;depth?:number}){
 const leaf=()=>({field:schema.fields[0].id,op:'equals' as const,value:schema.fields[0].values[0]});
 if(!value)return <button type="button" onClick={()=>onChange(leaf())}>Add filter</button>;
 if('conditions' in value)return <fieldset className="ntt-rule-condition"><legend>Match <select aria-label="Condition grouping" value={value.op} onChange={e=>onChange({...value,op:e.target.value as 'all'|'any'})}><option value="all">all</option><option value="any">any</option></select></legend>{value.conditions.map((child,index)=><ConditionEditor key={index} value={child} schema={schema} depth={depth+1} onChange={next=>{const children=value.conditions.flatMap((item,i)=>i===index?(next?[next]:[]):[item]);onChange(children.length?{...value,conditions:children}:undefined)}}/>)}{value.conditions.length<10&&<button type="button" onClick={()=>onChange({...value,conditions:[...value.conditions,leaf()]})}>Add filter</button>}<button type="button" onClick={()=>onChange(undefined)}>Clear group</button></fieldset>;
 const field=schema.fields.find(f=>f.id===value.field)||schema.fields[0];
 return <div className="ntt-rule-condition-row"><select aria-label="Condition field" value={field.id} onChange={e=>{const f=schema.fields.find(x=>x.id===e.target.value)!;onChange({field:f.id,op:'equals',value:f.values[0]})}}>{schema.fields.map(f=><option key={f.id} value={f.id}>{f.label}</option>)}</select><select aria-label="Condition operator" value={value.op} onChange={e=>onChange({...value,op:e.target.value as 'equals'|'in',value:e.target.value==='in'?[Array.isArray(value.value)?value.value[0]:value.value]:Array.isArray(value.value)?value.value[0]:value.value})}><option value="equals">is</option><option value="in">is one of</option></select><select aria-label="Condition value" multiple={value.op==='in'} value={value.op==='in'?(Array.isArray(value.value)?value.value:[value.value]).map(String):String(value.value)} onChange={e=>{const parse=(v:string)=>field.type==='boolean'?v==='true':v;onChange({...value,value:value.op==='in'?Array.from(e.target.selectedOptions,o=>parse(o.value)):parse(e.target.value)})}}>{field.values.map(v=><option key={String(v)} value={String(v)}>{typeof v==='boolean'?(v?'Yes':'No'):label(v)}</option>)}</select>{depth<4&&<button type="button" onClick={()=>onChange({op:'all',conditions:[value,leaf()]})}>Group</button>}<button type="button" aria-label="Remove filter" onClick={()=>onChange(undefined)}><X size={14}/></button></div>;
}
