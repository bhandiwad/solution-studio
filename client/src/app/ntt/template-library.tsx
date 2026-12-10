'use client';
import {useMemo,useState} from 'react';
import {ArrowRight,BookOpen,Layers3,Package,Tag} from 'lucide-react';
import {api,label,type Deal,type Role,type SkuTemplate} from './types';
import {EmptyState,FilterBar,MetricStrip,PageHeader,SectionCard,StatusBadge} from './ui';

type Plan={root:string;items:(SkuTemplate&{existing_node?:string;placeholder:boolean})[];open_items:{parent:string;requirement:string;candidates:string[]}[]};

export default function TemplateLibrary({templates,deal,role,editable=false,onApplied}:{templates:SkuTemplate[];deal?:Deal;role:Role;editable?:boolean;onApplied?:(d:Deal)=>Promise<void>}){
 const [query,setQuery]=useState(''),[family,setFamily]=useState('all'),[plan,setPlan]=useState<Plan|null>(null),[busy,setBusy]=useState(false),[error,setError]=useState('');
 const families=useMemo(()=>Array.from(new Set(templates.map(t=>t.family))).sort(),[templates]);
 const filtered=useMemo(()=>templates.filter(t=>(family==='all'||t.family===family)&&`${t.sku} ${t.name} ${t.family} ${t.notes||''}`.toLowerCase().includes(query.toLowerCase())),[templates,family,query]);

 const preview=async(sku:string)=>{
  if(!deal)return;
  setBusy(true);setError('');
  try{setPlan(await api<Plan>('/deals/'+deal.id+'/dependencies',{role,template_sku:sku}))}
  catch(e){setError((e as Error).message)}
  finally{setBusy(false)}
 };
 const apply=async()=>{
  if(!deal||!plan)return;
  setBusy(true);setError('');
  try{
   const d=await api<Deal>('/deals/'+deal.id,{role,action:'add_template',revision:deal.revision,template_sku:plan.root});
   await onApplied?.(d);
   setPlan(null);
  }catch(e){setError((e as Error).message)}
  finally{setBusy(false)}
 };

 const metricUnit=(t:SkuTemplate)=>{
  const u=(t.unit||'').trim(),m=(t.billing_metric||'').trim();
  if(!m||m.toLowerCase()===u.toLowerCase())return u||'—';
  return `${u} · ${m}`;
 };

 const formatFamily=(value:string)=>label(value).replace(/\bVm\b/g,'VM').replace(/\bDr\b/g,'DR').replace(/\bGpu\b/g,'GPU').replace(/\bSap\b/g,'SAP');

 const formatNotes=(notes?:string)=>{
  if(!notes)return '';
  const trimmed=notes.trim();
  if(trimmed.startsWith('{')&&trimmed.endsWith('}')){
   try{
    const parsed=JSON.parse(trimmed) as Record<string,unknown>;
    const parts:string[]=[];
    if(parsed.vcpu!=null)parts.push(`${parsed.vcpu} vCPU`);
    if(parsed.ram_gib!=null)parts.push(`${parsed.ram_gib} GiB RAM`);
    if(parsed.disk_gib!=null)parts.push(`${parsed.disk_gib} GiB disk`);
    if(parts.length)return parts.join(' · ');
    return Object.entries(parsed).map(([k,v])=>`${label(k)}: ${String(v)}`).join(' · ');
   }catch{return trimmed}
  }
  return trimmed;
 };

 return (
  <>
   {!deal&&(
    <>
     <PageHeader
      eyebrow="SERVICE CATALOG"
      icon={<BookOpen size={18}/>}
      title="Service Catalog"
      subtitle="Standardised NTT SKU templates, billing units and dependency requirements used when composing cloud solutions."
      meta={<StatusBadge tone="warning" dot>Pricing pending</StatusBadge>}
     />
     <MetricStrip
      items={[
       {label:'SKU Templates',value:templates.length,detail:'Available building blocks',icon:<Package size={15}/>,tone:'info'},
       {label:'Product Families',value:families.length,detail:'Compute, storage, security & managed',icon:<Layers3 size={15}/>,tone:'neutral'},
       {label:'Commercial Rate Status',value:'Unpriced',detail:'Approved pricebook required for release',icon:<Tag size={15}/>,tone:'warning'},
      ]}
     />
    </>
   )}

   <SectionCard
    flush
    title={deal?'SKU Templates':'Catalog Offerings'}
    subtitle="Prices, floors, availability and reservation rates are governed by the active commercial pricebook."
    badge={<StatusBadge tone="neutral">{filtered.length} of {templates.length}</StatusBadge>}
    actions={
     <details className="ntt-copy-details" style={{margin:0}}>
      <summary style={{fontSize:12,cursor:'pointer'}}>Catalog status</summary>
      <p style={{margin:'6px 0 0',maxWidth:360,fontSize:12}}>Prices, floors, availability and reservation rates are not supplied on templates. Quote release requires approved configuration, quantity and pricing.</p>
     </details>
    }
   >
    <FilterBar
     search={{
      value:query,
      onChange:setQuery,
      placeholder:'Search SKU or offering…',
      ariaLabel:'Find a template',
     }}
     actions={
      <select aria-label="Product family" value={family} onChange={e=>setFamily(e.target.value)}>
       <option value="all">All families</option>
       {families.map(f=><option key={f} value={f}>{formatFamily(f)}</option>)}
      </select>
     }
    />
    {error&&<p role="alert" className="ntt-alert" style={{margin:'12px 16px 0'}}>{error}</p>}

    {filtered.length>0?(
     <div className="ntt-ui-table-wrap">
      <table className="ntt-ui-table ntt-catalog-table">
       <thead>
        <tr>
         <th>Offering</th>
         <th>SKU Code</th>
         <th>Family</th>
         <th>Unit</th>
         <th>Status</th>
         <th>Details</th>
         {deal&&<th style={{textAlign:'right'}}>Action</th>}
        </tr>
       </thead>
       <tbody>
        {filtered.map(t=>(
         <tr key={t.sku}>
          <td>
           <div className="ntt-table-primary-text">
            <span className="ntt-table-primary-title">{t.name}</span>
            {t.notes&&<span className="ntt-table-primary-sub">{formatNotes(t.notes)}</span>}
           </div>
          </td>
          <td><span className="ntt-table-code">{t.sku}</span></td>
          <td><StatusBadge tone="neutral">{formatFamily(t.family)}</StatusBadge></td>
          <td style={{whiteSpace:'nowrap',color:'var(--ntt-ink-2)'}}>{metricUnit(t)}</td>
          <td><StatusBadge tone="warning" dot>Unpriced</StatusBadge></td>
          <td>
           <details className="ntt-copy-details" style={{margin:0}}>
            <summary style={{fontSize:12,cursor:'pointer',whiteSpace:'nowrap'}}>Specs</summary>
            <div style={{marginTop:6,display:'grid',gap:4,fontSize:12,minWidth:180}}>
             {Object.keys(t.attributes||{}).length>0&&(
              <small>{Object.entries(t.attributes).map(([key,value])=>`${label(key)}: ${Array.isArray(value)?value.join(', '):String(value)}`).join(' · ')}</small>
             )}
             <p style={{margin:0}}><b>Requires:</b> {t.requires.join(', ')||'No declared dependencies'}</p>
             {!!t.includes.length&&<p style={{margin:0}}><b>Includes:</b> {t.includes.join(', ')}</p>}
            </div>
           </details>
          </td>
          {deal&&(
           <td style={{textAlign:'right',whiteSpace:'nowrap'}}>
            <button type="button" disabled={busy||!editable} onClick={()=>preview(t.sku)}>
             Add to Solution <ArrowRight size={13}/>
            </button>
           </td>
          )}
         </tr>
        ))}
       </tbody>
      </table>
     </div>
    ):(
     <EmptyState
      icon={<Package size={22}/>}
      title="No matching offerings"
      description="Try clearing the search query or switching back to All families."
      action={<button type="button" onClick={()=>{setQuery('');setFamily('all')}}>Clear filters</button>}
     />
    )}
   </SectionCard>

   {plan&&(
    <div className="ntt-modal-backdrop">
     <section className="ntt-modal ntt-review-summary" role="dialog" aria-modal="true" aria-labelledby="dependencies-title">
      <small className="ntt-ui-eyebrow">DEPENDENCY PLAN</small>
      <h2 id="dependencies-title">{plan.root}</h2>
      <p>New lines: 1 provisional unit each · Unpriced</p>
      <ul>
       {plan.items.map(t=>(
        <li key={t.sku}>
         <b>{t.name}</b> · {t.existing_node?'Reuse existing':'Add unpriced draft'}<br/>
         <span className="ntt-table-code">{t.sku}</span>
         {t.placeholder&&<p>Configuration required</p>}
        </li>
       ))}
      </ul>
      {!!plan.open_items.length&&(
       <>
        <h3>Open choices</h3>
        {plan.open_items.map((o,i)=>(
         <p key={i}>
          <b>{o.requirement}</b><br/>
          For {o.parent}<br/>
          {o.candidates.length?'Eligible templates: '+o.candidates.join(', '):'Product team must identify the offering.'}
         </p>
        ))}
       </>
      )}
      <div className="ntt-actions" style={{justifyContent:'flex-end'}}>
       <button type="button" disabled={busy} onClick={()=>setPlan(null)}>Cancel</button>
       <button type="button" className="ntt-primary" disabled={busy} onClick={apply}>{busy?'Adding…':'Add Components'}</button>
      </div>
     </section>
    </div>
   )}
  </>
 );
}
