const {test}=require('node:test'),assert=require('node:assert/strict'),fs=require('fs'),path=require('path'),Module=require('module'),ts=require('typescript');
const file=path.resolve(__dirname,'../../src/app/ntt/types.ts');
const compiled=ts.transpileModule(fs.readFileSync(file,'utf8'),{compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2022}}).outputText;
const mod=new Module(file);mod._compile(compiled,file);const {errorMessage,api}=mod.exports;
test('backend errors are displayed as readable messages',()=>{
 assert.equal(errorMessage('{"error":"Please retry shortly."}'),'Please retry shortly.');
 assert.equal(errorMessage('Connection failed.'),'Connection failed.');
 assert.equal(errorMessage(JSON.stringify({error:JSON.stringify({error:'Nested failure'})})),'Nested failure');
 assert.equal(errorMessage(null),'The request could not be completed.');
});
test('API unwraps proxy errors without hiding failure',async()=>{
 const original=global.fetch;
 try{global.fetch=async()=>({ok:false,json:async()=>({error:'{"error":"Your solution has not changed."}'})});await assert.rejects(()=>api('/deals/test'),{message:'Your solution has not changed.'});}finally{global.fetch=original;}
});

test('annual subscriptions retain precision until their line total and use the correct currency',()=>{
 const {unitPrice,money,solutionCurrency,includedCost}=mod.exports;
 assert.equal(Math.round(unitPrice({price:208.33333333333334,annual_price:2500},{},0)*9*100)/100,1875);
 assert.equal(solutionCurrency({pricebook:'NTT-DPC-PLANNING-2026-10-15'}),'USD');
 assert.ok(money(1875,'USD').includes('$'));assert.ok(!money(1875,'USD').includes('₹'));
 assert.equal(includedCost({management:{nodes:{vm:{cost_treatment:'included'}}}},'vm'),true);
});
