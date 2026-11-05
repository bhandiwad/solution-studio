const {test}=require('node:test'),assert=require('node:assert/strict'),fs=require('fs'),path=require('path'),Module=require('module'),ts=require('typescript');
function load(api){
 const file=path.resolve(__dirname,'../../src/app/ntt/workspace-loader.ts');
 const output=ts.transpileModule(fs.readFileSync(file,'utf8'),{compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2022}}).outputText;
 const mod=new Module(file);mod.require=name=>{assert.equal(name,'./types');return {api};};mod._compile(output,file);
 return mod.exports.createWorkspaceLoader;
}
const deferred=()=>{let resolve,reject;const promise=new Promise((yes,no)=>{resolve=yes;reject=no});return {promise,resolve,reject}};

test('concurrent workspace requests share a single request within the same mounted workspace',async()=>{
 const pending=deferred();let calls=0;
 const request=load()(()=>{calls++;return pending.promise});
 const first=request('sales'),second=request('sales');
 assert.equal(first,second);assert.equal(calls,1);
 const snapshot={role:'sales',deals:[]};pending.resolve(snapshot);
 assert.equal(await first,snapshot);assert.equal(await second,snapshot);
});

test('different roles do not reuse each other’s workspace response',async()=>{
 const calls=[];const request=load()(async role=>{calls.push(role);return {role,deals:[]}});
 const [sales,finance]=await Promise.all([request('sales'),request('finance')]);
 assert.deepEqual(calls,['sales','finance']);assert.equal(sales.role,'sales');assert.equal(finance.role,'finance');
});

test('a completed request is not cached across subsequent saves or approvals',async()=>{
 let calls=0;const request=load()(async()=>({revision:++calls}));
 assert.equal((await request('architect')).revision,1);
 assert.equal((await request('architect')).revision,2);
});

test('failed requests are evicted so Retry makes a fresh request',async()=>{
 let calls=0;const request=load()(async()=>{if(++calls===1)throw Error('Unavailable');return {role:'sales'}});
 await assert.rejects(request('sales'),/Unavailable/);
 assert.equal((await request('sales')).role,'sales');assert.equal(calls,2);
});

test('default workspace reads retain role scoping and provide a bounded request signal',async()=>{
 let received;
 const request=load(async(...args)=>{received=args;return {role:'product'}})();
 await request('product');
 assert.equal(received[0],'?role=product');assert.equal(received[1],undefined);
 assert.ok(received[2].signal instanceof AbortSignal);assert.equal(received[2].signal.aborted,false);
});
