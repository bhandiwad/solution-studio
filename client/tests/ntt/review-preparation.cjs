const {test}=require('node:test'),assert=require('node:assert/strict'),fs=require('fs'),path=require('path'),Module=require('module'),ts=require('typescript');
function load(api){
 const file=path.resolve(__dirname,'../../src/app/ntt/review-preparation.ts');
 const output=ts.transpileModule(fs.readFileSync(file,'utf8'),{compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2022}}).outputText;
 const mod=new Module(file);mod.require=name=>{assert.equal(name,'./types');return {api};};mod._compile(output,file);
 return mod.exports.loadReviewPreparation;
}
const saved={id:'opportunity-24',revision:3,status:'draft',solution:{name:'24 VMs'},review_plan:{token:'before-update',assumptions:[]}};

test('opening review refreshes a stale token and assumptions even at the same saved revision',async()=>{
 const paths=[];const fresh={...saved,review_plan:{token:'current-token',assumptions:['Daily backup retained for 30 days']}};
 const prepare=load(async path=>{paths.push(path);return fresh;});
 const actual=await prepare(saved,false,'sales');
 assert.deepEqual(paths,['/deals/opportunity-24?role=sales']);
 assert.equal(actual,fresh);assert.equal(actual.review_plan.token,'current-token');
 assert.deepEqual(actual.review_plan.assumptions,['Daily backup retained for 30 days']);
 assert.equal(saved.review_plan.token,'before-update');
 const next={...fresh,review_plan:{token:'next-policy',assumptions:['Updated retention policy']}};
 assert.equal((await load(async()=>next)(actual,false,'sales')).review_plan.token,'next-policy');
});

test('unsaved edits block refresh so they cannot be replaced by the server snapshot',async()=>{
 let requests=0;const prepare=load(async()=>{requests++;return saved;});
 await assert.rejects(()=>prepare(saved,true,'architect'),/Save the solution/);
 assert.equal(requests,0);
});

test('latest revision is returned intact while unavailable or already submitted plans cannot open',async()=>{
 const latest={...saved,revision:4,solution:{name:'Revised scope'}};
 assert.equal(await load(async()=>latest)(saved,false,'architect'),latest);
 await assert.rejects(()=>load(async()=>({...latest,status:'in_review'}))(saved,false,'sales'),/already in review/);
 await assert.rejects(()=>load(async()=>({...latest,review_plan:undefined}))(saved,false,'sales'),/preparation is unavailable/);
});
