const {test}=require('node:test'),assert=require('node:assert/strict'),fs=require('fs'),path=require('path'),Module=require('module'),ts=require('typescript');
const React=require('react'),{renderToStaticMarkup}=require('react-dom/server');
const modules=new Map();
function compile(name){const file=path.resolve(__dirname,'../../src/app/ntt/'+name);if(modules.has(file))return modules.get(file).exports;const mod=new Module(file);mod.paths=Module._nodeModulePaths(path.dirname(file));modules.set(file,mod);const original=mod.require.bind(mod);mod.require=id=>id.endsWith('.css')?{}:id==='./types'?compile('types.ts'):id==='./migration-types'?compile('migration-types.ts'):original(id);mod._compile(ts.transpileModule(fs.readFileSync(file,'utf8'),{compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2022,jsx:ts.JsxEmit.ReactJSX}}).outputText,file);return mod.exports;}
const {default:CostExplorer,defaultCostInputs,costInputsForAssessment,costInputError,CostSummary,CostCharts}=compile('cost-explorer.tsx');
const result={currency:'USD',inputs:defaultCostInputs(),summary:{source_annual:'10000',target_annual:'8000',source_total:'30000',target_total:'25000',savings_total:'5000',savings_percent:'16.67',target_one_time:'1000'},lines:[],yearly:[{year:1,source_cumulative:'10000',target_cumulative:'9000',savings_cumulative:'1000'},{year:3,source_cumulative:'30000',target_cumulative:'25000',savings_cumulative:'5000'}]};
test('cost explorer shows server projections and separate one-time costs',()=>{const html=renderToStaticMarkup(React.createElement(CostSummary,{result}));assert.match(html,/\$5,000/);assert.match(html,/\$25,000/);assert.match(html,/\$1,000/);assert.doesNotMatch(html,/ROI|payback/i);});
test('negative and unknown scenarios do not claim a benefit',()=>{const negative=renderToStaticMarkup(React.createElement(CostSummary,{result:{...result,summary:{...result.summary,savings_total:'-500',savings_percent:'-5'}}}));assert.match(negative,/Cost increase/);const unknown=renderToStaticMarkup(React.createElement(CostSummary,{result:{...result,summary:{...result.summary,savings_total:null,savings_percent:null}}}));assert.match(unknown,/Not calculated/);assert.doesNotMatch(unknown,/16.7%/);});
test('chart table uses server values and labels annualized costs',()=>{const html=renderToStaticMarkup(React.createElement(CostCharts,{result}));assert.match(html,/cumulative source and target economic cost/);assert.match(html,/\$25,000/);assert.match(html,/\$5,000/);});
test('editable assumptions accept explicit zero and reject partial or negative costs',()=>{const input=defaultCostInputs();assert.equal(costInputError(input),null);assert.equal(costInputError({...input,overrides:{source:{storage:'0'}}}),null);assert.ok(costInputError({...input,migration_one_time:''}));assert.ok(costInputError({...input,target_escalation:'31'}));assert.ok(costInputError({...input,additional:[{id:'1',label:'',side:'source',cadence:'monthly',quantity:'1',unit_cost:'0'}]}));});
test('new cost scenarios default to imported licences and preserve explicit renewal choices',()=>{
 assert.equal(defaultCostInputs().source_product,'imported');assert.equal(defaultCostInputs('vvf').source_product,'vvf');assert.equal(defaultCostInputs('vcf').source_product,'vcf');
 assert.equal(defaultCostInputs('renewals').source_product,'vvf');assert.equal(defaultCostInputs('unknown').source_product,'imported');
 const props={deal:{id:'a',revision:2,solution:{migration:{settings:{source_product:'vcf'}}}},role:'architect',onBack:()=>{}};
 const saved=renderToStaticMarkup(React.createElement(CostExplorer,props));assert.match(saved,/<option value="vcf" selected="">VCF renewal/);
 const preview=renderToStaticMarkup(React.createElement(CostExplorer,{...props,assessment:{settings:{source_product:'imported'}}}));assert.match(preview,/<option value="imported" selected="">Imported licences/);assert.doesNotMatch(preview,/<option value="vcf" selected=""/);
 const renewals=renderToStaticMarkup(React.createElement(CostExplorer,{...props,assessment:{settings:{source_product:'renewals'}}}));assert.match(renewals,/<option value="vvf" selected="">VVF renewal/);
});
test('saved cost comparison labels distinguish imported licences from a renewal alternative',()=>{
 const html=renderToStaticMarkup(React.createElement(CostSummary,{result,comparison:{...result,name:'Imported baseline'}}));assert.match(html,/3 years · Imported licences/);assert.doesNotMatch(html,/IMPORTED/);
 const renewal=renderToStaticMarkup(React.createElement(CostSummary,{result,comparison:{...result,inputs:{...result.inputs,source_product:'vvf'},name:'Renewal'}}));assert.match(renewal,/3 years · VVF renewal/);
});
test('legacy imported cost scenarios resolve to renewal choices without changing saved explicit scenarios or costs',()=>{
 const assessment={settings:{source_product:'imported'},licensing:{baseline:{kind:'legacy_renewal',requested_product:'imported',effective_products:['vvf','vcf']}}};
 const original={...defaultCostInputs(),name:'Legacy source',overrides:{target:{storage:'42'}}};
 const resolved=costInputsForAssessment(original,assessment);assert.equal(resolved.source_product,'vvf');assert.equal(original.source_product,'imported');assert.deepEqual(resolved.overrides,original.overrides);
 assert.equal(costInputsForAssessment(defaultCostInputs('vcf'),assessment).source_product,'vcf');
 const html=renderToStaticMarkup(React.createElement(CostExplorer,{deal:{id:'a',revision:2,solution:{}},assessment,role:'architect',onBack:()=>{}}));assert.match(html,/<option value="vvf" selected="">VVF renewal/);assert.match(html,/<option value="vcf">VCF renewal/);assert.doesNotMatch(html,/<option value="imported"/);
 const modern={...assessment,licensing:{baseline:{kind:'imported_inventory',effective_products:['imported']}}};assert.equal(costInputsForAssessment(original,modern).source_product,'imported');
});
