'use client';
import {useCallback,useEffect,useState} from 'react';
import {Activity,CheckCircle2,AlertTriangle,LoaderCircle,RotateCcw,MinusCircle,ShieldCheck} from 'lucide-react';
import {api,type Role} from './types';
import {EmptyState,MetricStrip,PageHeader,SectionCard,StatusBadge,formatStatusLabel,type BadgeTone} from './ui';

type Job={id:string;kind:string;status:string;attempts:number;owner:string;updated_at:string;error_code?:string;remedy?:string;can_retry?:boolean};
type Check={id:string;status:string;violations?:number;remedy?:string};
type Scope={capabilities:{id:string;label:string}[]};
type Readiness={checks:Check[];scope:Scope;ready_for_acceptance:boolean;production_qualified:boolean};
type Health={status:string;worker:{alive:boolean;age_seconds:number|null};failed_jobs:number;oldest_overdue_seconds:number;alerts:{id:string;severity:string;title:string;owner:string;remedy:string;age_seconds?:number}[]};

const names:Record<string,string>={connector_sync:'Connector sync',context_parse:'Context extraction',rfp_parse:'RFP extraction',rfp_analysis:'RFP analysis',cpq_delivery:'CPQ delivery',review_dispatch:'Review workflow'};
const checkLabels:Record<string,string>={current_revision:'Design revisions',inventory_projection:'Inventory consistency',bom_totals:'BoM totals',released_quote_lines:'Released quote lines',connector_snapshot:'Connector snapshots',domain_migration:'Database migration',worker_heartbeat:'Background worker',dead_letter_queue:'Failed operations',overdue_background_work:'Queue delays',enterprise_identity_configuration:'NTT single sign-on',approved_rate_configuration:'Approved commercial rates',servicenow_configuration:'ServiceNow',salesforce_configuration:'Salesforce',catalog_configuration:'Catalog API',oracle_cpq_configuration:'Oracle CPQ',billing_configuration:'Billing',capacity_configuration:'Capacity'};
const inputActions:Record<string,{owner:string;action:string}>={enterprise_identity_configuration:{owner:'NTT IAM',action:'Confirm the identity provider, provisioned users and group-to-role mapping.'},approved_rate_configuration:{owner:'NTT Product & Finance',action:'Supply the approved pricebook, floor prices and validity dates.'}};

function jobTone(status:string):BadgeTone{
 if(status==='completed'||status==='succeeded')return 'ok';
 if(status==='running'||status==='queued')return 'info';
 if(status==='failed')return 'danger';
 return 'warning';
}

export function HealthSummary({health}:{health:Health}){
 const isHealthy=health.status==='healthy';
 const tone:BadgeTone=isHealthy?'ok':health.status==='critical'?'danger':'warning';
 const overdue=Number.isFinite(health.oldest_overdue_seconds)?Math.round(health.oldest_overdue_seconds):0;
 const failedCount=Number.isFinite(health.failed_jobs)?health.failed_jobs:0;

 return (
  <SectionCard
   ariaLabel="Operational health"
   title="Operational Health"
   subtitle="Live background worker heartbeat, queue depth and active operational incidents."
   badge={<StatusBadge tone={tone} dot>{isHealthy?'Healthy':'Needs attention'}</StatusBadge>}
  >
   <MetricStrip
    items={[
     {
      label:'Worker Heartbeat',
      value:`Worker ${health.worker.alive?'online':'not reporting'}`,
      detail:health.worker.age_seconds!=null?`Last beat ${Math.round(health.worker.age_seconds)}s ago`:'Heartbeat status',
      icon:health.worker.alive?<CheckCircle2 size={15}/>:<AlertTriangle size={15}/>,
      tone:health.worker.alive?'ok':'danger',
     },
     {
      label:'Background Operations',
      value:`${failedCount} failed`,
      detail:failedCount?'Inspect remediation below before retry':'No failed operations',
      icon:<RotateCcw size={15}/>,
      tone:failedCount?'danger':'ok',
     },
     {
      label:'Oldest Queue Delay',
      value:`${overdue}s`,
      detail:overdue>60?'Queue backlog detected':'Within normal latency',
      icon:<Activity size={15}/>,
      tone:overdue>60?'warning':'info',
     },
    ]}
   />
   {health.alerts.length>0&&(
    <div className="ntt-op-alerts">
     {health.alerts.map((a,i)=>(
      <div key={a.id||String(i)} className={'ntt-op-alert'+(a.severity==='critical'?' critical':'')} role={a.severity==='critical'?'alert':'status'}>
       <AlertTriangle size={17} style={{flexShrink:0,marginTop:2}}/>
       <div>
        <strong>{a.title}</strong>
        <p>{a.owner}{a.age_seconds!==undefined?` · ${Math.floor(a.age_seconds/60)}m open`:''}</p>
        <small>{a.remedy}</small>
       </div>
      </div>
     ))}
    </div>
   )}
  </SectionCard>
 );
}

export function ReadinessSummary({result}:{result:Readiness}){
 const passed=result.checks.filter(c=>c.status==='pass');
 const attention=result.checks.filter(c=>!['pass','not_required'].includes(c.status));
 const optional=result.checks.filter(c=>c.status==='not_required');

 const renderCheck=(c:Check)=>{
  const input=inputActions[c.id];
  const cls=c.status==='pass'?'pass':c.status==='not_required'?'':'fail';
  return (
   <div className={`ntt-readiness-item ${cls}`.trim()} key={c.id}>
    {c.status==='pass'?<CheckCircle2 size={17} style={{color:'var(--ntt-ok)',flexShrink:0,marginTop:1}}/>:c.status==='not_required'?<MinusCircle size={17} style={{color:'var(--ntt-muted)',flexShrink:0,marginTop:1}}/>:<AlertTriangle size={17} style={{color:'var(--ntt-danger)',flexShrink:0,marginTop:1}}/>}
    <div>
     <strong>{checkLabels[c.id]||formatStatusLabel(c.id)}</strong>
     <span>{c.status==='not_required'?'Outside launch scope':c.status==='pass'?'Passed':c.status==='warning'?'Warning':input?input.owner:'Platform operations'}{c.violations?` · ${c.violations} findings`:''}</span>
     {c.status!=='pass'&&c.status!=='not_required'&&<small>{input?.action||c.remedy||'Review the failed check before launch.'}</small>}
    </div>
   </div>
  );
 };

 return (
  <SectionCard
   title="Deployment Checks"
   subtitle={result.ready_for_acceptance?'Configuration checks passed. NTT acceptance is still required.':'Resolve the required checks before NTT acceptance.'}
   badge={<StatusBadge tone={attention.length?'warning':'ok'} dot>{passed.length} passed</StatusBadge>}
  >
   <div style={{display:'flex',flexWrap:'wrap',gap:6,marginBottom:12}}>
    {result.scope.capabilities.map(c=><StatusBadge key={c.id} tone="info">{c.label}</StatusBadge>)}
   </div>
   {attention.length>0&&<div className="ntt-readiness-list">{attention.map(renderCheck)}</div>}
   {!!passed.length&&(
    <div style={{marginTop:14}}><details><summary>{passed.length} checks passed</summary><div className="ntt-readiness-list">{passed.map(renderCheck)}</div></details></div>
   )}
   {!!optional.length&&(
    <div style={{marginTop:10}}><details><summary>{optional.length} integrations outside launch scope</summary><div className="ntt-readiness-list">{optional.map(renderCheck)}</div></details></div>
   )}
  </SectionCard>
 );
}

export default function Operations({role,administrator}:{role:Role;administrator:boolean}){
 const [rows,setRows]=useState<Job[]>([]),[error,setError]=useState(''),[busy,setBusy]=useState(false),[checks,setChecks]=useState<Readiness|null>(null),[health,setHealth]=useState<Health|null>(null);
 const canMonitor=administrator||role==='architect';

 const load=useCallback(async()=>{
  const [result,status]=await Promise.all([
   api<{jobs?:Job[]}>('/operations?role='+role),
   canMonitor?api<Health>('/monitoring?role='+role):Promise.resolve(null),
  ]);
  return {rows:Array.isArray(result.jobs)?result.jobs:[],health:status};
 },[role,canMonitor]);

 useEffect(()=>{
  let active=true;
  setRows([]);setHealth(null);setChecks(null);setError('');
  let running=false;
  const refresh=async()=>{
   if(running)return;
   running=true;
   try{
    const r=await load();
    if(active){setRows(r.rows);setHealth(r.health);setError('')}
   }catch(e){
    if(active)setError((e as Error).message);
   }finally{running=false}
  };
  void refresh();
  const timer=setInterval(()=>void refresh(),8000);
  return()=>{active=false;clearInterval(timer)};
 },[load]);

 async function retry(id:string){
  setBusy(true);setError('');
  try{
   await api('/operations',{role,id,action:'retry'});
   const r=await load();
   setRows(r.rows);setHealth(r.health);
  }catch(e){setError((e as Error).message)}
  finally{setBusy(false)}
 }

 return (
  <>
   <PageHeader
    eyebrow="WORKFLOW HEALTH"
    icon={<Activity size={18}/>}
    title="Operations"
    subtitle="Monitor background jobs, diagnose delivery or sync failures, and verify pre-acceptance readiness checks."
    actions={canMonitor?(
     <button
      type="button"
      className="ntt-primary"
      disabled={busy}
      onClick={async()=>{
       setBusy(true);setError('');
       try{setChecks(await api<Readiness>('/readiness?role='+role))}
       catch(e){setError((e as Error).message)}
       finally{setBusy(false)}
      }}
     >
      {busy?<LoaderCircle size={15} className="ntt-spin"/>:<ShieldCheck size={15}/>}
      Run deployment checks
     </button>
    ):undefined}
   />

   {error&&<p role="alert" className="ntt-alert">{error}</p>}
   {health&&<HealthSummary health={health}/>}
   {checks&&<ReadinessSummary result={checks}/>}

   <SectionCard
    flush
    title="Background work"
    subtitle="Asynchronous RFP analyses, CMDB syncs and CPQ deliveries tracked by the worker."
    badge={<StatusBadge tone="neutral">{rows.length}</StatusBadge>}
   >
    {rows.length>0?(
     <div className="ntt-ui-table-wrap">
      <table className="ntt-ui-table">
       <thead>
        <tr>
         <th>Operation</th>
         <th>Status</th>
         <th>Owner</th>
         <th className="ntt-num">Attempts</th>
         <th>Updated</th>
         <th>Action</th>
        </tr>
       </thead>
       <tbody>
        {rows.map(j=>(
         <tr key={j.id}>
          <td><span className="ntt-table-primary-title">{names[j.kind]||formatStatusLabel(j.kind)}</span></td>
          <td>
           <StatusBadge
            tone={jobTone(j.status)}
            dot={j.status!=='running'}
            icon={j.status==='running'?<LoaderCircle size={12} className="ntt-spin"/>:undefined}
           >
            {formatStatusLabel(j.status)}
           </StatusBadge>
          </td>
          <td>{j.owner||<span className="ntt-muted">System</span>}</td>
          <td className="ntt-number">{j.attempts}</td>
          <td style={{whiteSpace:'nowrap',color:'var(--ntt-ink-2)'}}>{new Date(j.updated_at).toLocaleString()}</td>
          <td>
           <div style={{display:'flex',alignItems:'center',gap:8,flexWrap:'wrap'}}>
            {j.can_retry&&(
             <button type="button" disabled={busy} onClick={()=>void retry(j.id)}>
              <RotateCcw size={13}/>Retry
             </button>
            )}
            {j.remedy&&<small style={{color:'var(--ntt-ink-2)'}}>{j.remedy}</small>}
            {!j.can_retry&&!j.remedy&&<span className="ntt-muted">—</span>}
           </div>
          </td>
         </tr>
        ))}
       </tbody>
      </table>
     </div>
    ):(
     <EmptyState
      icon={<Activity size={22}/>}
      title="No background operations"
      description="Queued RFP extractions, connector syncs and quote deliveries will appear here."
     />
    )}
   </SectionCard>
  </>
 );
}
