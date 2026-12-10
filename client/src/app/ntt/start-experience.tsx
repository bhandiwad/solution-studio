'use client';
import {useRef,useState} from 'react';
import {ArrowRight,MessageSquare,Layers3,FileSearch,Check,Network,LoaderCircle,ServerCog,Cloud,Building2,Upload,ShieldCheck,CheckCircle2} from 'lucide-react';
import VoiceInput from './voice-input';
import dynamic from 'next/dynamic';
import PanelLoading from './panel-loading';
import {EmptyState,FilterBar,PageHeader,SectionCard,StatusBadge} from './ui';
const ArchitectureCanvas=dynamic(()=>import('./canvas'),{loading:PanelLoading,ssr:false});
import {api,money,environmentName,catalogSpec,type Snapshot,type Role,type Deal,type Solution,type Item} from './types';

export type Blueprint={id:string;version:number;name:string;category:string;description:string;mode:string;source:string;vms:number;storage:number;flow:string[];includes:string[];excludes:string[];questions:string[]};
export type StartRequest={entry_intent?:'migration';migration_target?:'ntt_dpc'|'ntt_shared'|'aws'|'azure'|'gcp';target?:string;name:string;customer_id:string;mode:string;brief:string;source:string;request_id:string;template_id?:string;template_version?:number;parameters?:Record<string,string|number>};

function FlowSteps({steps}:{steps:string[]}){
 return (
  <div className="ntt-blueprint-steps" aria-label={'Architecture: '+steps.join(' → ')}>
   {steps.map((step,index)=>(
    <span className="ntt-blueprint-step" key={step}>
     <span>{step}</span>
     {index<steps.length-1&&<ArrowRight size={12} aria-hidden="true"/>}
    </span>
   ))}
  </div>
 );
}

export default function StartExperience({kind,data,role,busy,onBack,onCreate}:{kind:'start'|'templates'|'migration';data:Snapshot;role:Role;busy:boolean;onBack:()=>void;onCreate:(p:StartRequest)=>Promise<void>}){
 const [selected,setSelected]=useState<Blueprint|null>(null),[category,setCategory]=useState('All'),[query,setQuery]=useState(''),[brief,setBrief]=useState(''),[metadata,setMetadata]=useState(false),[customer,setCustomer]=useState(data.customers[0]?.id||''),[name,setName]=useState(''),[source,setSource]=useState('new'),[mode,setMode]=useState('shared'),[parameters,setParameters]=useState<Record<string,string|number>>({}),[preview,setPreview]=useState<{solution:Solution;pricing:Deal['pricing'];catalog?:Item[]}|null>(null),[loading,setLoading]=useState(false),[error,setError]=useState('');
 const [target,setTarget]=useState('openshift_virtualization');
 const [migrationTarget,setMigrationTarget]=useState<NonNullable<StartRequest['migration_target']>>('ntt_dpc');
 const request=useRef(''),previewSequence=useRef(0);
 const templates=data.solution_templates||[];
 const editable=['sales','architect'].includes(role);

 const configure=(b:Blueprint)=>{
  previewSequence.current++;
  setSelected(b);
  setName(b.name);
  setPreview(null);
  setError('');
  setSource(b.source);
  setMode(b.mode);
  setParameters({
   region:'Mumbai',
   recovery_region:'Bengaluru',
   ...(b.vms?{vm_count:b.vms,vm_size:'vm-m'}:{}),
   ...(b.storage?{storage_tb:b.storage}:{}),
   ...(b.id==='gpu'?{gpu_count:2}:{}),
   ...(b.id==='kubernetes'?{workers:3}:{}),
   ...(b.id==='expand-estate'?{additional_vms:4,additional_tb:2,commitment:12}:{}),
  });
  request.current=crypto.randomUUID();
 };
 const invalidate=()=>{previewSequence.current++;setPreview(null);setError('');request.current=crypto.randomUUID()};
 const parameter=(k:string,v:string|number)=>{invalidate();setParameters(p=>({...p,[k]:v}))};
 const payload=():StartRequest=>({target,name:name.trim()||'Cloud solution',customer_id:customer,brief,mode,source,request_id:request.current||crypto.randomUUID(),...(selected?{template_id:selected.id,template_version:selected.version,parameters}:{})});
 const inspect=async()=>{
  const sequence=++previewSequence.current;
  setLoading(true);
  setError('');
  try{
   const result=await api<{solution:Solution;pricing:Deal['pricing'];catalog?:Item[]}>('/templates/preview',{...payload(),role});
   if(sequence===previewSequence.current)setPreview(result);
  }catch(e){
   if(sequence===previewSequence.current)setError((e as Error).message);
  }finally{
   setLoading(false);
  }
 };

 const customerFields=(
  <div className="ntt-fields">
   <label>
    Customer
    <select value={customer} onChange={e=>{invalidate();setCustomer(e.target.value)}}>
     {data.customers.map(c=><option key={c.id} value={c.id}>{c.name}</option>)}
    </select>
   </label>
   <label>
    Opportunity name
    <input maxLength={120} value={name} onChange={e=>{invalidate();setName(e.target.value)}} placeholder="Name this opportunity"/>
   </label>
  </div>
 );

 if(kind==='migration'){
  const nttTargets=[
   ['ntt_dpc','NTT Dedicated Private Cloud','OpenShift Virtualization · dedicated hosts',Building2],
   ['ntt_shared','NTT Shared Cloud','Managed virtual machines · shared tenancy',Layers3],
  ] as const;
  const publicTargets=[
   ['aws','AWS','Public cloud target',Cloud],
   ['azure','Azure','Public cloud target',Cloud],
   ['gcp','Google Cloud','Public cloud target',Cloud],
  ] as const;

  return (
   <div className="ntt-entry">
    <PageHeader
     back={{label:'Back to Solution Studio',onClick:onBack}}
     eyebrow="MIGRATION ASSESSMENT"
     icon={<ServerCog size={18}/>}
     title="Plan Your Move From VMware"
     subtitle="Import your vSphere estate via RVTools, compare platform licensing and build a reviewed target architecture."
    />
    <div className="ntt-migration-layout">
     <SectionCard
      title="Migration Setup"
      subtitle="Choose the customer, opportunity name and target cloud platform before uploading RVTools."
     >
      <div className="ntt-source-banner">
       <span className="ntt-source-banner-icon" aria-hidden="true"><ServerCog size={20}/></span>
       <div className="ntt-source-banner-body">
        <span className="ntt-ui-eyebrow">Source Estate</span>
        <strong>VMware vSphere</strong>
        <small>RVTools workbook import (vInfo, vHost, vDatastore, vNetwork)</small>
       </div>
       <StatusBadge tone="info" icon={<Upload size={12}/>}>RVTools intake</StatusBadge>
      </div>

      {customerFields}

      <fieldset className="ntt-target-section">
       <legend>Choose your target platform</legend>
       <p className="ntt-target-group-label">NTT Managed Cloud</p>
       <div className="ntt-target-grid primary">
        {nttTargets.map(([value,title,description,Icon])=>{
         const active=migrationTarget===value;
         return (
          <label key={value} className={`ntt-target-card${active?' selected':''}`}>
           <input type="radio" name="migration-target" value={value} checked={active} disabled={busy||!editable} onChange={()=>setMigrationTarget(value)}/>
           <span className="ntt-target-card-icon" aria-hidden="true"><Icon size={17}/></span>
           <span className="ntt-target-card-copy">
            <strong>{title}</strong>
            <small>{description}</small>
           </span>
           {active&&<CheckCircle2 size={17} className="ntt-target-card-check" aria-hidden="true"/>}
          </label>
         );
        })}
       </div>

       <p className="ntt-target-group-label secondary">Hyperscaler / Public Cloud</p>
       <div className="ntt-target-grid public">
        {publicTargets.map(([value,title,description,Icon])=>{
         const active=migrationTarget===value;
         return (
          <label key={value} className={`ntt-target-card${active?' selected':''}`}>
           <input type="radio" name="migration-target" value={value} checked={active} disabled={busy||!editable} onChange={()=>setMigrationTarget(value)}/>
           <span className="ntt-target-card-icon" aria-hidden="true"><Icon size={17}/></span>
           <span className="ntt-target-card-copy">
            <strong>{title}</strong>
            <small>{description}</small>
           </span>
           {active&&<CheckCircle2 size={17} className="ntt-target-card-check" aria-hidden="true"/>}
          </label>
         );
        })}
       </div>
      </fieldset>

      <div className="ntt-actions" style={{justifyContent:'flex-end',paddingTop:14,borderTop:'1px solid #edf2f7',marginTop:18}}>
       <button type="button" onClick={onBack}>Cancel</button>
       <button
        type="button"
        className="ntt-primary"
        disabled={busy||!editable||!customer||!name.trim()}
        onClick={()=>{
         request.current ||= crypto.randomUUID();
         void onCreate({
          name:name.trim(),
          customer_id:customer,
          mode:migrationTarget==='ntt_dpc'?'dedicated':'shared',
          target:migrationTarget.startsWith('ntt_')?'openshift_virtualization':migrationTarget,
          brief:'Assess the existing VMware estate for migration.',
          source:'new',
          request_id:request.current,
          entry_intent:'migration',
          migration_target:migrationTarget,
         });
        }}
       >
        {busy?<LoaderCircle className="ntt-spin" size={15}/>:<Upload size={15}/>}
        Continue to Estate Import
        <ArrowRight size={15}/>
       </button>
      </div>
     </SectionCard>

     <SectionCard
      title="From Estate to Proposal"
      subtitle="Structured five-stage migration journey"
     >
      <div className="ntt-migration-steps">
       {[
        ['1','Estate Intake','Import RVTools workloads, clusters, storage and source hosts.'],
        ['2','Assessment & Savings','Review readiness checks and VMware licensing comparisons.'],
        ['3','Target Architecture','Generate primary and DR topology with zone segregation.'],
        ['4','Bill of Materials','Validate SKU coverage, unit rates and unpriced exceptions.'],
        ['5','Stakeholder Review','Route for Architecture, Product, Finance and Delivery approval.'],
       ].map(([num,title,detail])=>(
        <div className="ntt-migration-step" key={num}>
         <span className="ntt-migration-step-num">{num}</span>
         <div>
          <strong>{title}</strong>
          <small>{detail}</small>
         </div>
        </div>
       ))}
      </div>
      <p className="ntt-migration-footnote">
       <ShieldCheck size={14} style={{display:'inline',verticalAlign:'text-bottom',marginRight:5}}/>
       Source licensing assumptions remain separate from the target commercial quote.
      </p>
     </SectionCard>
    </div>
   </div>
  );
 }

 if(kind==='start'){
  return (
   <div className="ntt-entry">
    <PageHeader
     back={{label:'Back to Solution Studio',onClick:onBack}}
     eyebrow="DESIGN TOGETHER"
     icon={<MessageSquare size={18}/>}
     title="What Would You Like to Build?"
     subtitle="Describe the customer requirement in plain language or voice to draft an initial cloud architecture and BoM."
    />
    <SectionCard title="Starting Requirement" subtitle="You can refine components, sizing, DR and backup interactively in Design Together.">
     <div className="ntt-start-composer">
      <label htmlFor="starting-brief">Describe your requirement</label>
      <textarea
       id="starting-brief"
       aria-label="Starting requirement"
       maxLength={5000}
       rows={5}
       value={brief}
       onChange={e=>setBrief(e.target.value)}
       placeholder="For example: I need 10 VMs, 1 TB storage and backup. No DR."
      />
      <div className="ntt-start-compose-actions">
       <VoiceInput role={role} disabled={busy||!editable} onTranscript={t=>setBrief(v=>(v+' '+t).trim().slice(0,5000))}/>
      </div>
      {!brief&&(
       <div className="ntt-example-prompts">
        {[
         ['VMs & backup','10 VMs, 1 TB storage and backup. No DR.'],
         ['Kubernetes','A Kubernetes platform for our container applications.'],
         ['Expand an environment','Add capacity to our existing customer environment.'],
        ].map(([title,text])=>(
         <button type="button" key={title} onClick={()=>setBrief(text)}>{title}<ArrowRight size={14}/></button>
        ))}
       </div>
      )}
      <details className="ntt-copy-details">
       <summary>Planning defaults</summary>
       <p>NTT-managed · OpenShift Virtualization · 4 vCPU / 16 GiB per unspecified VM. Confirm or change in the design.</p>
      </details>
      {metadata?(
       <div style={{marginTop:14,display:'grid',gap:12}}>
        {customerFields}
        <div className="ntt-fields">
         <label>
          Target platform
          <select value={target} onChange={e=>setTarget(e.target.value)}>
           {[['openshift_virtualization','NTT Dedicated Private Cloud'],['aws','AWS'],['azure','Azure'],['gcp','GCP']].map(([v,l])=><option key={v} value={v}>{l}</option>)}
          </select>
         </label>
         <label>
          Starting estate
          <select value={source} onChange={e=>setSource(e.target.value)}>
           <option value="new">New environment</option>
           <option value="cmdb">Change current customer environment</option>
          </select>
         </label>
         <label>
          Environment
          <select value={mode} onChange={e=>setMode(e.target.value)}>
           <option value="shared">Shared cloud</option>
           <option value="dedicated">Dedicated infrastructure</option>
           <option value="hybrid">Hybrid shared and dedicated</option>
          </select>
         </label>
        </div>
        {source==='cmdb'&&<p className="ntt-muted">ServiceNow sample inventory · Read-only baseline</p>}
        <div className="ntt-actions" style={{justifyContent:'flex-end'}}>
         <button type="button" onClick={()=>setMetadata(false)}>Edit Requirement</button>
         <button type="button" className="ntt-primary" disabled={busy||!brief.trim()||!name.trim()||!editable} onClick={()=>void onCreate(payload())}>
          {busy?<LoaderCircle className="ntt-spin" size={15}/>:<ArrowRight size={15}/>}
          Create Opportunity
         </button>
        </div>
       </div>
      ):(
       <div className="ntt-actions" style={{justifyContent:'flex-end'}}>
        <button type="button" className="ntt-primary" disabled={!brief.trim()||!editable} onClick={()=>{setMetadata(true);request.current=crypto.randomUUID()}}>
         Continue
         <ArrowRight size={15}/>
        </button>
       </div>
      )}
     </div>
    </SectionCard>
   </div>
  );
 }

 const categories=['All',...Array.from(new Set(templates.map(t=>t.category)))];
 const filtered=templates.filter(b=>(category==='All'||b.category===category)&&`${b.name} ${b.description} ${b.includes.join(' ')}`.toLowerCase().includes(query.toLowerCase()));

 if(selected){
  return (
   <div className="ntt-entry">
    <PageHeader
     back={{label:'All Solution Templates',onClick:()=>{setSelected(null);invalidate()}}}
     eyebrow={`${selected.category.toUpperCase()} · VERSION ${selected.version}`}
     icon={<Layers3 size={18}/>}
     title={selected.name}
     subtitle={selected.description}
     meta={<StatusBadge tone="info">{environmentName(selected.mode)}</StatusBadge>}
    />
    <div style={{marginBottom:14}}>
     <FlowSteps steps={selected.flow}/>
    </div>
    <div className="ntt-template-detail">
     <SectionCard title="Scope & Assumptions" subtitle="Draft blueprint — sizing, pricing and approvals remain pending until configured.">
      <div className="ntt-fields">
       <div>
        <h3 style={{margin:'0 0 8px',fontSize:13}}>Included</h3>
        {selected.includes.map(t=><p key={t} style={{display:'flex',alignItems:'center',gap:6,margin:'4px 0',fontSize:13}}><Check size={14} style={{color:'var(--ntt-ok)',flexShrink:0}}/> {t}</p>)}
       </div>
       <div>
        <h3 style={{margin:'0 0 8px',fontSize:13}}>Exclusions</h3>
        {selected.excludes.map(t=><p key={t} style={{margin:'4px 0',fontSize:13,color:'var(--ntt-muted)'}}>{t}</p>)}
       </div>
      </div>
      <details className="ntt-copy-details" style={{marginTop:12}}>
       <summary>Open decisions ({selected.questions.length})</summary>
       <ul>{selected.questions.map(t=><li key={t}>{t}</li>)}</ul>
      </details>
      {selected.source==='cmdb'&&<p className="ntt-muted" style={{marginTop:10}}>ServiceNow sample inventory · Read-only baseline</p>}
     </SectionCard>

     <SectionCard title="Configuration" subtitle="Provide customer details and sizing inputs to preview the generated architecture.">
      {customerFields}
      <div className="ntt-fields" style={{marginTop:12}}>
       {selected.vms>0&&(
        <>
         <label>Application VMs<input type="number" min={1} max={10000} value={parameters.vm_count} onChange={e=>parameter('vm_count',Number(e.target.value))}/></label>
         <label>VM size<select value={parameters.vm_size} onChange={e=>parameter('vm_size',e.target.value)}>{data.catalog.filter(i=>['vm-s','vm-m','vm-l','vm-xl'].includes(i.id)).map(i=><option key={i.id} value={i.id}>{i.name} · {catalogSpec(i)}</option>)}</select></label>
        </>
       )}
       {selected.storage>0&&<label>Usable block storage (TB)<input type="number" min={1} max={10000} value={parameters.storage_tb} onChange={e=>parameter('storage_tb',Number(e.target.value))}/></label>}
       {selected.source!=='cmdb'&&<label>Primary site<select value={parameters.region} onChange={e=>parameter('region',e.target.value)}>{['Mumbai','Chennai','Bengaluru'].map(r=><option key={r}>{r}</option>)}</select></label>}
       {['add-dr','regulated','dpc-dcdr','dr-resilience','regulated-bfsi'].includes(selected.id)&&<label>Recovery site<select value={parameters.recovery_region} onChange={e=>parameter('recovery_region',e.target.value)}>{['Mumbai','Chennai','Bengaluru'].map(r=><option key={r}>{r}</option>)}</select></label>}
       {selected.id==='gpu'&&<label>H100 GPU units<input type="number" min={1} max={16} value={parameters.gpu_count} onChange={e=>parameter('gpu_count',Number(e.target.value))}/></label>}
       {selected.id==='kubernetes'&&<><label>Kubernetes workers<input type="number" min={1} max={100} value={parameters.workers} onChange={e=>parameter('workers',Number(e.target.value))}/></label><small>Assumed: 8 vCPU / 32 GiB per worker · SKU and pricing pending</small></>}
       {selected.id==='expand-estate'&&<>
        <label>Additional application VMs<input type="number" min={1} max={10000} value={parameters.additional_vms} onChange={e=>parameter('additional_vms',Number(e.target.value))}/></label>
        <label>Additional storage (TB)<input type="number" min={1} max={10000} value={parameters.additional_tb} onChange={e=>parameter('additional_tb',Number(e.target.value))}/></label>
        <label>Application VM commitment<select value={parameters.commitment} onChange={e=>parameter('commitment',Number(e.target.value))}><option value={0}>On demand</option><option value={12}>12 months</option><option value={36}>36 months</option></select></label>
       </>}
      </div>
      {error&&<p role="alert" className="ntt-alert" style={{marginTop:12}}>{error}</p>}
      <div className="ntt-actions" style={{justifyContent:'flex-end'}}>
       <button type="button" className="ntt-primary" disabled={loading||!name.trim()||!editable} onClick={()=>void inspect()}>
        {loading?<LoaderCircle size={15} className="ntt-spin"/>:<Network size={15}/>}
        Preview Architecture
       </button>
      </div>
     </SectionCard>
    </div>

    {preview&&(
     <SectionCard
      eyebrow="DRAFT ESTIMATE"
      title={`${preview.solution.nodes.length} components · ${money(preview.pricing.monthly,preview.pricing.currency)}/month`}
      subtitle={`Draft estimate${preview.solution.nodes.some(n=>n.sku==='custom')?' · excludes unpriced components':''}`}
      actions={
       <button type="button" className="ntt-primary" disabled={busy||!editable} onClick={()=>void onCreate(payload())}>
        {busy?<LoaderCircle className="ntt-spin" size={15}/>:<ArrowRight size={15}/>}
        Use Template
       </button>
      }
     >
      <ArchitectureCanvas solution={preview.solution} catalog={preview.catalog||data.catalog} readOnly={true} onChange={()=>{}} onApply={async()=>{}}/>
      <div className="ntt-preview-nodes" style={{marginTop:12}}>
       {preview.solution.nodes.map(n=>(
        <article key={n.id}>
         <small>{n.zone} · {n.placement}</small>
         <strong>{n.quantity} × {n.label}</strong>
         <span>{n.sku==='custom'?'Product mapping & price pending':catalogSpec((preview.catalog||data.catalog).find(i=>i.id===n.sku))}</span>
        </article>
       ))}
      </div>
     </SectionCard>
    )}
   </div>
  );
 }

 return (
  <div className="ntt-entry">
   <PageHeader
    back={{label:'Back to Solution Studio',onClick:onBack}}
    eyebrow="SOLUTION BLUEPRINTS"
    icon={<Layers3 size={18}/>}
    title="Solution Templates"
    subtitle="Start from a curated NTT reference architecture with validated zones, inclusions and sizing parameters."
    meta={<StatusBadge tone="neutral">{templates.length} blueprints</StatusBadge>}
   />
   <FilterBar
    className="standalone"
    search={{
     value:query,
     onChange:setQuery,
     placeholder:'Search templates…',
     ariaLabel:'Find solution template',
    }}
    meta={`${filtered.length} of ${templates.length}`}
   >
    <div className="ntt-ui-segmented" role="group" aria-label="Filter templates by category">
     {categories.map(c=>(
      <button type="button" key={c} aria-pressed={category===c} onClick={()=>setCategory(c)}>{c}</button>
     ))}
    </div>
   </FilterBar>

   {filtered.length>0?(
    <div className="ntt-blueprint-grid">
     {filtered.map(b=>(
      <button type="button" key={b.id} className="ntt-blueprint-card" onClick={()=>configure(b)}>
       <div className="ntt-blueprint-card-top">
        <StatusBadge tone="info">{b.category}</StatusBadge>
        <StatusBadge tone="neutral">v{b.version} · {environmentName(b.mode)}</StatusBadge>
       </div>
       <h3>{b.name}</h3>
       <p>{b.description}</p>
       <FlowSteps steps={b.flow}/>
       <div className="ntt-blueprint-card-foot">
        <span className="ntt-blueprint-specs">
         {b.vms>0||b.storage>0?[b.vms>0?`${b.vms} VMs`:'',b.storage>0?`${b.storage} TB`:''].filter(Boolean).join(' · '):'Custom sizing'}
        </span>
        <span className="ntt-blueprint-cta">Configure <ArrowRight size={14}/></span>
       </div>
      </button>
     ))}
    </div>
   ):(
    <SectionCard>
     <EmptyState
      icon={<FileSearch size={22}/>}
      title="No matching templates"
      description="Try a different keyword or switch back to All categories."
      action={<button type="button" onClick={()=>{setQuery('');setCategory('All')}}>Clear filters</button>}
     />
    </SectionCard>
   )}
  </div>
 );
}
