const {test}=require('node:test'),assert=require('node:assert/strict'),fs=require('fs'),path=require('path'),Module=require('module'),ts=require('typescript');
function load(api){
 const file=path.resolve(__dirname,'../../src/app/ntt/deal-update.ts');
 const output=ts.transpileModule(fs.readFileSync(file,'utf8'),{compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2022}}).outputText;
 const mod=new Module(file);mod.require=name=>{assert.equal(name,'./types');return {api};};mod._compile(output,file);
 return mod.exports.loadDealUpdate;
}
const saved={id:'opportunity-24',revision:3,status:'draft',solution:{name:'24 VMs'},events:[]};

test('a completed mutation renders its complete response without another expensive detail request',async()=>{
 let requests=0;const update=load(async()=>{requests++;throw Error('Unexpected fetch');});
 const applied={...saved,revision:4,solution:{name:'Applied design'},events:[{action:'apply'}]};
 assert.equal(await update(saved,applied,'architect'),applied);
 assert.equal(requests,0);
});

test('research carrying the unchanged deal refreshes history even when the revision did not change',async()=>{
 const paths=[];const refreshed={...saved,events:[{action:'research',detail:{proposal_id:'proposal-1'}}]};
 const update=load(async path=>{paths.push(path);return refreshed;});
 assert.equal(await update(saved,saved,'sales'),refreshed);
 assert.deepEqual(paths,['/deals/opportunity-24?role=sales']);
});

test('same-revision evidence and release mutations retain the actual returned full deal',async()=>{
 const updated={...saved,release_state:{status:'cpq_reconciled',quote_ready:true}};
 const update=load(async()=>{throw Error('Unexpected fetch');});
 assert.equal(await update(saved,updated,'finance'),updated);
});

test('research refresh errors remain actionable rather than replacing saved state',async()=>{
 const update=load(async()=>{throw Error('Opportunity could not be loaded');});
 await assert.rejects(()=>update(saved,saved,'sales'),/could not be loaded/);
 assert.deepEqual(saved.events,[]);
});

test('mutation responses without event payloads preserve known conversation history',async()=>{
 const current={...saved,events:[{action:'conversation',id:'chat-1'}]};
 const next={id:saved.id,revision:4,solution:{name:'Applied design'}};
 const update=load(async()=>{throw Error('Unexpected fetch');});
 const actual=await update(current,next,'architect');
 assert.equal(actual.revision,4);assert.equal(actual.solution,next.solution);
 assert.deepEqual(actual.events,current.events);assert.equal(next.events,undefined);
});

test('events from a different opportunity are never carried into the response',async()=>{
 const current={...saved,events:[{action:'conversation',id:'private-history'}]};
 const next={id:'different-opportunity',revision:1,solution:{name:'New design'}};
 assert.equal(await load(async()=>{throw Error('Unexpected fetch');})(current,next,'sales'),next);
});
