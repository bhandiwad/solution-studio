'use client';
import {useMemo,useState} from 'react';
import {ArrowRight,BriefcaseBusiness,Clock3,RefreshCw,UsersRound} from 'lucide-react';
import {label,money,type DealSummary,type Role} from './types';
import {defaultReviewScope,elapsedSeconds,filterOpportunities,formatElapsed,ownerName,pendingOwners,stateLabel,WORKFLOW_STATES,type WorkflowFilters} from './workflow-model';
import {useWorkflowClock} from './workflow-clock';
import {EmptyState,FilterBar,SectionCard,StatusBadge,type BadgeTone} from './ui';
import './workflow.css';

function stateTone(state?:string):BadgeTone{
 if(state==='quote_ready'||state==='approved'||state==='released')return 'ok';
 if(state==='in_review'||state==='ready_for_review')return 'info';
 if(state==='returned'||state==='changes_requested'||state==='blocked')return 'warning';
 return 'neutral';
}

export default function OpportunityList({busy=false,deals,role,approvals,onOpen,onRefresh}:{busy?:boolean;deals:DealSummary[];role:Role;approvals:boolean;onOpen:(id:string,tab?:string)=>void;onRefresh:()=>Promise<void>}){
 const canViewAll=deals.some(deal=>deal.tracking?.can_view_all);
 const initialScope=defaultReviewScope(deals);
 const [filters,setFilters]=useState<WorkflowFilters>({scope:initialScope,state:'',owner:'',search:'',sort:'updated'});
 const [refreshing,setRefreshing]=useState(false),[error,setError]=useState('');
 const refresh=async()=>{if(refreshing)return;setRefreshing(true);setError('');try{await onRefresh()}catch(e){setError(e instanceof Error?e.message:'Unable to refresh opportunities.')}finally{setRefreshing(false)}};
 const asOf=deals.map(deal=>deal.tracking?.as_of).filter((value):value is string=>!!value).sort().at(-1),now=useWorkflowClock(asOf);
 const mine=deals.filter(deal=>pendingOwners(deal.tracking).some(owner=>owner.is_mine)).length,queue=deals.filter(deal=>pendingOwners(deal.tracking).some(owner=>owner.role===role)).length,all=deals.filter(deal=>pendingOwners(deal.tracking).length).length;
 const owners=useMemo(()=>[...new Map(deals.flatMap(deal=>pendingOwners(deal.tracking).filter(owner=>owner.user_id&&owner.assignment_status==='assigned').map(owner=>[owner.user_id!,ownerName(owner)] as const))).entries()].sort((a,b)=>a[1].localeCompare(b[1])),[deals]);
 const rows=useMemo(()=>filterOpportunities(deals,filters,role,approvals,canViewAll),[deals,filters,role,approvals,canViewAll]);
 const change=(key:keyof WorkflowFilters,value:string)=>setFilters(current=>({...current,[key]:value}));

 return (
  <SectionCard
   flush
   className="ntt-opportunities"
   ariaLabel={approvals?'Review assignments':'Opportunities'}
   title={approvals?'Review Assignments':'Active Opportunities'}
   badge={<StatusBadge tone="neutral">{rows.length}</StatusBadge>}
   actions={
    <button type="button" disabled={refreshing} onClick={()=>void refresh()}>
     <RefreshCw size={14} className={refreshing?'ntt-spin':''} aria-hidden="true"/>
     Refresh
    </button>
   }
  >
   {error&&<p role="alert" className="ntt-alert" style={{margin:'12px 16px 0'}}>{error}</p>}
   <FilterBar
    search={{
     value:filters.search,
     onChange:value=>change('search',value),
     placeholder:'Search opportunities…',
     ariaLabel:'Search opportunities and reviewers',
    }}
    actions={
     <>
      <select aria-label="Filter by proposal state" value={filters.state} onChange={event=>change('state',event.target.value)}>
       <option value="">All states</option>
       {Object.entries(WORKFLOW_STATES).map(([key,state])=><option key={key} value={key}>{state.label}</option>)}
      </select>
      <select aria-label="Filter by pending reviewer" value={filters.owner} onChange={event=>change('owner',event.target.value)}>
       <option value="">All reviewers</option>
       <option value="unassigned">Unassigned</option>
       {owners.map(([id,name])=><option key={id} value={id}>{name}</option>)}
      </select>
      <select aria-label="Sort opportunities" value={filters.sort} onChange={event=>change('sort',event.target.value)}>
       <option value="updated">Recently updated</option>
       <option value="waiting">Longest waiting</option>
       <option value="age">Oldest proposal</option>
      </select>
     </>
    }
   >
    {approvals&&(
     <div className="ntt-ui-segmented" role="group" aria-label="Review assignment scope">
      <button aria-pressed={filters.scope==='mine'} onClick={()=>change('scope','mine')}>Assigned to me <b>{mine}</b></button>
      <button aria-pressed={filters.scope==='queue'} onClick={()=>change('scope','queue')}>{label(role)} queue <b>{queue}</b></button>
      {canViewAll&&<button aria-pressed={filters.scope==='all'} onClick={()=>change('scope','all')}>All reviews <b>{all}</b></button>}
     </div>
    )}
   </FilterBar>

   {rows.length>0?(
    <div className="ntt-ui-table-wrap">
     <table className="ntt-ui-table ntt-ui-table-clickable">
      <thead>
       <tr>
        <th>Opportunity</th>
        <th>State</th>
        <th>Pending Owner</th>
        <th>Stage / Total</th>
        <th className="ntt-num">Monthly Estimate</th>
        <th aria-label="Open" style={{width:44}}/>
       </tr>
      </thead>
      <tbody>
       {rows.map(deal=>{
        const tracking=deal.tracking,pending=pendingOwners(tracking),extraTeams=pending.length-2;
        const isUnpriced=deal.pricing.complete===false&&(!deal.pricing.monthly||deal.pricing.monthly<=0);
        const isIncomplete=deal.pricing.complete===false&&deal.pricing.monthly>0;
        const openRow=()=>!busy&&onOpen(deal.id,approvals?'reviews':undefined);
        return (
         <tr
          key={deal.id}
          tabIndex={busy?-1:0}
          aria-label={`Open ${deal.solution.name}`}
          onClick={openRow}
          onKeyDown={event=>{
           if(event.key==='Enter'||event.key===' '){
            if((event.target as HTMLElement).closest('button'))return;
            event.preventDefault();
            openRow();
           }
          }}
         >
          <td>
           <div className="ntt-table-primary">
            <span className="ntt-table-primary-icon" aria-hidden="true"><BriefcaseBusiness size={16}/></span>
            <div className="ntt-table-primary-text">
             <span className="ntt-table-primary-eyebrow">{deal.customer.name}</span>
             <span className="ntt-table-primary-title">{deal.solution.name}</span>
             <span className="ntt-table-primary-sub">{deal.solution.region} · {deal.component_count} {deal.component_count===1?'component':'components'} · Rev {deal.revision}</span>
            </div>
           </div>
          </td>
          <td>
           <StatusBadge dot tone={stateTone(tracking?.state)}>
            {tracking?stateLabel(tracking.state):'Status unavailable'}
           </StatusBadge>
          </td>
          <td>
           <div className="ntt-owner-stack">
            {pending.length?pending.slice(0,2).map(owner=>(
             <button
              type="button"
              key={owner.role}
              className="ntt-owner-link"
              disabled={busy}
              title={`Open ${label(owner.role)} review`}
              onClick={event=>{event.stopPropagation();onOpen(deal.id,'reviews')}}
             >
              <span className="ntt-owner-link-head"><b>{label(owner.role)}</b> · {ownerName(owner)}{owner.is_mine?' (you)':''}</span>
              <span className="ntt-owner-link-time">
               <Clock3 size={12} aria-hidden="true"/>
               {formatElapsed(elapsedSeconds(owner.assignment_status==='assigned'?owner.pending_since:owner.role_pending_since,now))}{owner.assignment_status==='assigned'?' with reviewer':' in queue'}
              </span>
             </button>
            )):(
             <span className="ntt-muted">{tracking?.next_actions[0]?.role?'Next: '+label(tracking.next_actions[0].role):'—'}</span>
            )}
            {extraTeams>0&&(
             <button
              type="button"
              className="ntt-chip-btn"
              disabled={busy}
              onClick={event=>{event.stopPropagation();onOpen(deal.id,'reviews')}}
             >
              <UsersRound size={12} aria-hidden="true"/>+{extraTeams} {extraTeams===1?'team':'teams'}
             </button>
            )}
           </div>
          </td>
          <td>
           <div className="ntt-stage-cell">
            <strong>{formatElapsed(elapsedSeconds(tracking?.state_since,now))} in stage</strong>
            <small>{formatElapsed(elapsedSeconds(tracking?.created_at,now))} total</small>
           </div>
          </td>
          <td className="ntt-number">
           <div className="ntt-estimate-cell">
            {isUnpriced?(
             <>
              <strong className="unpriced">Unpriced</strong>
              <small>Catalog pricing pending</small>
             </>
            ):(
             <>
              <strong title={isIncomplete?'Excludes unpriced items':undefined}>{money(deal.pricing.monthly,deal.pricing.currency)}</strong>
              <small>{isIncomplete?'Estimate incomplete':'/ month'}</small>
             </>
            )}
           </div>
          </td>
          <td style={{textAlign:'right'}}>
           <span className="ntt-row-chevron" aria-hidden="true"><ArrowRight size={16}/></span>
          </td>
         </tr>
        );
       })}
      </tbody>
     </table>
    </div>
   ):(
    <EmptyState
     icon={<UsersRound size={22}/>}
     title={`No matching ${approvals?'reviews':'opportunities'}`}
     description={approvals?'Try switching queues or clearing active filters to see assigned review work.':'Adjust your search or state filters, or start a new opportunity.'}
     action={
      approvals&&filters.scope==='mine'&&queue>0?(
       <button type="button" onClick={()=>change('scope','queue')}>Open {label(role)} queue <ArrowRight size={14}/></button>
      ):(
       <button type="button" onClick={()=>setFilters({scope:initialScope,state:'',owner:'',search:'',sort:'updated'})}>Clear filters</button>
      )
     }
    />
   )}
  </SectionCard>
 );
}
