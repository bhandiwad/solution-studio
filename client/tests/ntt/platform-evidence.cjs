const {test}=require('node:test'),assert=require('node:assert/strict'),fs=require('fs'),path=require('path'),Module=require('module'),ts=require('typescript');
const React=require('react'),{renderToStaticMarkup}=require('react-dom/server');
function compile(relative){const file=path.resolve(__dirname,relative);const output=ts.transpileModule(fs.readFileSync(file,'utf8'),{compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2022,jsx:ts.JsxEmit.ReactJSX}}).outputText;const mod=new Module(file);mod.paths=Module._nodeModulePaths(path.dirname(file));return {file,output,mod};}
const types=compile('../../src/app/ntt/types.ts');types.mod._compile(types.output,types.file);
const component=compile('../../src/app/ntt/platform-evidence.tsx');const original=component.mod.require.bind(component.mod);component.mod.require=name=>name==='./types'?types.mod.exports:original(name);component.mod._compile(component.output,component.file);
const base={id:'deal-1',revision:3,solution:{platform:'openshift_virtualization',facts:{},management:{target:'openshift_virtualization',version:4,nodes:{},attestations:{}}}};
function render(role,dirty=false,deal=base){return renderToStaticMarkup(React.createElement(component.mod.exports.default,{deal,role,dirty,onApplied:()=>{}}));}
test('platform evidence directs each persona to its permitted work',()=>{
 const product=render('product');assert.equal((product.match(/Record reviewed evidence/g)||[]).length,1);assert.match(product,/OpenShift edition and entitlement/);
 const finance=render('finance');assert.doesNotMatch(finance,/Record reviewed evidence<\/button>/);assert.match(finance,/Ask an assigned reviewer/);
 const delivery=render('delivery');assert.equal((delivery.match(/Record reviewed evidence/g)||[]).length,2);
});
test('unsaved designs disable evidence recording and stale evidence stays visible',()=>{
 const dirty=render('architect',true);assert.equal((dirty.match(/<button disabled="">Record reviewed evidence/g)||[]).length,5);assert.match(dirty,/Save architecture changes/);
 const deal=structuredClone(base);deal.solution.management.attestations.owner={status:'stale',actor:'Architect A',role:'architect',revision:2,fields:{service_owner:'NTT Operations',source:'Signed responsibility record'}};
 const stale=render('architect',false,deal);assert.match(stale,/Stale/);assert.match(stale,/NTT Operations/);assert.match(stale,/architecture or sizing changed/);
});
test('cloud target has no OpenShift entitlement attestation action',()=>{
 const deal=structuredClone(base);deal.solution.management.target='aws';deal.solution.platform='aws';
 const html=render('product',false,deal);assert.match(html,/Not Applicable/);assert.doesNotMatch(html,/Record reviewed evidence<\/button>/);
});
