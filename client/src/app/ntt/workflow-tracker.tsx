'use client';
import {useState} from 'react';
import {ArrowRight,Check,CheckCircle2,Clock3,FileCheck2,GitBranch,History,LoaderCircle,RefreshCw,Send,ShieldCheck,UserRound,UsersRound} from 'lucide-react';
import {api,label,type Deal,type Role} from './types';
import type {PendingOwner,Reviewer,WorkflowAction,WorkflowTracking} from './workflow-types';
import {elapsedSeconds,formatElapsed,ownerName,pendingOwners,stateLabel,WORKFLOW_STATES} from './workflow-model';
import {useWorkflowClock} from './workflow-clock';
import './workflow.css';

function Age({since,now,title}:{since?:string|null;now:number;title:string}){
 return <span className="ntt-workflow-age" title={since?new Date(since).toLocaleString():'Timestamp unavailable'}><Clock3 size={13}/><b>{formatElapsed(elapsedSeconds(since,now))}</b><span>{title}</span></span>;
}
export function WorkflowStatus({tracking,role,administrator,dirty,busy=false,hideAction=false,onAction,onTrack}:{tracking?:WorkflowTracking;role:Role;administrator:boolean;dirty:boolean;busy?:boolean;hideAction?:boolean;onAction:(action:WorkflowAction)=>void;onTrack:()=>void}){
 const now=useWorkflowClock(tracking?.as_of);
 if(!tracking)return <div className="ntt-flow-status"><span>Status unavailable</span>{!hideAction&&<button onClick={onTrack}>Review <ArrowRight size={14}/></button>}</div>;
 const pending=pendingOwners(tracking),action=tracking.next_actions.find(item=>item.role===role)||tracking.next_actions[0];
 const canSubmit=['sales','architect'].includes(role);
 const actionLabel=action?.action?(canSubmit?action.label:administrator?'Switch to Sales': 'Sales action required'):action?.role&&action.role!==role&&action.target==='reviews'?(administrator?`Open ${label(action.role)} review`:'View pending reviews'):action?.label;
 const extraTeams=pending.length-2;
 return <section className={'ntt-flow-status '+tracking.state+(hideAction?' ntt-flow-status-embedded':'')} aria-label="Proposal status">
  <span className={'ntt-flow-state '+tracking.state}><span/>{stateLabel(tracking.state)}</span>
  <div className="ntt-flow-waiting">{pending.length?<><UsersRound size={14}/>{pending.slice(0,2).map(owner=><span key={owner.role} className="ntt-owner-chip" title={`${label(owner.role)} · ${ownerName(owner)}`}>{label(owner.role)} · <b>{ownerName(owner)}</b>{owner.is_mine?' (you)':''}</span>)}{extraTeams>0&&<button type="button" className="ntt-chip-btn" onClick={onTrack}>+{extraTeams} {extraTeams===1?'team':'teams'}</button>}</>:<span>{dirty?'Save changes to continue':action?.action==='prepare_review'?'Sales · submission pending':tracking.state==='quote_ready'?'Ready to share · not yet sent':action?.role?'Next: '+label(action.role):'No pending owner'}</span>}</div>
  <div className="ntt-flow-clocks"><Age since={tracking.state_since} now={now} title="in stage"/><Age since={tracking.created_at} now={now} title="total"/></div>
  <div className="ntt-flow-actions"><button type="button" className="ntt-icon-btn" title="View proposal timeline" aria-label="View proposal timeline" onClick={onTrack}><History size={15}/></button>{!hideAction&&action&&<button className="ntt-primary" disabled={busy||!!action.action&&(dirty||!canSubmit&&!administrator)} onClick={()=>onAction(action)}>{actionLabel}{busy?<LoaderCircle size={14} className="ntt-spin"/>:<ArrowRight size={14}/>}</button>}</div>
 </section>;
}

export function WorkflowOwners({tracking,onOpen}:{tracking?:WorkflowTracking;onOpen:()=>void}){
 const now=useWorkflowClock(tracking?.as_of),pending=pendingOwners(tracking);
 return <section className="ntt-panel ntt-owner-summary"><h2>Review ownership</h2>{pending.length?pending.map(owner=><div key={owner.role}><span><b>{label(owner.role)}</b><small>{ownerName(owner)}</small></span><Age since={owner.assignment_status==='assigned'?owner.pending_since:owner.role_pending_since} now={now} title={owner.assignment_status==='assigned'?'with reviewer':'role queue'}/></div>):<p>{tracking?.state==='approved'||tracking?.state==='quote_ready'?'Reviews complete':'No active review queue'}</p>}<button onClick={onOpen}>Open reviews <ArrowRight size={14}/></button></section>;
}

function Assignment({deal,owner,role,roster,dirty,onUpdate}:{deal:Deal;owner:PendingOwner;role:Role;roster:Reviewer[];dirty:boolean;onUpdate:(deal:Deal)=>Promise<void>}){
 const [editing,setEditing]=useState(false),[assignee,setAssignee]=useState(owner.user_id||''),[note,setNote]=useState(''),[busy,setBusy]=useState(false),[error,setError]=useState('');
 const options=roster.filter(person=>(person.eligible_roles||person.roles).includes(owner.role));
 const update=async(action:'claim'|'assign')=>{setBusy(true);setError('');try{
  const next=await api<Deal>('/deals/'+encodeURIComponent(deal.id)+'/review-assignment',{role,review_role:owner.role,action,revision:deal.revision,review_cycle:owner.review_cycle,assignment_version:owner.assignment_version,...(action==='assign'?{assignee_id:assignee||null}:{}),...(note.trim()?{note:note.trim()}:{})});
  await onUpdate(next);setEditing(false);setNote('');
 }catch(e){setError(e instanceof Error?e.message:'Assignment could not be saved.')}finally{setBusy(false)}};
 if(!owner.can_claim&&!owner.can_assign)return <span className="ntt-muted">{owner.is_mine?'Assigned to you':'—'}</span>;
 return <div className="ntt-owner-actions">{owner.is_mine&&<span className="ntt-owner-mine"><Check size={13}/>You</span>}{owner.can_claim&&!owner.is_mine&&<button disabled={dirty||busy} onClick={()=>void update('claim')}>{busy?<LoaderCircle size={13} className="ntt-spin"/>:<UserRound size={13}/>}Claim</button>}{owner.can_assign&&<button disabled={dirty||busy} onClick={()=>setEditing(!editing)}>{owner.assignment_status==='assigned'?'Reassign':'Assign'}</button>}
 {editing&&<div className="ntt-owner-editor"><label>Reviewer<select aria-label={'Reviewer for '+label(owner.role)} value={assignee} onChange={event=>setAssignee(event.target.value)}><option value="">Unassigned · role queue</option>{options.map(person=><option key={person.user_id} value={person.user_id}>{person.name}</option>)}</select></label><input aria-label="Assignment note" placeholder="Note (optional)" maxLength={500} value={note} onChange={event=>setNote(event.target.value)}/><div><button disabled={busy} onClick={()=>setEditing(false)}>Cancel</button><button className="ntt-primary" disabled={busy||dirty||assignee===(owner.user_id||'')} onClick={()=>void update('assign')}>{busy?'Saving…':'Save owner'}</button></div></div>}{error&&<small role="alert" className="ntt-warning">{error}</small>}</div>;
}

export function WorkflowDetails({deal,role,dirty,onUpdate,onNavigate}:{deal:Deal;role:Role;dirty:boolean;onUpdate:(deal:Deal)=>Promise<void>;onNavigate:(tab:string)=>void}){
 const tracking=deal.tracking,now=useWorkflowClock(tracking?.as_of);
 const [refreshing,setRefreshing]=useState(false),[error,setError]=useState('');
 const refresh=async()=>{if(dirty||refreshing)return;setRefreshing(true);setError('');try{await onUpdate(await api<Deal>('/deals/'+encodeURIComponent(deal.id)+'?role='+role))}catch(e){setError(e instanceof Error?e.message:'Unable to refresh proposal.')}finally{setRefreshing(false)}};
 if(!tracking)return null;
 const pending=pendingOwners(tracking),current=WORKFLOW_STATES[tracking.state];
 const stages=[{label:'Design',icon:GitBranch,tab:'requirements'},{label:'Review',icon:UsersRound,tab:'reviews'},{label:'Approved',icon:ShieldCheck,tab:'reviews'},{label:'Release',icon:Send,tab:'commercials'},{label:'Quote',icon:FileCheck2,tab:'proposal'}];
 return <section className="ntt-panel ntt-workflow-detail" aria-label="Proposal tracking"><header><div><h2>Proposal tracker</h2><span>{stateLabel(tracking.state)}</span></div><div className="ntt-flow-actions"><Age since={tracking.created_at} now={now} title="total elapsed"/><button disabled={dirty||refreshing} title={dirty?'Save changes before refreshing':'Refresh proposal status'} onClick={()=>void refresh()}><RefreshCw size={14} className={refreshing?'ntt-spin':''}/>Refresh</button></div></header>{error&&<p role="alert" className="ntt-warning">{error}</p>}
 <nav className="ntt-flow-stages" aria-label="Proposal lifecycle">{stages.map((stage,index)=>{const Icon=stage.icon,active=index===current.stage,done=index<current.stage;return <button key={stage.label} className={active?'active':done?'complete':''} aria-current={active?'step':undefined} onClick={()=>onNavigate(stage.tab)}><span>{done?<CheckCircle2 size={17}/>:<Icon size={17}/>}</span>{stage.label}</button>})}</nav>
 <div className="ntt-workflow-section-heading"><h3>Pending owners</h3>{pending.length>1&&<small><GitBranch size={13}/>Parallel reviews</small>}</div>
 {pending.length?<div className="ntt-table-scroll"><table className="ntt-owners-table"><thead><tr><th>Team</th><th>Reviewer</th><th>With reviewer</th><th>Role queue age</th><th>Action</th></tr></thead><tbody>{pending.map(owner=><tr key={owner.role}><td><b>{label(owner.role)}</b></td><td><span className={'ntt-owner-name '+owner.assignment_status}><UserRound size={14}/>{ownerName(owner)}</span>{owner.is_mine&&<small>Assigned to you</small>}</td><td>{owner.assignment_status==='assigned'?<Age since={owner.pending_since} now={now} title=""/>:'—'}</td><td><Age since={owner.role_pending_since} now={now} title=""/></td><td><Assignment key={owner.role+'-'+owner.assignment_version} deal={deal} owner={owner} role={role} roster={deal.reviewer_roster||[]} dirty={dirty} onUpdate={onUpdate}/></td></tr>)}</tbody></table></div>:<p className="ntt-muted">No active review queue.</p>}
 <details className="ntt-workflow-history" open><summary><History size={15}/>Timeline <small>{tracking.history.length} events</small></summary>{tracking.history.length?<ol>{[...tracking.history].reverse().map((event,index)=>{const period=!!event.state||['review_assigned','review_reopened'].includes(event.action);const active=!event.ended_at&&(event.state?event.state===tracking.state&&event.at===tracking.state_since:pending.some(owner=>owner.role===event.role&&owner.user_id===event.owner?.user_id&&owner.pending_since===event.pending_since));const duration=period&&(event.ended_at||active)?elapsedSeconds(event.pending_since||event.at,now,event.ended_at):null;return <li key={`${event.at}-${event.action}-${index}`}><span className={'ntt-history-dot '+(active?'active':'')}/><div><b>{event.state?stateLabel(event.state):label(event.action)}</b><small>{[event.role?label(event.role):null,event.previous_owner?.name?event.previous_owner.name+' →':null,event.owner?.name||(event.action==='review_assigned'?'Unassigned':null)].filter(Boolean).join(' · ')}</small><time dateTime={event.at||undefined}>{event.at?new Date(event.at).toLocaleString():'Timestamp unavailable'}</time></div>{duration!==null&&<span className="ntt-history-duration">{formatElapsed(duration)}{active&&<small>active</small>}</span>}</li>})}</ol>:<p className="ntt-muted">Timeline unavailable.</p>}</details>
 <details className="ntt-state-guide"><summary>What do the stages mean?</summary><dl>{Object.entries(WORKFLOW_STATES).map(([key,value])=><div key={key}><dt>{value.label}</dt><dd>{value.description}</dd></div>)}</dl></details>
 </section>;
}
