const {test}=require('node:test'),assert=require('node:assert/strict'),fs=require('fs'),path=require('path'),Module=require('module'),ts=require('typescript');
const React=require('react'),{renderToStaticMarkup}=require('react-dom/server');
const cache=new Map();
function load(name){
 const file=path.resolve(__dirname,'../../src/app/ntt',name);if(cache.has(file))return cache.get(file).exports;
 const output=ts.transpileModule(fs.readFileSync(file,'utf8'),{compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2022,jsx:ts.JsxEmit.ReactJSX}}).outputText;
 const mod=new Module(file);cache.set(file,mod);mod.paths=Module._nodeModulePaths(path.dirname(file));const original=mod.require.bind(mod);
 mod.require=id=>id.endsWith('.css')?{}:id.startsWith('./')?load(id.slice(2)+(fs.existsSync(path.resolve(path.dirname(file),id+'.tsx'))?'.tsx':'.ts')):original(id);
 mod._compile(output,file);return mod.exports;
}
const {canPublishDraft}=load('rule-authoring-types.ts'),{RuleImpact,RuleLibrary,executionLabel,testedScope,matchesTestedScope}=load('rule-authoring.tsx'),{RuleReview}=load('rule-panels.tsx'),FactInput=load('fact-input.tsx').default;
const render=(component,props)=>renderToStaticMarkup(React.createElement(component,props));
const report={id:'r1',binding:{base_version:3,evaluator_version:'ntt-rules-2',evaluated_on:'2026-10-16'},publishable:true,changed_cases:1,cases:[{kind:'deal',id:'d1',name:'Saved architecture',revision:4,before:{unknown:2,satisfied:3},after:{unknown:1,satisfied:4},changes:[{rule_id:'CMP-009',before:{status:'unknown',gate_status:'unknown'},after:{status:'satisfied',gate_status:'unknown',finding:'Sizing passes; policy review is missing.',missing:['owner']}}]}]};
test('publication requires a tested current draft and preserves staleness',()=>{
 const d={status:'draft',base_version:3};assert.equal(canPublishDraft(d,report,3,false),true);
 assert.equal(canPublishDraft(d,report,3,true),false);assert.equal(canPublishDraft(d,report,4,false),false);
 assert.equal(canPublishDraft(d,null,3,false),false);assert.equal(canPublishDraft({...d,status:'published'},report,3,false),false);
 assert.equal(canPublishDraft(d,{...report,publishable:false},3,false),false);
});
test('impact report uses server before-after counts and missing input names',()=>{
 const html=render(RuleImpact,{report,stale:true});assert.match(html,/Retest required/);assert.match(html,/Unknown: 2 → 1/);
 assert.match(html,/Technical: Unknown → Satisfied/);assert.match(html,/Review gate: Unknown → Unknown/);assert.match(html,/Missing: Owner/);assert.match(html,/policy review is missing/);
});
test('fact controls preserve unknown versus explicitly confirmed none',()=>{
 const schema={label:'Applications',type:'string_list',values:['postgresql','kafka']};
 assert.match(render(FactInput,{schema,onChange:()=>{}}),/Not captured/);
 const empty=render(FactInput,{schema,value:[],onChange:()=>{}});assert.match(empty,/None confirmed/);assert.match(empty,/Confirm none/);
 const boolean=render(FactInput,{schema:{label:'Inventory complete',type:'boolean'},value:false,onChange:()=>{}});assert.match(boolean,/<option value="false" selected="">No/);
});
test('rule library offers staged authoring without direct publication',()=>{
 const html=render(RuleLibrary,{data:{administrator:false,rulebook:{version:3,rules:[]},deals:[],catalog:[],questions:[],fact_fields:{}},role:'architect',onRefresh:async()=>{}});
 assert.match(html,/Draft → Test → Publish/);assert.match(html,/Add rule/);assert.doesNotMatch(html,/Import 191-rule baseline|Publish version 4/);
});
test('imported rule classification uses confirmed evaluator metadata and partial coverage',()=>{
 assert.equal(executionLabel({mode:'deterministic',supported:true,partial:false}),'Calculated checks');
 assert.equal(executionLabel({mode:'deterministic',supported:true,partial:true}),'Calculated · Partial coverage');
 assert.equal(executionLabel({mode:'manual',supported:false}),'Manual review');
 assert.equal(executionLabel({mode:'reference',supported:false}),'Reference check');
 assert.equal(executionLabel({mode:'customer_confirmation',supported:false}),'Customer input');
 assert.equal(executionLabel({mode:'advisory',supported:false}),'Advisory');
 assert.equal(executionLabel({mode:'deterministic',supported:false}),'Review required');
 assert.equal(executionLabel(undefined,true),'Loading evaluator…');
 assert.equal(executionLabel(undefined,false),'Evaluator unavailable');
 const html=render(RuleLibrary,{data:{administrator:false,rulebook:{version:3,rules:[{id:'CMP-005',name:'Host capacity',kind:'evidence',scope:'dedicated',category:'compute',enabled:true,severity:'blocking',definition:{}}]},deals:[],catalog:[],questions:[],fact_fields:{}},role:'architect',onRefresh:async()=>{}});
 assert.match(html,/Loading evaluator…/);assert.doesNotMatch(html,/compute · Evidence/);
});
test('reopening a four-case report restores its exact test scope',()=>{
 const four={...report,cases:[...['shared','dedicated','recovery'].map(id=>({kind:'fixture',id})),{kind:'deal',id:'older-saved-deal'}]};
 const scope=testedScope(four);assert.deepEqual(scope,{dealIds:['older-saved-deal'],fixtureIds:['shared','dedicated','recovery']});
 assert.equal(scope.dealIds.length+scope.fixtureIds.length,4);
 assert.equal(matchesTestedScope(four,scope.dealIds,['recovery','shared','dedicated']),true);
 assert.equal(matchesTestedScope(four,[],scope.fixtureIds),false);
 assert.equal(matchesTestedScope(four,scope.dealIds,['shared']),false);
 assert.deepEqual(testedScope(report),{dealIds:['d1'],fixtureIds:[]});
 assert.deepEqual(testedScope(null),{dealIds:[],fixtureIds:['shared','dedicated','recovery']});
});
test('validation preserves technical success when policy assurance blocks release',()=>{
 const r={id:'TEST',name:'Capacity',category:'compute',scope:'all',kind:'minimum',severity:'blocking',status:'satisfied',gate_status:'unknown',finding:'Capacity is sufficient.',missing:[],basis:'engineering_calculation',assurance:{status:'missing',issues:[{kind:'policy',status:'missing',reason:'Assign a policy owner.'}]},calculation:{details:{host_count:3}}};
 const html=render(RuleReview,{deal:{id:'deal',revision:1,rule_version:3,design_state:'indicative',rule_results:[r]},solution:{facts:{},answers:{}},data:{fact_fields:{},questions:[]},role:'architect',editable:true,dirty:false,onChange:()=>{},onUpdate:async()=>{}});
 assert.match(html,/Technical result: Satisfied/);assert.match(html,/Policy \/ evidence: Missing/);assert.match(html,/Assign a policy owner/);assert.match(html,/Calculation details/);assert.doesNotMatch(html,/Available \/ target/);
});
test('shared application scope is asked once without inventing a completeness answer',()=>{
 const template={name:'Application check',category:'database',scope:'database',kind:'evidence',severity:'blocking',status:'unknown',gate_status:'unknown',finding:'Confirm application inventory.',missing:['application_inventory_complete','application_engines'],applicability:{status:'unknown'},automation:{mode:'reference'}};
 const schema={application_engines:{label:'Application engines',type:'string_list',values:['postgresql','kafka']},application_inventory_complete:{label:'Application inventory complete',type:'boolean'}};
 const html=render(RuleReview,{deal:{id:'deal',revision:1,rule_version:9,design_state:'indicative_estimate',rule_results:['DB-001','MSG-001'].map(id=>({...template,id}))},solution:{facts:{},answers:{}},data:{fact_fields:{application_engines:['Application engines','string_list'],application_inventory_complete:['Application inventory complete','boolean']},fact_schema:schema,questions:[]},role:'architect',editable:true,dirty:false,onChange:()=>{},onUpdate:async()=>{}});
 assert.match(html,/Application scope · 2 checks/);
 assert.equal((html.match(/aria-label="Application inventory complete"/g)||[]).length,1);
 assert.match(html,/<option value="" selected="">Not confirmed/);
 assert.match(html,/Technical checks/);
});

test('shared missing inputs are deduplicated and reference-only obligations stay out of data entry',()=>{
 const {pendingRuleInputs,needsEvidenceReview}=load('rule-review-model.ts');
 const rules=[{id:'A',status:'unknown',missing:['rpo_minutes','reference:A'],review_ready:true,automation:{mode:'deterministic'},applicability:{status:'applicable'}},{id:'B',status:'unknown',missing:['rpo_minutes','link_gbps']},{id:'C',status:'not_applicable',missing:['irrelevant']}];
 assert.deepEqual(pendingRuleInputs(rules,{rpo_minutes:{},link_gbps:{},irrelevant:{}}),[{key:'rpo_minutes',ruleIds:['A','B']},{key:'link_gbps',ruleIds:['B']}]);
 assert.equal(needsEvidenceReview(rules[0]),true);
 assert.equal(Boolean(needsEvidenceReview({...rules[0],review_ready:false})),false);
 assert.equal(needsEvidenceReview({...rules[0],applicability:{status:'unknown'}}),false);
});
test('application options use accessible checkboxes with explicit empty and unknown states',()=>{
 const html=render(FactInput,{schema:{label:'Application services',type:'string_list',values:['postgresql','kafka','redis','mysql','mongodb']},value:['kafka'],onChange:()=>{}});
 assert.equal((html.match(/type="checkbox"/g)||[]).length,5);
 assert.equal((html.match(/checked=""/g)||[]).length,1);
 assert.match(html,/Confirm none/);assert.match(html,/Clear confirmation/);
 assert.doesNotMatch(html,/<select/);
});

test('workload inputs remain separate for two database nodes',()=>{
 const {pendingWorkloadInputs}=load('rule-review-model.ts');
 const rules=[{id:'DB-003',status:'unknown',missing:['workload_inputs:db-a:database_size_gib','workload_inputs:db-b:database_size_gib','reference:DB-003']},{id:'DB-004',status:'unknown',missing:['workload_inputs:db-a:database_size_gib']}];
 assert.deepEqual(pendingWorkloadInputs(rules,{database_size_gib:{}}),[{nodeId:'db-a',key:'database_size_gib',ruleIds:['DB-003','DB-004']},{nodeId:'db-b',key:'database_size_gib',ruleIds:['DB-003']}]);
});
