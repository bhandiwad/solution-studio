const {test}=require('node:test'),assert=require('node:assert/strict'),fs=require('fs'),path=require('path'),Module=require('module'),ts=require('typescript');
const file=path.resolve(__dirname,'../../src/app/ntt/guided-choices.ts');
const mod=new Module(file);mod.paths=Module._nodeModulePaths(path.dirname(file));
mod._compile(ts.transpileModule(fs.readFileSync(file,'utf8'),{compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2022}}).outputText,file);
const {guidedChoices,guidedRequest,discussedChoices,toggleGuidedChoice}=mod.exports;
const solution=()=>({answers:{},nodes:[{id:'backup',sku:'backup'}],workloads:[]});
test('choices progress from scope to retention after a proposal, without changing the saved solution',()=>{
 const saved=solution(),before=structuredClone(saved);
 const choices=guidedChoices(saved);
 const selected={backup:'backup_all',recovery:'dr_all',network:'network_private'};
 const request=guidedRequest(choices,selected,'Keep the 30 VMs.');
 assert.match(request,/Propose backup/);assert.match(request,/Propose disaster recovery/);assert.match(request,/private application/);
 const preview={...saved,answers:{backup_scope:'All workloads',dr_scope:'All workloads in DR',network:'Private application access'}};
 const next=guidedChoices(preview);
 assert.ok(!next.some(group=>['backup','recovery','network'].includes(group.id)));
 assert.ok(next.some(group=>group.id==='backup_retention'));
 assert.deepEqual(saved,before);
 assert.deepEqual(guidedChoices(JSON.parse(JSON.stringify(preview))),next);
});
test('discussed options do not repeat after reload and can be explicitly revisited',()=>{
 const events=[{action:'conversation',detail:{guided_choices:{design_review:'review_operations',catalog:'review_catalog',backup:'backup_all'}}}];
 const seen=discussedChoices(events);
 assert.deepEqual(seen,['review_operations','review_catalog']);
 assert.ok(!guidedChoices(solution(),seen).flatMap(group=>group.choices).some(choice=>choice.id==='review_operations'));
 const answered={...solution(),answers:{backup_scope:'All workloads',retention:'30 days',network:'Private',dr_scope:'No DR'}};
 assert.ok(guidedChoices(answered).flatMap(group=>group.choices).some(choice=>choice.id==='review_operations'));
 assert.ok(!guidedChoices(answered,seen).flatMap(group=>group.choices).some(choice=>choice.id==='review_operations'));
 assert.ok(guidedChoices(solution(),seen).some(group=>group.id==='backup'),'a discussed proposal never confirms saved scope');
 assert.deepEqual(discussedChoices([{action:'intake_apply',detail:{}},...events]),[]);
});
test('scope selection replacement and stale choices cannot submit contradictory requirements',()=>{
 let selected=toggleGuidedChoice({},'recovery','dr_all');selected=toggleGuidedChoice(selected,'recovery','dr_none');
 assert.deepEqual(selected,{recovery:'dr_none'});
 const saved={...solution(),answers:{dr_scope:'No DR'}};
 assert.equal(guidedRequest(guidedChoices(saved),selected,'Keep scope'),'Keep scope');
});
