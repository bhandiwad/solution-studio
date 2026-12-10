const {test}=require('node:test'),assert=require('node:assert/strict'),fs=require('fs'),path=require('path'),Module=require('module'),ts=require('typescript');
const React=require('react'),{renderToStaticMarkup}=require('react-dom/server'),cache=new Map();

function load(name){
 const file=path.resolve(__dirname,'../../src/app/ntt',name);
 if(cache.has(file))return cache.get(file).exports;
 const out=ts.transpileModule(fs.readFileSync(file,'utf8'),{compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2022,jsx:ts.JsxEmit.ReactJSX}}).outputText;
 const mod=new Module(file);mod.paths=Module._nodeModulePaths(path.dirname(file));cache.set(file,mod);
 const orig=mod.require.bind(mod);
 mod.require=id=>id.endsWith('.css')?{}:id.startsWith('./')?load(id.slice(2)+(fs.existsSync(path.resolve(path.dirname(file),id+'.ts'))?'.ts':'.tsx')):orig(id);
 mod._compile(out,file);return mod.exports;
}
const render=(Component,props)=>renderToStaticMarkup(React.createElement(Component,props));

test('opportunities list displays Unpriced and Estimate incomplete instead of $0 for incomplete pricing',()=>{
 const OpportunityList=load('opportunity-list.tsx').default;
 const now='2026-12-10T01:30:00Z';
 const deals=[
  {id:'u1',customer_id:'c1',customer:{name:'Apex Corp'},revision:1,status:'draft',pending:[],updated_at:now,component_count:1,solution:{name:'Unpriced ERP',mode:'hybrid',region:'Bengaluru',pricebook:'P1',management:{}},pricing:{monthly:0,setup:0,contract:0,currency:'USD',complete:false,pricebook:'P1'},tracking:{state:'draft',created_at:now,state_since:now,as_of:now,pending:[],next_actions:[],history:[]}},
  {id:'u2',customer_id:'c2',customer:{name:'Meridian'},revision:2,status:'in_review',pending:['finance'],updated_at:now,component_count:5,solution:{name:'Partial Deal',mode:'dedicated',region:'Mumbai',pricebook:'P1',management:{}},pricing:{monthly:5000,setup:0,contract:180000,currency:'USD',complete:false,pricebook:'P1'},tracking:{state:'in_review',created_at:now,state_since:now,as_of:now,pending:[],next_actions:[],history:[]}},
 ];
 const html=render(OpportunityList,{deals,role:'sales',approvals:false,onOpen:()=>{},onRefresh:async()=>{}});
 assert.match(html,/Unpriced/);
 assert.doesNotMatch(html,/>\$0</);
 assert.match(html,/Estimate incomplete/);
 assert.match(html,/\$5,000/);
});

test('reviews separates blockers, pending approvals, conditions and shows Finance below-floor evidence',()=>{
 const Reviews=load('reviews.tsx').default;
 const deal={
  id:'d1',revision:4,status:'in_review',customer:{name:'Meridian'},
  solution:{name:'Banking DC/DR',region:'Mumbai',discount:12,nodes:[],answers:{},management:{nodes:{}}},
  pricing:{currency:'USD',complete:false,monthly:15612,setup:18500,contract:580532,pricebook:'NTT-DPC',lines:[{node:'n1',sku:'SKU-1',name:'Pure Storage',quantity:24,unit:'TB/mo',unit_price:162.8,total:3907.2,one_time:false,floor:165,below_floor:true}]},
  discount_request:{revision:4,percentage:12,reason:'Competitive banking renewal',requested_at:'2026-12-10T00:00:00Z'},
  tracking:{state:'in_review',created_at:'2026-12-08T00:00:00Z',state_since:'2026-12-09T20:00:00Z',as_of:'2026-12-10T01:30:00Z',pending:[{role:'finance',user_id:'u1',name:'Meera Iyer',pending_since:'2026-12-09T21:00:00Z',role_pending_since:'2026-12-09T20:00:00Z',assignment_version:1,review_cycle:'c4',assignment_status:'assigned',can_claim:false,can_assign:false,is_mine:true}],next_actions:[],history:[]},
  rule_results:[{id:'NET-004',status:'satisfied',gate_status:'satisfied'}],
  review_work:{title:'Finance review',instruction:'Verify 12% discount',assigned:true,status:'pending',blocking_count:1,can_approve:true,can_decide:true,items:[{id:'FIN-002',title:'Below floor',finding:'6 lines below floor',owner:'finance',status:'open',blocking:true,waivable:true,action:'Escalate',target:'commercials',reason:'DoA limit'}],my_items:[],groups:[],my_groups:[],conditions:[{id:'c1',owner:'delivery',title:'DR rehearsal',items:[{id:'BKP-010',obligation:'Witness restore',technical_status:'unknown',missing:[]}]}],my_conditions:[],roles:[]},
 };
 const html=render(Reviews,{deal,role:'finance',dirty:false,onUpdate:async()=>{},onNavigate:()=>{},onRule:()=>{},onPolicy:()=>{}});
 assert.match(html,/Blocking checks/);
 assert.match(html,/Delivery &amp; proposal conditions/);
 assert.match(html,/Pure Storage/);
 assert.match(html,/Competitive banking renewal/);
 assert.match(html,/Next after decision:/);
});

test('AI Audit receipt keeps raw payloads under Advanced details and preserves redaction notice',()=>{
 const {AuditCall}=load('ai-audit.tsx');
 const html=render(AuditCall,{receipt:{call:{id:'c1',agent:'design',model:'gemini-2.5-pro',status:'completed',input_tokens:420,output_tokens:95,usage_source:'provider_reported',seconds:2.4,details_available:true},records:{request:{messages:[{role:'user',content:'Add DR in Bengaluru'}],redacted:true},response:{response:{summary:'Proposed Bengaluru DR',proposed_changes:['12x Warm Standby VMs'],accepted_status:'Applied in Rev 4'}}}}});
 assert.match(html,/Solution Design Agent/);
 assert.match(html,/Add DR in Bengaluru/);
 assert.match(html,/Proposed Bengaluru DR/);
 assert.match(html,/Applied in Rev 4/);
 assert.match(html,/Advanced details/);
 assert.match(html,/redacted/);
});

test('proposal toolbar clearly distinguishes Draft proposal, Approved proposal and Released quote',()=>{
 const ProposalPanel=load('proposal-panel.tsx').default;
 const baseDeal={id:'d1',revision:3,updated_at:'2026-12-10T00:00:00Z',status:'draft',release_state:{status:'not_released',quote_ready:false}};
 assert.match(render(ProposalPanel,{deal:baseDeal,role:'sales',onExport:()=>{}}),/Draft proposal/);
 assert.match(render(ProposalPanel,{deal:{...baseDeal,status:'approved'},role:'sales',onExport:()=>{}}),/Approved proposal/);
 assert.match(render(ProposalPanel,{deal:{...baseDeal,status:'approved',release_state:{status:'reconciled',quote_ready:true}},role:'sales',onExport:()=>{}}),/Released quote/);
});

test('opportunities list renders full-row clickable enterprise table rows with accessible labels',()=>{
 const OpportunityList=load('opportunity-list.tsx').default;
 const now='2026-12-10T01:30:00Z';
 const deals=[
  {id:'d1',customer_id:'c1',customer:{name:'Meridian Financial'},revision:4,status:'in_review',pending:['finance'],updated_at:now,component_count:12,solution:{name:'Core Banking DC/DR',mode:'dedicated',region:'Mumbai',pricebook:'P1',management:{}},pricing:{monthly:15612,setup:0,contract:562032,currency:'USD',complete:true,pricebook:'P1'},tracking:{state:'in_review',created_at:now,state_since:now,as_of:now,pending:[],next_actions:[],history:[]}},
 ];
 const html=render(OpportunityList,{deals,role:'sales',approvals:false,onOpen:()=>{},onRefresh:async()=>{}});
 assert.match(html,/<table class="ntt-ui-table ntt-ui-table-clickable">/);
 assert.match(html,/<tr tabindex="0" aria-label="Open Core Banking DC\/DR">/);
});

test('catalog template library uses shared UI components and deduplicates matching unit and billing metric',()=>{
 const TemplateLibrary=load('template-library.tsx').default;
 const html=render(TemplateLibrary,{
  role:'sales',
  templates:[
   {sku:'NTT-VM-4C-16G',family:'compute_vm',name:'Standard Application VM',unit:'VM / month',billing_metric:'VM / month',attributes:{tier:'Compute'},requires:[],includes:[],unit_price:null,notes:'4 vCPU / 16 GiB'},
  ],
 });
 assert.match(html,/ntt-ui-page-header/);
 assert.match(html,/ntt-ui-metrics/);
 assert.match(html,/ntt-ui-table/);
 assert.match(html,/VM \/ month/);
 assert.doesNotMatch(html,/VM \/ month · VM \/ month/);
});

test('start experience renders cohesive Templates and VMware Migration layouts with shared UI components',()=>{
 const StartExperience=load('start-experience.tsx').default;
 const snapshot={
  customers:[{id:'meridian',name:'Meridian Financial',industry:'Banking',location:'Mumbai',contract:'',installed:[],brief:''}],
  catalog:[],
  solution_templates:[
   {id:'dpc-dcdr',version:2,name:'NTT Dedicated Private Cloud (DC + DR)',category:'Private Cloud',description:'Dual-site DPC',mode:'dedicated',source:'new',vms:12,storage:24,flow:['Edge Firewall HA','OVE Pool'],includes:['HA perimeter'],excludes:['App refactor'],questions:['Confirm RPO']},
  ],
 };
 const templatesHtml=render(StartExperience,{kind:'templates',data:snapshot,role:'sales',busy:false,onBack:()=>{},onCreate:async()=>{}});
 assert.match(templatesHtml,/Solution Templates/);
 assert.match(templatesHtml,/ntt-blueprint-grid/);
 assert.match(templatesHtml,/ntt-ui-segmented/);
 const migrationHtml=render(StartExperience,{kind:'migration',data:snapshot,role:'sales',busy:false,onBack:()=>{},onCreate:async()=>{}});
 assert.match(migrationHtml,/Plan Your Move From VMware/);
 assert.match(migrationHtml,/NTT Managed Cloud/);
 assert.match(migrationHtml,/Hyperscaler \/ Public Cloud/);
 assert.match(migrationHtml,/Continue to Estate Import/);
});
