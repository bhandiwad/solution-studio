const {test}=require('node:test'),assert=require('node:assert/strict'),fs=require('fs'),path=require('path'),Module=require('module'),ts=require('typescript');
const React=require('react'),{renderToStaticMarkup}=require('react-dom/server'),cache=new Map();
function load(name){
 const file=path.resolve(__dirname,'../../src/app/ntt',name);if(cache.has(file))return cache.get(file).exports;
 const output=ts.transpileModule(fs.readFileSync(file,'utf8'),{compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2022,jsx:ts.JsxEmit.ReactJSX}}).outputText;
 const mod=new Module(file);mod.paths=Module._nodeModulePaths(path.dirname(file));cache.set(file,mod);
 const native=mod.require.bind(mod);mod.require=request=>request.endsWith('.css')?{}:request.startsWith('./')?load(request.slice(2)+(fs.existsSync(path.resolve(path.dirname(file),request+'.ts'))?'.ts':'.tsx')):native(request);
 mod._compile(output,file);return mod.exports;
}
const model=load('workflow-model.ts'),{WorkflowStatus,WorkflowDetails,WorkflowOwners}=load('workflow-tracker.tsx'),OpportunityList=load('opportunity-list.tsx').default;
const now='2026-10-16T12:00:00Z',owner={role:'product',user_id:null,name:null,pending_since:'2026-10-16T09:00:00Z',role_pending_since:'2026-10-16T09:00:00Z',assignment_version:1,review_cycle:'cycle-1',assignment_status:'unassigned',can_claim:false,can_assign:false,is_mine:false};
const tracking={state:'in_review',created_at:'2026-10-14T12:00:00Z',state_since:'2026-10-16T08:00:00Z',as_of:now,pending:[owner],next_actions:[{label:'Open Product review',target:'reviews',role:'product'}],history:[],can_view_all:false};
const deal={id:'test',revision:2,status:'in_review',customer:{name:'Acme'},solution:{name:'Cloud migration',region:'Mumbai',nodes:[]},pricing:{monthly:100,currency:'USD',complete:true},updated_at:now,component_count:24,tracking,reviewer_roster:[]};
const defaults={scope:'all',state:'',owner:'',search:'',sort:'updated'};
const render=(Component,props)=>renderToStaticMarkup(React.createElement(Component,props));

test('elapsed times distinguish missing timestamps from zero, and freeze completed periods',()=>{
 const end=Date.parse(now);
 assert.equal(model.formatElapsed(model.elapsedSeconds(null,end)),'Unknown');
 assert.equal(model.formatElapsed(model.elapsedSeconds(now,end)),'<1m');
 assert.equal(model.elapsedSeconds('2026-10-17T12:00:00Z',end),null);
 assert.equal(model.formatElapsed(model.elapsedSeconds('2026-10-15T09:00:00Z',end,'2026-10-16T09:00:00Z')),'1d');
});

test('a role queue never becomes a named individual and unavailable reviewers remain identifiable',()=>{
 assert.equal(model.ownerName(owner),'Unassigned');
 assert.equal(model.ownerName({...owner,name:'Anita Shah',assignment_status:'unavailable'}),'Anita Shah (Unavailable)');
 assert.deepEqual(model.pendingOwners({...tracking,state:'changes_requested'}),[]);
});

test('my assignments, role queues and all reviews use the server ownership projection',()=>{
 const rows=[deal,{...deal,id:'mine',tracking:{...tracking,pending:[{...owner,role:'finance',is_mine:true,name:'Sam',user_id:'u1',assignment_status:'assigned'}]}}];
 assert.deepEqual(model.filterOpportunities(rows,{...defaults,scope:'mine'},'finance',true,false).map(row=>row.id),['mine']);
 assert.deepEqual(model.filterOpportunities(rows,{...defaults,scope:'queue'},'product',true,false).map(row=>row.id),['test']);
 assert.deepEqual(model.filterOpportunities(rows,defaults,'sales',true,false),[]);
 assert.equal(model.filterOpportunities(rows,defaults,'sales',true,true).length,2);
});

test('navigation badge matches the default review view and counts deals rather than parallel teams',()=>{
 const second={...deal,id:'second',tracking:{...tracking,pending:[{...owner,role:'finance'}]}};
 const admin={...deal,tracking:{...tracking,can_view_all:true,pending:[owner,{...owner,role:'architect'}]}};
 const returned={...deal,id:'returned',tracking:{...tracking,state:'changes_requested'}};
 assert.equal(model.defaultReviewScope([admin,second]),'all');
 assert.equal(model.reviewQueueCount([admin,second,returned],'sales'),2);
 const mine={...second,tracking:{...second.tracking,pending:[{...owner,role:'finance',is_mine:true}]}};
 assert.equal(model.defaultReviewScope([deal,mine]),'mine');
 assert.equal(model.reviewQueueCount([deal,mine,returned],'finance'),1);
 assert.equal(model.defaultReviewScope([deal,second]),'queue');
 assert.equal(model.reviewQueueCount([deal,second,returned],'product'),1);
});

test('waiting sort uses active queue and selected person clocks, putting drafts last',()=>{
 const olderQueue={...deal,id:'old',tracking:{...tracking,pending:[{...owner,user_id:'u1',name:'Sam',assignment_status:'assigned',pending_since:'2026-10-16T11:30:00Z',role_pending_since:'2026-10-15T09:00:00Z'}]}};
 const newerQueue={...deal,id:'new',tracking:{...tracking,pending:[{...owner,user_id:'u1',name:'Sam',assignment_status:'assigned',pending_since:'2026-10-16T10:00:00Z',role_pending_since:'2026-10-16T09:00:00Z'}]}};
 const draft={...deal,id:'draft',tracking:{...tracking,state:'draft',state_since:'2020-01-01T00:00:00Z',pending:[]}};
 assert.deepEqual(model.filterOpportunities([draft,newerQueue,olderQueue],{...defaults,sort:'waiting'},'sales',false,true).map(row=>row.id),['old','new','draft']);
 assert.deepEqual(model.filterOpportunities([olderQueue,newerQueue],{...defaults,sort:'waiting',owner:'u1'},'sales',false,true).map(row=>row.id),['new','old']);
});

test('compact status shows separate state and lifetime ages without inventing an owner',()=>{
 const html=render(WorkflowStatus,{tracking,role:'sales',administrator:false,dirty:false,onAction:()=>{},onTrack:()=>{}});
 assert.match(html,/Unassigned/);assert.match(html,/4h/);assert.match(html,/2d/);assert.match(html,/View pending reviews/);assert.doesNotMatch(html,/Open Product review/);
 const admin=render(WorkflowStatus,{tracking,role:'sales',administrator:true,dirty:false,onAction:()=>{},onTrack:()=>{}});assert.match(admin,/Open Product review/);
});

test('parallel reviews show named owner waits and unassigned queue ages without sequential gating',()=>{
 const withOwners={...deal,tracking:{...tracking,pending:[{...owner,name:'Anita Shah',user_id:'u1',assignment_status:'assigned',pending_since:'2026-10-16T11:00:00Z',is_mine:true}, {...owner,role:'finance',can_claim:true}]}};
 const html=render(WorkflowDetails,{deal:withOwners,role:'finance',dirty:false,onUpdate:async()=>{},onNavigate:()=>{}});
 assert.match(html,/Parallel reviews/);assert.match(html,/Anita Shah/);assert.match(html,/With reviewer/);assert.match(html,/Role queue age/);assert.match(html,/1h/);assert.match(html,/3h/);assert.match(html,/Claim/);
});

test('read-only reviewers cannot assign and dirty designs cannot claim or refresh over their edits',()=>{
 const readOnly=render(WorkflowDetails,{deal,role:'finance',dirty:false,onUpdate:async()=>{},onNavigate:()=>{}});assert.doesNotMatch(readOnly,/>Claim<|>Assign</);
 const writable={...deal,tracking:{...tracking,pending:[{...owner,can_claim:true,can_assign:true}]}};
 const dirty=render(WorkflowDetails,{deal:writable,role:'product',dirty:true,onUpdate:async()=>{},onNavigate:()=>{}});
 assert.match(dirty,/<button disabled=""[^>]*>.*?Claim/s);assert.match(dirty,/Save changes before refreshing/);
});

test('ready and expired quotes remain distinct from sent, with guarded reopen actions',()=>{
 assert.equal(model.stateLabel('quote_ready'),'Quote ready');assert.equal(model.stateLabel('quote_expired'),'Quote expired');assert.equal(model.stateLabel('release_pending'),'CPQ pending');
 const expired={...tracking,state:'quote_expired',pending:[],next_actions:[{label:'Reopen for review',target:'reviews',role:'sales',action:'reopen_review'}]};
 const finance=render(WorkflowStatus,{tracking:expired,role:'finance',administrator:false,dirty:false,onAction:()=>{},onTrack:()=>{}});assert.match(finance,/disabled=""/);assert.match(finance,/Sales action required/);
 const admin=render(WorkflowStatus,{tracking:expired,role:'finance',administrator:true,dirty:false,onAction:()=>{},onTrack:()=>{}});assert.match(admin,/Switch to Sales/);
 const sales=render(WorkflowStatus,{tracking:expired,role:'sales',administrator:false,dirty:true,onAction:()=>{},onTrack:()=>{}});assert.match(sales,/disabled=""/);assert.match(sales,/Reopen for review/);
});

test('draft status gives Sales an explicit submission action instead of an empty review queue',()=>{
 const draft={...tracking,state:'draft',pending:[],next_actions:[{label:'Review & submit',target:'reviews',role:'sales',action:'prepare_review'}]};
 const props={tracking:draft,administrator:false,dirty:false,onAction:()=>{},onTrack:()=>{}};
 const sales=render(WorkflowStatus,{...props,role:'sales'});
 assert.match(sales,/Sales · submission pending/);assert.match(sales,/Review &amp; submit/);assert.doesNotMatch(sales,/disabled=""/);
 const finance=render(WorkflowStatus,{...props,role:'finance'});
 assert.match(finance,/Sales action required/);assert.match(finance,/disabled=""/);assert.doesNotMatch(finance,/Open Sales review/);
 const admin=render(WorkflowStatus,{...props,role:'product',administrator:true});assert.match(admin,/Switch to Sales/);
 const dirty=render(WorkflowStatus,{...props,role:'sales',dirty:true});assert.match(dirty,/Save changes to continue/);assert.match(dirty,/disabled=""/);
});

test('submission panel shows the saved commercial request and actual review route, gating only assumption confirmation',()=>{
 const Panel=load('review-preparation-panel.tsx').default;
 const current={...deal,revision:4,solution:{...deal.solution,discount:15},discount_request:{percentage:15,reason:'Three-year commitment'},review_plan:{token:'revision-bound',monthly_before:120,monthly_after:100,review_roles:['architect','product','delivery','finance'],assumptions:['30-day retention'],groups:[],checks:[],rules:[]}};
 const props={deal:current,busy:false,confirmed:false,error:'',onConfirm:()=>{},onClose:()=>{},onSubmit:()=>{},onNavigate:()=>{}};
 const html=render(Panel,props);
 assert.match(html,/REVISION 4/);assert.match(html,/15%/);assert.match(html,/Three-year commitment/);assert.match(html,/Routed to Finance/);
 assert.match(html,/Next: stakeholder reviews/);for(const role of ['Architect','Product','Delivery','Finance'])assert.ok(html.includes(role));
 assert.match(html,/<button class="ntt-primary" disabled=""/);
 assert.doesNotMatch(render(Panel,{...props,confirmed:true}),/disabled=""/);
 assert.doesNotMatch(render(Panel,{...props,deal:{...current,review_plan:{...current.review_plan,assumptions:[]}}}),/disabled=""/);
});

test('completed history uses actual intervals and does not call a decision instant its waiting duration',()=>{
 const historical={...deal,tracking:{...tracking,history:[{action:'state_changed',state:'draft',at:'2026-10-14T12:00:00Z',ended_at:'2026-10-15T12:00:00Z'},{action:'approve',role:'architect',at:'2026-10-16T10:00:00Z',ended_at:'2026-10-16T10:00:00Z',owner:{user_id:'u2',name:'Nisha'}}]}};
 const html=render(WorkflowDetails,{deal:historical,role:'sales',dirty:false,onUpdate:async()=>{},onNavigate:()=>{}});assert.match(html,/Nisha/);assert.match(html,/1d/);assert.equal((html.match(/ntt-history-duration/g)||[]).length,1);
});

test('commercial ownership uses the role clock when the assigned person is unavailable',()=>{
 const html=render(WorkflowOwners,{tracking:{...tracking,pending:[{...owner,name:'Anita',assignment_status:'unavailable',pending_since:'2026-10-16T11:50:00Z'}]},onOpen:()=>{}});
 assert.match(html,/Anita \(Unavailable\)/);assert.match(html,/3h/);assert.match(html,/role queue/);
});

test('administrator approvals opens all active teams while ordinary users retain their permitted queue',()=>{
 const admin=render(OpportunityList,{deals:[{...deal,tracking:{...tracking,can_view_all:true}}],role:'sales',approvals:true,onOpen:()=>{},onRefresh:async()=>{}});
 assert.match(admin,/Cloud migration/);assert.match(admin,/<button aria-pressed="true">All reviews/);
 const viewer=render(OpportunityList,{deals:[deal],role:'product',approvals:true,onOpen:()=>{},onRefresh:async()=>{}});
 assert.match(viewer,/Cloud migration/);assert.doesNotMatch(viewer,/>All reviews/);assert.match(viewer,/Unassigned/);
});

test('review actions identify the actual owner instead of inviting another person to decide',()=>{
 const Reviews=load('reviews.tsx').default;
 const other={...deal,solution:{...deal.solution,discount:0},pricing:{...deal.pricing,lines:[]},tracking:{...tracking,pending:[{...owner,role:'finance',user_id:'u1',name:'Anita Shah',assignment_status:'assigned'}]},review_work:{title:'Finance review',instruction:'Review commercial terms',status:'pending',items:[],my_items:[],blocking_count:0,can_approve:false,can_decide:false,roles:[]}};
 const html=render(Reviews,{deal:other,role:'finance',dirty:false,onUpdate:async()=>{},onNavigate:()=>{},onRule:()=>{},onPolicy:()=>{}});
 assert.match(html,/Pending with Anita Shah/);assert.doesNotMatch(html,/Ready for your decision/);assert.match(html,/<button disabled="">Return to Sales<\/button>/);
});

test('review opens with the selected role action and keeps the timeline below its decision',()=>{
 const Reviews=load('reviews.tsx').default;
 const html=render(Reviews,{deal:{...deal,catalog:[],rule_results:[],solution:{...deal.solution,answers:{},management:{nodes:{}},discount:0},pricing:{...deal.pricing,lines:[]},review_work:{title:'Review catalog coverage',instruction:'Approve the priced catalog scope.',status:'pending',can_decide:true,can_approve:true,items:[],my_items:[],blocking_count:0,roles:[],my_conditions:[],conditions:[]}},role:'product',dirty:false,onUpdate:async()=>{},onPolicy:()=>{},onNavigate:()=>{},onRule:()=>{}});
 assert.match(html,/Ready for your decision/);
 assert.ok(html.indexOf('ntt-role-review')<html.indexOf('Review decision'));
 assert.ok(html.indexOf('Review decision')<html.indexOf('Proposal timeline &amp; assignments'));
 assert.match(html,/Approve Product review/);
});

test('submit control becomes a review status instead of an inert submit button',()=>{
 assert.equal(model.reviewButton('draft',0),'Submit for review');
 assert.equal(model.reviewButton('changes_requested',0),'Resubmit for review');
 assert.equal(model.reviewButton('in_review',3),'In review · 3 pending');
 assert.equal(model.reviewButton('approved',0),'Reviews complete');
});

test('review journey shows named pending and completed owners with a next handoff',()=>{
 const Journey=load('review-journey.tsx').default;
 const next={...deal,approvals:{architect:{status:'approved',assignment:{name:'Nisha Rao'}},product:{status:'pending'}},tracking:{...tracking,pending:[{...owner,name:'Rohan Desai',assignment_status:'assigned'}]},review_work:{roles:[{role:'architect',status:'approved',title:'Review design',open_count:0},{role:'product',status:'pending',title:'Confirm product coverage',open_count:0}]}};
 const admin=render(Journey,{deal:next,role:'architect',administrator:true,dirty:false,onAction:()=>{},onNavigate:()=>{}});
 assert.match(admin,/1 of 2 complete/);assert.match(admin,/Nisha Rao/);assert.match(admin,/Rohan Desai/);assert.match(admin,/Continue to Product review/);
 const ordinary=render(Journey,{deal:next,role:'architect',administrator:false,dirty:false,onAction:()=>{},onNavigate:()=>{}});
 assert.doesNotMatch(ordinary,/Continue to Product review|Open Product review card/);
 const done=render(Journey,{deal:{...next,status:'approved',tracking:{...tracking,state:'approved',pending:[]}},role:'finance',administrator:false,dirty:false,onNavigate:()=>{}});
 assert.match(done,/Continue to proposal/);
});

test('discount request has its own reason, floor impact and role boundary',()=>{
 const Request=load('discount-request.tsx').default;
 const current={...deal,approvals:{finance:{status:'pending'}},catalog:[{id:'vm',price:100,floor:95,one_time:false}],solution:{...deal.solution,discount:10,nodes:[{id:'vm1',sku:'vm',quantity:10}]},pricing:{...deal.pricing,monthly:900,lines:[{below_floor:true}]},discount_request:{reason:'Match the customer competitive offer',percentage:10,revision:2}};
 const sales=render(Request,{deal:current,role:'sales',dirty:false,onSaved:async()=>{}});
 assert.match(sales,/Discount request reason/);assert.match(sales,/\$900/);assert.match(sales,/1 lines below floor/);assert.match(sales,/Save discount request/);assert.match(sales,/Match the customer competitive offer/);
 const finance=render(Request,{deal:current,role:'finance',dirty:false,onSaved:async()=>{}});
 assert.doesNotMatch(finance,/Save discount request|Discount request reason/);assert.match(finance,/Requested discount/);
});


test('an approved saved discount does not still claim Finance approval is required',()=>{
 const Request=load('discount-request.tsx').default;
 const current={...deal,approvals:{finance:{status:'approved'}},catalog:[],solution:{...deal.solution,discount:15},pricing:{...deal.pricing,lines:[{below_floor:true}]}};
 const html=render(Request,{deal:current,role:'sales',dirty:false,onSaved:async()=>{}});
 assert.match(html,/1 lines below floor · Finance approved/);
 assert.doesNotMatch(html,/Finance approval required/);
});
