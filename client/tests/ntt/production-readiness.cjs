const {test}=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path'),Module=require('node:module'),ts=require('typescript');
const React=require('react'),{renderToStaticMarkup}=require('react-dom/server');
function compile(name,exportName='default'){
 const file=path.resolve(__dirname,'../../src/app/ntt/'+name);
 const out=ts.transpileModule(fs.readFileSync(file,'utf8'),{compilerOptions:{module:ts.ModuleKind.CommonJS,jsx:ts.JsxEmit.ReactJSX,target:ts.ScriptTarget.ES2022}}).outputText;
 const mod=new Module(file);mod.paths=Module._nodeModulePaths(path.dirname(file));const original=mod.require.bind(mod);
 mod.require=id=>id.endsWith('.css')?{}:id==='./types'?{label:x=>x}:id==='./ui'?compile('ui.tsx',null):original(id);mod._compile(out,file);return exportName?mod.exports[exportName]:mod.exports;
}
const Navigation=compile('workspace-navigation.tsx'),Validation=compile('validation-panel.tsx');
const render=(component,props)=>renderToStaticMarkup(React.createElement(component,props));
test('production roles cannot impersonate another role through the navigation',()=>{
 const html=render(Navigation,{page:'opportunities',role:'sales',administrator:false,approvalCount:2,roles:['sales','finance'],onNavigate(){},onRoleChange(){}});
 assert.match(html,/My Work/);assert.match(html,/Integrations/);assert.doesNotMatch(html,/Working role/);assert.match(html,/aria-current="page"/);
});
test('customer navigation hides internal integration and rule administration',()=>{
 const html=render(Navigation,{page:'opportunities',role:'customer',administrator:false,approvalCount:0,roles:[],onNavigate(){},onRoleChange(){}});
 assert.doesNotMatch(html,/Integrations|Knowledge|>Rules</);
});
test('validation gives an owner and remedy without presenting unknown evidence as passed',()=>{
 const html=render(Validation,{dirty:false,revision:4,report:{engine_version:'test',solution_hash:'a'.repeat(64),rulebook_version:2,status:'blocked',checks_complete:false,counts:{passed:12,blocking:1,action_required:1},groups:[{owner:'product',count:1}],findings:[{id:'sku',owner:'product',severity:'blocking',status:'unknown',layer:'commercial',stage:'release',title:'Palo Alto rate',remedy:'Product must approve the mapped rate.'}]}});
 assert.match(html,/Decisions &amp; evidence/);assert.match(html,/Product must approve/);assert.match(html,/Before release/);assert.match(html,/Revision 4/);
});

test('operations offers scoped recovery and deployment checks without implying qualification',()=>{
 const Operations=compile('operations.tsx');
 const internal=render(Operations,{role:'architect',administrator:false});
 assert.match(internal,/Run deployment checks/);assert.match(internal,/Background work/);
 const sales=render(Operations,{role:'sales',administrator:false});
 assert.doesNotMatch(sales,/Run deployment checks/);
});
test('inventory import begins with an explicit snapshot and opportunity selection',()=>{
 const Inventory=compile('source-inventory.tsx');
 const html=render(Inventory,{role:'sales',data:{deals:[],administrator:false},onOpen(){},reload:''});
 assert.match(html,/Choose a completed sync/);assert.match(html,/Choose an opportunity/);
 assert.match(html,/disabled=""[^>]*>Preview inventory/);
 assert.doesNotMatch(html,/Replace workload inventory/);
});


test('launch readiness separates optional connections from required checks',()=>{
 const Summary=compile('operations.tsx','ReadinessSummary');
 const html=render(Summary,{result:{scope:{capabilities:[{id:'assessment',label:'Assessments and reviewed proposals'}]},ready_for_acceptance:false,production_qualified:false,checks:[{id:'identity',status:'fail'},{id:'oracle_cpq_configuration',status:'not_required'}]}});
 assert.match(html,/Assessments and reviewed proposals/);assert.match(html,/Outside launch scope/);
 assert.match(html,/Resolve the required checks/);assert.doesNotMatch(html,/Production ready/);
});
test('monitoring gives failures an owner and concrete recovery instruction',()=>{
 const Health=compile('operations.tsx','HealthSummary');
 const html=render(Health,{health:{status:'critical',worker:{alive:false,age_seconds:180},failed_jobs:1,oldest_overdue_seconds:301,alerts:[{id:'1',severity:'critical',title:'CPQ delivery failed',owner:'Commercial owner',age_seconds:600,remedy:'Check reconciliation before retry.'}]}});
 assert.match(html,/Worker not reporting/);assert.match(html,/Commercial owner/);assert.match(html,/10m open/);assert.match(html,/Check reconciliation before retry/);
});

test('readiness identifies NTT owners and collapses passing evidence',()=>{
 const Summary=compile('operations.tsx','ReadinessSummary');
 const html=render(Summary,{result:{scope:{capabilities:[{id:'assessment',label:'Assessments'}]},ready_for_acceptance:false,production_qualified:false,checks:[{id:'enterprise_identity_configuration',status:'fail'},{id:'approved_rate_configuration',status:'fail'},{id:'worker_heartbeat',status:'pass'}]}});
 assert.match(html,/NTT IAM/);assert.match(html,/NTT Product &amp; Finance/);
 assert.match(html,/<details><summary>1 checks passed/);
 assert.match(html,/approved pricebook, floor prices and validity dates/);
});


test('AI audit navigation follows server-granted administrator or architect access',()=>{
 for(const [role,administrator,allowed] of [['sales',false,false],['architect',false,true],['sales',true,true],['customer',true,false]]){
  const html=render(Navigation,{page:'ai-audit',role,administrator,approvalCount:0,roles:[],onNavigate(){},onRoleChange(){}});
  assert.equal(html.includes('AI Audit'),allowed);
 }
});
test('audit receipts distinguish estimated tokens and historical capture gaps',()=>{
 const Receipt=compile('ai-audit.tsx','AuditCall');
 const html=render(Receipt,{receipt:{call:{id:'call-1',model:'test',agent:'design',status:'completed',input_tokens:40,output_tokens:12,usage_source:'estimated'},records:{request:{messages:[{content:'10 VMs'}],redacted:true},response:{response:'Proposed architecture',input_tokens:40,output_tokens:12}}}});
 assert.match(html,/Estimated/);assert.match(html,/10 VMs/);assert.match(html,/Proposed architecture/);assert.match(html,/redacted/);
 const legacy=render(Receipt,{receipt:{call:{id:'old',model:'test',agent:'design',status:'failed',input_tokens:null,output_tokens:null,usage_source:'unavailable'},records:{},capture_note:'No details have been reconstructed.'}});
 assert.match(legacy,/Usage unavailable/);assert.match(legacy,/No details have been reconstructed/);assert.doesNotMatch(legacy,/Request · instructions/);
});
