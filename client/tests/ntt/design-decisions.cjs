const {test}=require('node:test'),assert=require('node:assert/strict'),fs=require('fs'),path=require('path'),Module=require('module'),ts=require('typescript');
const React=require('react'),{renderToStaticMarkup}=require('react-dom/server');
const file=path.resolve(__dirname,'../../src/app/ntt/design-decisions.tsx');
const compiled=ts.transpileModule(fs.readFileSync(file,'utf8'),{compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2022,jsx:ts.JsxEmit.ReactJSX}}).outputText;
const mod=new Module(file);mod.paths=Module._nodeModulePaths(path.dirname(file));mod._compile(compiled,file);
const render=solution=>renderToStaticMarkup(React.createElement(mod.exports.default,{solution,editable:true,onChange:()=>{}}));
test('legacy source platform requires an explicit supported target and cannot select VMware',()=>{
 const html=render({platform:'vmware',baseline:{},nodes:[]});
 assert.match(html,/<option value="" disabled="" selected="">Select a supported target<\/option>/);
 assert.doesNotMatch(html,/<option value="vmware"/);
 assert.doesNotMatch(html,/<option value="openshift_virtualization" selected/);
});
test('target selector offers exactly the four supported platforms',()=>{
 for(const [value,label] of [['openshift_virtualization','NTT Dedicated Private Cloud'],['aws','AWS'],['azure','Azure'],['gcp','GCP']]){
  const html=render({platform:value,nodes:[]});
  assert.ok(html.includes(`<option value="${value}" selected="">${label}</option>`));
  assert.equal((html.match(/<option /g)||[]).length,5);
  assert.doesNotMatch(html,/<option value="(?:vmware|openshift_containers|mixed)"/);
 }
});
test('missing and retired target values cannot silently choose a platform',()=>{
 for(const platform of [undefined,'unknown','openshift_containers','mixed']){
  const html=render({platform,nodes:[]});
  assert.match(html,/<option value="" disabled="" selected="">Select a supported target<\/option>/);
 }
});
