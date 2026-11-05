const test=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path'),Module=require('node:module'),ts=require('typescript'),React=require('react'),{renderToStaticMarkup}=require('react-dom/server');
const file=path.resolve(__dirname,'../../src/app/ntt/proposal-workload-changes.tsx');
const compiled=ts.transpileModule(fs.readFileSync(file,'utf8'),{compilerOptions:{jsx:ts.JsxEmit.ReactJSX,module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2020}}).outputText;
const mod=new Module(file,module);mod.filename=file;mod.paths=module.paths;const original=mod.require.bind(mod);
mod.require=id=>id==='./types'?{label:value=>value.replaceAll('_',' ')}:original(id);mod._compile(compiled,file);
const View=mod.exports.default;
test('component proposal shows exact changes and explicit clearing without changing another component',()=>{
 const solution={nodes:[{id:'db-a',label:'Orders PostgreSQL'},{id:'db-b',label:'Reports MySQL'}],workload_inputs:{'db-a':{db_data_gib:100,db_iops:500},'db-b':{db_data_gib:30}}};
 const before=JSON.stringify(solution);
 const html=renderToStaticMarkup(React.createElement(View,{solution,proposal:{workload_updates:[{id:'db-a',values:{db_data_gib:200},remove_fields:['db_iops']}]},schema:{db_data_gib:{label:'Data (GiB)'},db_iops:{label:'IOPS'}}}));
 assert.match(html,/Orders PostgreSQL/);assert.match(html,/Data \(GiB\)/);assert.match(html,/100 → <b>200<\/b>/);assert.match(html,/500 → <b>Clear input<\/b>/);
 assert.doesNotMatch(html,/Reports MySQL/);assert.equal(JSON.stringify(solution),before);
});
test('false, empty arrays and missing values remain distinct in preview',()=>{
 const html=renderToStaticMarkup(React.createElement(View,{solution:{nodes:[{id:'vm',label:'VM'}]},proposal:{workload_updates:[{id:'vm',values:{measurement_covers_peak:false,member_ids:[]},remove_fields:[]}]}}));
 assert.match(html,/Not captured → <b>No<\/b>/);assert.match(html,/Not captured → <b>None<\/b>/);
});
test('profile-only proposal counts as a change in the discovery apply flow',()=>{
 const source=fs.readFileSync(path.resolve(__dirname,'../../src/app/ntt/discovery.tsx'),'utf8');
 assert.match(source,/const hasChanges=proposal&&.*\(proposal\.workload_updates\?\.length\|\|0\)/);
 assert.match(source,/<WorkloadProposalChanges proposal=/);
});
