const {test}=require('node:test'),assert=require('node:assert/strict'),fs=require('fs'),path=require('path'),Module=require('module'),ts=require('typescript');
const React=require('react'),{renderToStaticMarkup}=require('react-dom/server');
const cache=new Map();
function compile(name){
 const file=path.resolve(__dirname,'../../src/app/ntt/'+name);if(cache.has(file))return cache.get(file).exports;
 const output=ts.transpileModule(fs.readFileSync(file,'utf8'),{compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2022,jsx:ts.JsxEmit.ReactJSX}}).outputText;
 const mod=new Module(file);mod.paths=Module._nodeModulePaths(path.dirname(file));cache.set(file,mod);const original=mod.require.bind(mod);
 mod.require=id=>id.endsWith('.css')?{}:id==='./canvas'?{default:()=>null}:id.startsWith('./')?compile(id.slice(2)+(fs.existsSync(path.resolve(path.dirname(file),id+'.ts'))?'.ts':'.tsx')):original(id);mod._compile(output,file);return mod.exports;
}
const Reviews=compile('reviews.tsx').default,ChangePlan=compile('change-plan.tsx').default;
const {catalogSpec}=compile('types.ts');
const render=(component,props)=>renderToStaticMarkup(React.createElement(component,props));
test('DPC approval subtotal retains USD instead of inheriting the legacy INR formatter default',()=>{
 const html=render(Reviews,{deal:{solution:{discount:0,pricebook:'NTT-DPC-PLANNING-2026-10-15',nodes:[]},pricing:{currency:'USD',monthly:2500,lines:[]},status:'draft',review_work:{title:'Sales review',instruction:'Review pricing',status:'not_requested',items:[],my_items:[],roles:[]}},role:'sales',dirty:false,onUpdate:async()=>{},onNavigate:()=>{},onRule:()=>{},onPolicy:()=>{}});
 assert.match(html,/\$2,500/);assert.doesNotMatch(html,/₹/);
});
const node=(id,sku)=>({id,sku,label:id,quantity:1,zone:'Primary'});
const catalog=[{id:'host',price:1000,one_time:false},{id:'vm',price:200,one_time:false}];
const current={pricebook:'NTT-DPC-PLANNING-2026-10-15',discount:0,nodes:[node('host-1','host'),node('vm-1','vm')],edges:[],management:{nodes:{'vm-1':{cost_treatment:'included'}}}};
test('MACD comparison excludes VM allocations already covered by dedicated hosts',()=>{
 const solution={...current,baseline:{solution:structuredClone(current),source:'CMDB',snapshot_id:'snapshot-1'}};
 const html=render(ChangePlan,{solution,catalog,editable:false,onChange:()=>{},onApply:async()=>{},baselineMonthly:1000});
 assert.match(html,/Current \$1,000\/month → Proposed \$1,000\/month/);assert.match(html,/Difference \$0\/month/);assert.doesNotMatch(html,/\$1,200|₹/);
});
test('MACD refuses to subtract an INR baseline from a USD target without FX',()=>{
 const baseline={...structuredClone(current),pricebook:'NTT-SOURCE-2026-10-08'};
 const solution={...current,baseline:{solution:baseline,source:'CMDB',snapshot_id:'snapshot-1'}};
 const html=render(ChangePlan,{solution,catalog,editable:false,onChange:()=>{},onApply:async()=>{},baselineMonthly:80000});
 assert.match(html,/Current ₹80,000\/month → Proposed \$1,000\/month/);assert.match(html,/approved FX required for a delta/);assert.doesNotMatch(html,/Difference/);
});
test('VM source JSON is formatted without altering catalog attributes or hiding existing prose',()=>{
 const item={family:'compute_vm',cpu:2,memory:4,spec:'{"vcpu":2,"ram_gib":4,"family":"C"}'};
 const before=JSON.stringify(item);assert.equal(catalogSpec(item),'2 vCPU · 4 GiB RAM');assert.equal(JSON.stringify(item),before);
 assert.equal(catalogSpec({...item,spec:'Linux VM · subject to guest support'}),'Linux VM · subject to guest support');
 assert.equal(catalogSpec({family:'compute_vm',cpu:0,memory:0,spec:'{"vcpu":8,"ram_gib":32,"disk_gib":100}'}),'8 vCPU · 32 GiB RAM · 100 GiB disk');
 assert.equal(catalogSpec({family:'compute_vm',cpu:0,memory:0,spec:'{"vcpu":null,"ram_gib":null}'}),'VM sizing requires review');
 assert.equal(catalogSpec(undefined),'');
});
