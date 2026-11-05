const {test}=require('node:test'),assert=require('node:assert/strict'),fs=require('fs'),path=require('path'),Module=require('module'),ts=require('typescript');
const React=require('react'),{renderToStaticMarkup}=require('react-dom/server');
const modules=new Map();
function compile(name){
 const file=path.resolve(__dirname,'../../src/app/ntt/'+name);
 if(modules.has(file))return modules.get(file).exports;
 const output=ts.transpileModule(fs.readFileSync(file,'utf8'),{compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2022,jsx:ts.JsxEmit.ReactJSX}}).outputText;
 const mod=new Module(file);mod.paths=Module._nodeModulePaths(path.dirname(file));modules.set(file,mod);
 const original=mod.require.bind(mod);mod.require=id=>id.endsWith('.css')?{}:id==='./migration-types'?compile('migration-types.ts'):id==='./source-license-bom'?compile('source-license-bom.tsx'):original(id);
 mod._compile(output,file);return mod.exports;
}
const {defaultMigrationSettings,migrationInitialSettings,migrationSelectedIds,migrationAssessmentKey,migrationAmount,migrationEvidence,migrationRetirementPatch,migrationRetainedCorePatch,migrationInputError,migrationScenarioLabel,migrationOptionsKey}=compile('migration-types.ts');
const MigrationPanel=compile('migration-panel.tsx').default;
const workloads=[{id:'vm-1',name:'Payments',vcpu:8,ram_gib:32,disk_gib:120,guest_os:'Linux',power_state:'poweredOn',site:'Mumbai',cluster_label:'Production'},{id:'vm-2',name:'Archive',vcpu:2,ram_gib:8,disk_gib:300,guest_os:'Linux',power_state:'poweredOff',site:'Mumbai',cluster_label:'Production'}];
const source={source_type:'vmware',input_format:'rvtools',fingerprint:'123456789abcdef',workloads,hosts:[{id:'host-1',name:'Source host',sockets:2,physical_cores:128,threads:128,cores_per_socket:64,proposed_cores_per_socket:32,proposed_physical_cores:64,status:'discrepancy',issues:['Reported cores match thread count. Confirm physical cores.']}],clusters:[{name:'Production'}],core_count:{status:'discrepancy',value:null,reported_value:128,proposed_value:64}};
const opportunity={id:'migration-1',revision:1,solution:{platform:'openshift_virtualization',mode:'dedicated',workloads,nodes:[],edges:[],intake:{source_estate:source}}};
const scenario=product=>({product,currency:'USD',status:'incomplete',source_annual:null,target_annual:'12000',retained_annual:null,savings_annual:null,savings_percent:null,issues:['Confirm source physical cores.','Retirement evidence required.']});
const assessment={settings:defaultMigrationSettings(),source,target:{target:'ntt_dpc',node_counts:{primary:{worker:3,management_host:2,control_plane:3,infra:3}},licensing:{lines:[]}},workloads:workloads.map(w=>({id:w.id,name:w.name,in_scope:true,capacity:{status:'unknown'},compatibility:{status:'unknown'},status:'needs_evidence',evidence_gaps:['guest_support','dependency_mapping']})),licensing:{scenarios:[scenario('vvf'),scenario('vcf')],target:{lines:[]}},tco:{status:'incomplete',missing_inputs:['source.hardware','target.hardware','migration.one_time']}};
assessment.licensing.benefit={version:'licensing-benefit-v1',scope:'platform_licensing',currency:'USD',basis:'list_planning_rates',non_licensing_assumption:'equal',included:['OVE','ACM','Portworx','AAP'],excluded:['storage','hardware','operations','migration_one_time'],status:'incomplete',target_components:[],quote_ready:false,scenarios:assessment.licensing.scenarios.map(row=>({...row,horizons:[3,5].map(years=>({years,status:'incomplete',source_total:null,target_total:null,retained_total:null,target_plus_retained_total:null,savings_total:null})),yearly:[]}))};
function render(extra={}){return renderToStaticMarkup(React.createElement(MigrationPanel,{opportunity,sourceEstate:source,onAssess:()=>{},onApply:()=>{},onNavigate:()=>{},...extra}));}

test('migration estimate never renders absent costs as zero or a savings percentage',()=>{
 assert.equal(migrationAmount(null),'Not calculated');assert.equal(migrationAmount(undefined),'Not calculated');assert.equal(migrationAmount(''),'Not calculated');
 assert.equal(migrationAmount('0','USD'),'$0');
 const html=render({assessment});assert.match(html,/Savings not calculated/);assert.match(html,/Retirement evidence required/);assert.doesNotMatch(html,/0\.0% reduction/);assert.match(html,/Savings not calculated/);
});
test('RVTools physical cores are read-only and do not require reconfirmation',()=>{
 const html=render();assert.match(html,/Physical cores per socket for Source host/);assert.match(html,/disabled="" value="64"/);assert.match(html,/RVTools host physical cores are used directly/);assert.doesNotMatch(html,/<input type="checkbox"[^>]*checked=""\/><span>I confirm/);
 assert.match(html,/128/);assert.match(html,/Reported cores match thread count/);
});
test('powered-off workloads are retained by default and role-limited actions stay disabled',()=>{
 const html=render({editable:false});assert.match(html,/Archive/);assert.match(html,/2 of 2 included/);assert.match(html,/Include powered-off VMs/);assert.match(html,/<button class="ntt-primary" disabled=""/);
 assert.equal(defaultMigrationSettings().include_powered_off,true);assert.equal(defaultMigrationSettings().dr_scope,'none');
});
test('unsupported cloud licensing scope does not display invented DPC savings or compute as licensing',()=>{
 const cloud=structuredClone(assessment);cloud.target={target:'aws',cloud_estimate:{annual:'3539.04',priced_subtotal:'3539.04',currency:'USD',native_currency:'USD',complete:true}};
 cloud.licensing.benefit={...cloud.licensing.benefit,status:'not_applicable',scenarios:[],issue:'Comparable platform subscription scope is not mapped for this target.'};
 const html=render({assessment:cloud});assert.match(html,/Not available/);assert.match(html,/Comparable platform subscription scope/);assert.doesNotMatch(html,/\$3,539/);assert.doesNotMatch(html,/Annual reduction/);
});
test('manual source hosts can be edited while RVTools source evidence cannot be overwritten',()=>{
 const callback=()=>{};assert.doesNotMatch(render({onSaveHosts:callback}),/>Manual source hosts</);
 const manual={...source,input_format:'manual'};assert.match(render({sourceEstate:manual,onSaveHosts:callback}),/Manual source hosts/);
});
test('partial pricing evidence is rejected while entirely unknown costs remain permissible',()=>{
 const defaults={...defaultMigrationSettings(),source_product:'vvf',comparison_scope:undefined};assert.equal(migrationInputError(defaults),null);
 assert.match(migrationInputError({...defaults,retained_licensed_cores:0}),/supporting contract/);
 assert.match(migrationInputError({...defaults,source_rates:{vvf:{rate:'100',currency:'USD',evidence:'',version:'1'}}}),/price date .* and evidence/);
 assert.match(migrationInputError({...defaults,fx:{from_currency:'EUR',to_currency:'USD',rate:'1.1',as_of:'',version:'1',evidence:''}}),/exchange rate/);
 assert.match(migrationInputError({...defaults,cost_inputs:{source:{hardware:{annual:0,currency:'USD',evidence:''}}}}),/cost evidence/);
 assert.equal(migrationInputError({...defaults,cost_inputs:{source:{hardware:{annual:0,currency:'USD',evidence:'No retained lease charges'}}}}),null);
 assert.match(migrationInputError({...defaults,fx:{from_currency:'EUR',to_currency:'USD',rate:'1.1',as_of:'2026-02-31',version:'1',evidence:'Treasury rate'}}),/effective date/);
 assert.equal(migrationInputError({...defaults,fx:{from_currency:'EUR',to_currency:'USD',rate:'1.1',as_of:'2026-10-15',version:'1',evidence:'Treasury rate'}}),null);
});
test('negative savings is a cost increase and all meaningful scenario edits invalidate comparison keys',()=>{
 assert.equal(migrationScenarioLabel({...scenario('vvf'),savings_annual:'-10'}),'Annual licence cost increase');
 const base={settings:defaultMigrationSettings(),corrections:[],confirm_core_corrections:false};
 assert.notEqual(migrationOptionsKey(base),migrationOptionsKey({...base,settings:{...base.settings,dr_scope:'all'}}));
 assert.notEqual(migrationOptionsKey(base),migrationOptionsKey({...base,corrections:[{host_id:'host-1',physical_cores_per_cpu:32}],confirm_core_corrections:true}));
 const ordered={settings:{...base.settings,target:'ntt_dpc'},corrections:[],confirm_core_corrections:false};assert.equal(migrationOptionsKey(base),migrationOptionsKey(ordered));
});
test('workload readiness remains unknown until technical evidence is supplied',()=>{
 const html=render({assessment});assert.match(html,/Review pending/);assert.match(html,/guest_support/);assert.match(html,/dependency_mapping/);assert.doesNotMatch(html,/Ready for review/);assert.match(html,/3 workload hosts \+ 2 management hosts/);
});
test('an already applied assessment opens its architecture instead of replaying an expired preview',()=>{
 const html=render({assessment,applied:true});assert.match(html,/View architecture/);assert.doesNotMatch(html,/Use this design/);
 const preview=render({assessment,applied:false});assert.match(preview,/Use this design/);
});
test('reopening a fresh preview restores assessed settings ahead of older persisted defaults',()=>{
 const current={...defaultMigrationSettings('aws'),selected_workload_ids:['vm-1'],dr_scope:'selected',dr_workload_ids:['vm-1'],reporting_currency:'EUR',fx:{from_currency:'USD',to_currency:'EUR',rate:'0.92',as_of:'2026-10-15',version:'1',evidence:'Finance approved rate'}};
 const restored=migrationInitialSettings(current,defaultMigrationSettings('ntt_dpc'));
 assert.equal(restored.target,'aws');assert.equal(restored.reporting_currency,'EUR');assert.deepEqual(restored.selected_workload_ids,['vm-1']);assert.deepEqual(restored.dr_workload_ids,['vm-1']);assert.equal(restored.fx.rate,'0.92');
 const completed={...assessment,settings:current,target:{target:'aws'}};
 const html=render({assessment:completed,initialSettings:defaultMigrationSettings('ntt_dpc')});assert.match(html,/<option(?: value="EUR")? selected="">EUR/);assert.match(html,/1 workloads in scope/);
 const reopenedOptions={settings:restored,corrections:[],confirm_core_corrections:false};assert.equal(migrationOptionsKey(reopenedOptions),migrationAssessmentKey(restored,workloads));
});
test('default all-workload selection normalizes identically when remounting an assessment',()=>{
 const settings=defaultMigrationSettings();const ids=migrationSelectedIds(settings,workloads);
 assert.deepEqual(ids,['vm-1','vm-2']);
 assert.equal(migrationAssessmentKey(settings,workloads),migrationOptionsKey({settings:{...settings,selected_workload_ids:ids},corrections:[],confirm_core_corrections:false}));
 const confirmed={...assessment,source:{...source,core_count:{status:'confirmed',value:64},hosts:source.hosts.map(host=>({...host,status:'confirmed',resolved_cores_per_socket:32}))}};
 const html=render({assessment:confirmed,applied:true});assert.match(html,/View architecture/);assert.doesNotMatch(html,/Source physical core counts need confirmation/);
});

function benefitAssessment({negative=false,years=3,retained=false}={}){
 const result=structuredClone(assessment);result.settings={...defaultMigrationSettings(),source_product:'renewals',years};
 const source='71240.40',target=negative?'80000.00':'38400.00',retainedAnnual=retained?'5000.00':'0.00';
 const savings=negative?'-8759.60':retained?'27840.40':'32840.40';
 const horizons=[3,5].map(years=>({years,status:'planning_estimate',source_total:String(Number(source)*years),target_total:String(Number(target)*years),retained_total:String(Number(retainedAnnual)*years),target_plus_retained_total:String((Number(target)+Number(retainedAnnual))*years),savings_total:String(Number(savings)*years)}));
 const yearly=[1,2,3,4,5].map(year=>({year,source_annual:source,target_annual:target,retained_annual:retainedAnnual,savings_annual:savings,source_cumulative:String(Number(source)*year),target_cumulative:String(Number(target)*year),retained_cumulative:String(Number(retainedAnnual)*year),target_plus_retained_cumulative:String((Number(target)+Number(retainedAnnual))*year),savings_cumulative:String(Number(savings)*year)}));
 result.licensing.benefit={...result.licensing.benefit,status:'planning_estimate',non_licensing_assumption_note:'Storage, hardware, network, backup and operating costs are assumed equal on both sides.',target_components:[{product:'ove',quantity:5,unit:'node/year',rate:'2500',native_currency:'USD',native_annual:'12500',annual:'12500',currency:'USD'},{product:'aap',quantity:42,unit:'VM/year',rate:'200',native_currency:'USD',native_annual:'8400',annual:'8400',currency:'USD'}],scenarios:['vvf','vcf'].map(product=>({product,status:'planning_estimate',currency:'USD',source_annual:source,target_annual:target,retained_annual:retainedAnnual,savings_annual:savings,savings_percent:negative?'-12.3':retained?'39.1':'46.1',issues:[],assumptions:['EUR to USD planning exchange rate 1.10.','Retained source cores: '+(retained?'32':'0')+'.'],horizons,yearly}))};
 result.tco={status:'planning_estimate',currency:'USD',years:3,scenarios:[{product:'vvf',source_annual:'150000',target_annual:'218412.60',savings:'-220000',payback_months:null,status:'planning_estimate'}],missing_inputs:[]};
 result.workloads=result.workloads.map(row=>({...row,capacity_mapped:true,presentation_status:'review_pending'}));
 result.readiness={capacity_mapped:2,capacity_pending:0,review_pending:2,ready_for_review:0,review_groups:[{id:'guest_support',label:'Guest operating systems',owner_role:'architect',owner_label:'Solution architect',status:'needs_evidence',scope:'workloads',workload_count:2,workload_ids:['vm-1','vm-2'],pending_count:2,blocked_count:0,action:'Confirm support for the target platform.'},{id:'management',label:'Management placement',owner_role:'architect',owner_label:'Solution architect',status:'needs_evidence',scope:'platform',site_count:1,workload_count:0,workload_ids:[],pending_count:1,blocked_count:0,action:'Confirm management placement.'}]};return result;
}
test('new and restored UI settings explicitly request platform licensing and retain editable licence inputs',()=>{
 assert.equal(defaultMigrationSettings().comparison_scope,'platform_licensing');
 const legacy={...defaultMigrationSettings()};delete legacy.comparison_scope;
 assert.equal(migrationInitialSettings(legacy).comparison_scope,'platform_licensing');
 const html=render({assessment:benefitAssessment()});
 assert.match(html,/Retained source licensed cores/);assert.match(html,/Rate evidence/);assert.match(html,/Exchange-rate evidence/);assert.doesNotMatch(html,/Cost assumptions &amp; overrides|Full TCO inputs|Edit planning rates/);
});
test('licensing headline uses benefit server totals while ignoring full TCO cost increases',()=>{
 const html=render({assessment:benefitAssessment()});
 assert.match(html,/Licensing benefit/);assert.match(html,/Source licences \/ year/);assert.match(html,/Target licences \/ year/);assert.match(html,/\$71,240/);assert.match(html,/\$38,400/);assert.match(html,/46.1%/);assert.match(html,/\$98,521/);
 assert.match(html,/Other costs assumed equal/);assert.match(html,/List planning rates · before discounts/);assert.match(html,/OVE · ACM · Portworx · AAP/);
 assert.doesNotMatch(html,/Annualized cost comparison|Modeled payback|ROI|net benefit|\$220,000|\$218,413/);
 assert.match(html,/Cumulative licensing cost projection over 3 years/);assert.match(html,/EUR to USD planning exchange rate 1.10/);
});
test('five-year licensing comparison uses server horizons and projections with retained source included',()=>{
 const current=benefitAssessment({years:5,retained:true});
 current.licensing.benefit.scenarios[0].horizons[1].savings_total='139203.99';
 const html=render({assessment:current});assert.match(html,/5-year licensing savings/);assert.match(html,/\$139,204/);assert.match(html,/Year 5/);assert.match(html,/\+ \$5,000 retained source \/ year/);assert.match(html,/Target and retained: \$217,000/);assert.match(html,/Target \+ retained/);
});
test('licensing increases are not converted into positive savings',()=>{
 const html=render({assessment:benefitAssessment({negative:true})});assert.match(html,/Annual increase/);assert.match(html,/3-year licence cost increase/);assert.match(html,/12.3%/);assert.match(html,/higher cost \/ year/);assert.match(html,/cost-increase/);assert.doesNotMatch(html,/cost-benefit/);
});
test('mapped capacity does not approve compatibility and grouped site work is distinguished',()=>{
 const html=render({assessment:benefitAssessment()});assert.match(html,/<strong>2<\/strong> capacity mapped/);assert.match(html,/Guest operating systems/);assert.match(html,/Solution architect · 2 workloads/);assert.match(html,/Solution architect · 1 site/);assert.match(html,/<td>Mapped<\/td><td>Review pending/);assert.match(html,/<strong>0<\/strong> reviewed/);
});
test('legacy assessments require an explicit refresh and never fall back to full TCO or licence card arithmetic',()=>{
 const current=benefitAssessment();delete current.licensing.benefit;delete current.settings.comparison_scope;
 const html=render({assessment:current});assert.match(html,/Calculate licensing benefit/);assert.match(html,/Refresh this assessment/);assert.match(html,/Savings not calculated/);assert.doesNotMatch(html,/\$220,000|\$218,413|Modeled payback|46.1%/);assert.match(html,/<button class="ntt-primary" disabled=""[^>]*>.*Use this design/);
});
test('hidden full-cost overrides cannot block licensing input validation but source price evidence still does',()=>{
 const settings={...defaultMigrationSettings(),source_product:'vvf',cost_inputs:{source:{hardware:{annual:'bad',currency:'USD',evidence:''}},migration:{one_time:'bad',currency:'USD',evidence:''}},planning_economics:{source_host_annual:-1}};
 assert.equal(migrationInputError(settings),null);
 assert.match(migrationInputError({...settings,source_rates:{vvf:{rate:'100',currency:'USD',evidence:'',version:'1'}}}),/price date .* and evidence/);
});
test('benefit target components use their explicit currency without mixing native amounts with report currency',()=>{
 const current=benefitAssessment();current.licensing.benefit.currency='EUR';current.licensing.benefit.scenarios[0].currency='EUR';
 current.licensing.benefit.target_components[0].annual='11363.64';current.licensing.benefit.target_components[0].currency='EUR';
 current.licensing.benefit.target_components[1].annual=null;
 const html=render({assessment:current});assert.match(html,/€11,364/);assert.match(html,/\$8,400/);assert.doesNotMatch(html,/€8,400/);
});
test('migration currency formatting uses western grouping for USD and EUR and Indian grouping for INR',()=>{
 assert.equal(migrationAmount('218412.60','USD'),'$218,413');assert.equal(migrationAmount('218412.60','EUR'),'€218,413');assert.equal(migrationAmount('218412.60','INR'),'₹2,18,413');
});

test('licensing comparison exposes actual FX, retirement evidence and excluded costs in its scope drawer',()=>{
 const current=benefitAssessment();current.licensing.benefit.excluded=['storage','guest_licences','security_appliances','migration_one_time'];current.licensing.benefit.assumption_references=[{key:'fx.EUR.USD',label:'Exchange rate',value:'1.10',unit:'USD/EUR',formula:'Native amount × rate',provenance:'manual',evidence:'Finance planning rate 2026-10-15'},{key:'source.retained_licensed_cores',label:'Retained source licensed cores',value:'0',unit:'physical cores',formula:'Full source retirement',provenance:'manual',evidence:'Planned retirement at renewal'}];
 const html=render({assessment:current});assert.match(html,/1.10 USD\/EUR/);assert.match(html,/0 physical cores/);assert.match(html,/Finance planning rate 2026-10-15/);assert.match(html,/Planned retirement at renewal/);assert.match(html,/Guest and database licences/);assert.match(html,/Security appliances and licences/);assert.match(html,/Migration and setup/);assert.match(html,/Platform licences only/);
});

test('guest OS assumptions, lifecycle reviews and version questions remain distinct from licence renewal scenarios',()=>{
 const current=benefitAssessment();
 const cases=[
  {guest_os:'Red Hat Enterprise Linux 9',status:'assumed_supported',label:'Assumed supported',action:'Use a maintained RHEL minor release; application certification is a separate review.'},
  {guest_os:'Windows Server 2016',status:'review_required',label:'Windows support ending soon',action:'Record an upgrade plan before 12 January 2027.'},
  {guest_os:'Ubuntu Linux (64-bit)',status:'version_required',label:'Ubuntu release needed',action:'Specify the Ubuntu release, for example 24.04 LTS.'},
 ];
 current.workloads=cases.map((entry,index)=>({...current.workloads[0],id:'os-'+index,name:'Guest '+index,guest_os:entry.guest_os,
  guest_os_support:{...entry,as_of:'2026-10-16',policy_version:'guest-os-support-2026-10-16-v1',sources:[{title:'Guest support matrix',url:'https://access.redhat.com/articles/4234591'}]},
  status:'needs_evidence',presentation_status:'review_pending',capacity_mapped:true,evidence_gaps:['Application compatibility']}));
 current.readiness={...current.readiness,capacity_mapped:3,review_pending:3,guest_os_assumed_supported:1};
 current.source.license_inventory={source_product:'unknown',summary:{product_names:['VMware vSphere 8 Enterprise Plus','VMware vCenter Server 8 Standard']}};
 const html=render({assessment:current,sourceEstate:{...source,workloads:current.workloads}});
 for(const entry of cases){assert.ok(html.includes(entry.guest_os));assert.ok(html.includes(entry.label));assert.ok(html.includes(entry.action));}
 assert.match(html,/Support basis/);assert.match(html,/2026-10-16/);assert.match(html,/https:\/\/access.redhat.com\/articles\/4234591/);
 assert.match(html,/Application compatibility/);assert.match(html,/Review pending/);
 assert.match(html,/Reported source: VMware vSphere 8 Enterprise Plus/);assert.match(html,/VMware vCenter Server 8 Standard/);
 assert.match(html,/Imported quantities establish inventory, not contract spend/);
 assert.match(html,/Source licences \/ year/);assert.match(html,/VVF renewal/);assert.doesNotMatch(html,/Current licences \/ year/);
});

function importedAssessment(){
 const current=benefitAssessment();current.settings.source_product='imported';
 const sourceBom={version:'source-licences-v1',status:'planning_estimate',currency:'USD',annual:'12000.00',priced_subtotal:'12000.00',replacement_value:'50000.00',issues:[],assumptions:['Retire imported source support at renewal.'],lines:[
  {id:'vsphere',product:'vsphere_enterprise_plus',label:'VMware vSphere Enterprise Plus',reported_metric:'cpuPackage',reported_total:16,reported_used:12,quantity:16,unit:'processor',cost_basis:'legacy_support',annual_rate:'625.00',annual_rate_currency:'USD',annual:'10000.00',replacement_rate:'3000.00',replacement_currency:'USD',replacement_value:'48000.00',status:'planning_estimate',issues:[],reference:{evidence:'Historical list price; annual support planning assumption.',as_of:'2026-10-16'},replacement_reference:{evidence:'Historical perpetual purchase list, not available as a current renewal.',as_of:'2023-01-01',url:'https://example.com/historical-price'}},
  {id:'vcenter',product:'vcenter_standard',label:'VMware vCenter Server Standard',reported_metric:'server',reported_total:1,reported_used:1,quantity:1,unit:'server instance',cost_basis:'legacy_support',annual_rate:'1800.00',annual_rate_currency:'EUR',annual:'2000.00',replacement_rate:'1800.00',replacement_currency:'EUR',replacement_value:'2000.00',status:'planning_estimate',issues:[],reference:{evidence:'Separate server-instance support estimate.'}},
 ]};
 const scenario={...current.licensing.benefit.scenarios[0],product:'imported',label:'Imported licences',source_annual:'12000.00',source_bom:sourceBom};
 current.licensing.scenarios=[scenario];current.licensing.benefit.scenarios=[scenario];return current;
}
test('automatic inventory selection is the default while explicit saved scenarios survive',()=>{
 assert.equal(defaultMigrationSettings().source_product,'unknown');
 assert.equal(defaultMigrationSettings().management_host_count,3);
 assert.equal(defaultMigrationSettings().consolidate_clusters,true);
 assert.equal(migrationInitialSettings({source_product:'vcf'},undefined).source_product,'vcf');
 assert.equal(migrationInitialSettings({source_product:'unknown'},undefined).source_product,'unknown');
 assert.match(render(),/<option value="unknown" selected="">Auto from inventory/);
 const html=render({assessment:importedAssessment()});assert.match(html,/<option value="imported" selected="">Imported licences/);
 assert.doesNotMatch(html,/Retained source licensed cores|Override annual rate \/ physical core/);
 assert.match(html,/Evidence that imported licence quantities are separately maintained/);
});
test('compare-both uses an explicit renewals setting instead of the legacy autodetection value',()=>{
 const options=render({initialSettings:{source_product:'renewals'}});assert.match(options,/<option value="renewals" selected="">Compare VVF and VCF renewals/);assert.match(options,/<option value="unknown">Auto from inventory/);
 assert.equal(migrationInitialSettings({source_product:'renewals'}).source_product,'renewals');
 const html=render({assessment:benefitAssessment()});assert.match(html,/<option value="vvf" selected="">VVF renewal/);assert.match(html,/<option value="vcf">VCF renewal/);
 assert.notEqual(migrationAssessmentKey({...defaultMigrationSettings(),source_product:'renewals'},workloads),migrationAssessmentKey(defaultMigrationSettings(),workloads));
});
test('source licence BoM preserves reported metrics and distinguishes recurring support from replacement value',()=>{
 const html=render({assessment:importedAssessment()});
 assert.match(html,/Source licence BoM/);assert.match(html,/VMware vSphere Enterprise Plus/);assert.match(html,/VMware vCenter Server Standard/);
 assert.match(html,/16 total/);assert.match(html,/12 used · cpuPackage/);assert.match(html,/1 used · server/);assert.match(html,/processor/);
 assert.match(html,/Annual support/);assert.match(html,/Annual recurring · USD/);assert.match(html,/Historical purchase value · USD/);
 assert.match(html,/€1,800.00 EUR/);assert.match(html,/<td>\$2,000<\/td>/);assert.doesNotMatch(html,/\$1,800.00 USD/);
 assert.match(html,/Historical purchase value is not a current offer or an annual saving/);assert.match(html,/\$50,000/);assert.match(html,/Historical price date: 2023-01-01/);assert.match(html,/https:\/\/example.com\/historical-price/);assert.match(html,/not available as a current renewal/);
 // Savings and projection remain the server scenario values; replacement values are never added locally.
 assert.match(html,/\$98,521/);assert.doesNotMatch(html,/\$148,521/);
});
test('ambiguous imported bundles keep the total unknown and show only the priced subtotal',()=>{
 const current=importedAssessment(),scenario=current.licensing.benefit.scenarios[0];
 scenario.source_bom={...scenario.source_bom,status:'incomplete',annual:null,priced_subtotal:'12345.67',replacement_value:null,issues:['Confirm that bundle and standalone licence quantities do not overlap.']};
 scenario.source_annual=null;scenario.savings_annual=null;scenario.savings_percent=null;scenario.horizons=scenario.horizons.map(row=>({...row,savings_total:null}));
 const html=render({assessment:current});assert.match(html,/Needs confirmation/);assert.match(html,/Annual recurring: <\/strong>Not calculated/);assert.match(html,/Priced subtotal: <\/strong>\$12,346/);assert.match(html,/do not overlap/);assert.match(html,/Savings not calculated/);assert.doesNotMatch(html,/0.0% reduction/);
});
test('empty source licence inventory is actionable and never falls back to a VVF scenario',()=>{
 const current=importedAssessment(),scenario=current.licensing.benefit.scenarios[0];scenario.source_bom={...scenario.source_bom,status:'incomplete',annual:null,lines:[],issues:['No vLicense inventory was imported. Supply the current licence inventory.']};scenario.source_annual=null;scenario.savings_annual=null;scenario.savings_percent=null;scenario.horizons=scenario.horizons.map(row=>({...row,savings_total:null}));
 const html=render({assessment:current});assert.match(html,/No vLicense inventory was imported/);assert.doesNotMatch(html,/<option value="vvf"/);assert.match(html,/Imported licences/);
});
test('source quantity evidence invalidates the assessment without using irrelevant retained core controls',()=>{
 const defaults=defaultMigrationSettings();const input={...defaults,source_product:'imported',source_inventory_evidence:'Entitlement register: separate allocations'};
 assert.notEqual(migrationAssessmentKey(defaults,workloads),migrationAssessmentKey(input,workloads));
 assert.equal(migrationInputError({...input,retained_licensed_cores:-1,source_rates:{vvf:{rate:'invalid',currency:'USD',evidence:'',version:'1'}}}),null);
 assert.equal(migrationInitialSettings(input).source_inventory_evidence,input.source_inventory_evidence);
});
test('separate vCenter is opt-in and changing it invalidates the assessment',()=>{
 const settings=defaultMigrationSettings();assert.equal(settings.source_vcenter_separate,false);
 const initial=render({assessment:importedAssessment()});assert.match(initial,/vCenter is separately maintained/);assert.doesNotMatch(initial,/<input type="checkbox"[^>]*checked=""[^>]*\/><span>vCenter is separately maintained/);
 const current=importedAssessment();current.settings.source_vcenter_separate=true;
 const selected=render({assessment:current});assert.match(selected,/<input type="checkbox"[^>]*checked=""[^>]*\/><span>vCenter is separately maintained/);
 assert.notEqual(migrationAssessmentKey(settings,workloads),migrationAssessmentKey({...settings,source_vcenter_separate:true},workloads));
});
test('explicit source retirement requires evidence and preserves conservative scope defaults',()=>{
 const settings=defaultMigrationSettings();assert.equal(settings.source_retention,undefined);
 for(const choice of ['all','none']){
  assert.match(migrationInputError({...settings,source_retention:choice}),/contract or retirement evidence/);
  assert.match(migrationInputError({...settings,source_retention:choice,retention_evidence:'  '}),/contract or retirement evidence/);
  assert.equal(migrationInputError({...settings,source_retention:choice,retention_evidence:'Approved retirement plan',selected_workload_ids:['vm-1']}),null);
 }
 const current=importedAssessment();current.settings.retained_licensed_cores=32;
 const scope=render({assessment:current});assert.match(scope,/Use migration scope/);assert.match(scope,/saved retained-core assumption keeps all source licences retained/);
 current.settings.source_retention='none';current.settings.retention_evidence='Partial migration has a separately approved platform retirement plan';
 const explicit=render({assessment:current});assert.match(explicit,/<option value="none" selected="">Retire all licences/);assert.match(explicit,/Partial migration has a separately approved platform retirement plan/);assert.doesNotMatch(explicit,/saved retained-core assumption keeps all/);
 assert.notEqual(migrationAssessmentKey(settings,workloads),migrationAssessmentKey(current.settings,workloads));
});
test('clearing optional inventory and retirement evidence omits the fields from the request',()=>{
 assert.equal(migrationEvidence(''),undefined);assert.equal(migrationEvidence('   '),undefined);assert.equal(migrationEvidence('Contract A'),'Contract A');
 const body=JSON.stringify({...defaultMigrationSettings(),source_inventory_evidence:migrationEvidence(''),retention_evidence:migrationEvidence(' ')});
 assert.doesNotMatch(body,/source_inventory_evidence|retention_evidence/);
});
test('included storage entitlements preserve reported capacity text and subscriptions have no historical purchase value',()=>{
 const SourceLicenseBom=compile('source-license-bom.tsx').default;
 const bom=importedAssessment().licensing.benefit.scenarios[0].source_bom;
 const base=bom.lines[0];
 bom.replacement_value='0';bom.lines=[{...base,id:'vvf',label:'VMware vSphere Foundation',cost_basis:'subscription',replacement_rate:null,replacement_value:null},{...base,id:'vsan',label:'VMware vSAN',cost_basis:'included',included_in:'VMware vSphere Foundation',reported_metric:'storageCapacity',reported_total:null,reported_total_text:'256 TiB',quantity:null,annual_rate:null,annual:null,replacement_rate:null,replacement_value:null,unit:'TiB'}];
 const html=renderToStaticMarkup(React.createElement(SourceLicenseBom,{bom}));
 assert.match(html,/256 TiB total/);assert.match(html,/Included entitlement/);assert.doesNotMatch(html,/Unknown total/);
 assert.match(html,/Historical purchase value: <\/strong>Not applicable/);assert.equal((html.match(/<td>Not applicable<\/td>/g)||[]).length,2);
});
test('matched source licence allocations show one provenance row per cluster without claiming verification',()=>{
 const SourceLicenseBom=compile('source-license-bom.tsx').default;
 const bom=importedAssessment().licensing.benefit.scenarios[0].source_bom;
 const legacy=renderToStaticMarkup(React.createElement(SourceLicenseBom,{bom}));assert.doesNotMatch(legacy,/Licence allocation/);
 bom.allocation={status:'reported_disjoint',rows:[{cluster:'CL-Prod',site:'Mumbai',product:'vcf',physical_cores:240,host_count:5,source_row:2},{cluster:'CL-NonProd',site:'Mumbai',product:'vvf',physical_cores:96,host_count:2,source_row:3}],issues:[],evidence:'vCluster license_model reconciled with reported host physical cores.'};
 const html=renderToStaticMarkup(React.createElement(SourceLicenseBom,{bom}));
 assert.match(html,/<details class="ntt-migration-detail"><summary>Licence allocation/);assert.match(html,/Cluster allocation matched/);assert.match(html,/Reported source allocation; physical inventory and contract entitlement remain unverified/);
 assert.equal((html.match(/CL-Prod/g)||[]).length,1);assert.equal((html.match(/CL-NonProd/g)||[]).length,1);
 assert.match(html,/<td>VCF<\/td><td>240<\/td><td>5<\/td><td>vCluster · row 2<\/td>/);assert.match(html,/<td>VVF<\/td><td>96<\/td><td>2<\/td><td>vCluster · row 3<\/td>/);
 assert.match(html,/Annual recurring: <\/strong>\$12,000/);
 bom.allocation={...bom.allocation,status:'unresolved',issues:['Cluster allocation does not match the imported licence quantity.']};
 const unresolved=renderToStaticMarkup(React.createElement(SourceLicenseBom,{bom}));assert.match(unresolved,/Allocation needs review/);assert.match(unresolved,/does not match/);assert.doesNotMatch(unresolved,/Cluster allocation matched/);
});
function legacyRenewalAssessment(){
 const current=benefitAssessment();current.settings.source_product='imported';
 current.licensing.baseline={kind:'legacy_renewal',requested_product:'imported',effective_products:['vvf','vcf'],note:'Legacy perpetual inventory uses current VVF/VCF renewal comparisons.'};
 current.licensing.source_inventory_bom={...importedAssessment().licensing.benefit.scenarios[0].source_bom,purpose:'source_evidence',included_in_future_costs:false};
 current.licensing.benefit.scenarios=current.licensing.benefit.scenarios.map(row=>({...row,basis:'forward_renewal',label:row.product.toUpperCase()+' renewal comparison'}));
 return current;
}
test('legacy perpetual inventory uses forward renewal scenarios and remains visible only as source evidence',()=>{
 const current=legacyRenewalAssessment(),html=render({assessment:current});
 assert.match(html,/Forward renewal comparison/);assert.match(html,/Source renewal \/ year/);assert.match(html,/VVF renewal comparison/);assert.match(html,/<option value="vvf" selected="">VVF renewal/);assert.match(html,/<option value="vcf">VCF renewal/);
 assert.match(html,/Imported legacy licences/);assert.match(html,/Source evidence/);assert.match(html,/VMware vSphere Enterprise Plus/);assert.match(html,/VMware vCenter Server Standard/);assert.match(html,/cpuPackage/);assert.match(html,/historical support and purchase values are excluded/);
 assert.match(html,/\$71,240/);assert.match(html,/\$98,521/);assert.doesNotMatch(html,/\$12,000|\$50,000|Annual support|Historical purchase value/);
 assert.match(html,/Retained source licensed cores/);assert.match(html,/Override annual rate \/ physical core/);assert.doesNotMatch(html,/vCenter is separately maintained/);
});
test('resolved legacy renewal input validation checks the visible rates and retained cores',()=>{
 const current=legacyRenewalAssessment();
 assert.match(migrationInputError({...current.settings,source_rates:{vvf:{rate:'100',currency:'USD',evidence:'',version:'1'}}},current.licensing.baseline),/price date .* and evidence/);
 assert.match(migrationInputError({...current.settings,retained_licensed_cores:0},current.licensing.baseline),/supporting contract/);
 assert.equal(migrationInputError({...current.settings,retained_licensed_cores:0,retention_evidence:'Retire all source hosts at renewal'},current.licensing.baseline),null);
 const imported=importedAssessment();imported.licensing.baseline={kind:'imported_inventory',requested_product:'imported',effective_products:['imported'],note:'Imported current subscriptions'};
 const html=render({assessment:imported});assert.match(html,/Source licence BoM/);assert.doesNotMatch(html,/Forward renewal comparison|Imported legacy licences/);
});
test('saved all-or-none retirement stays visible in legacy renewal and cannot silently override an editable core count',()=>{
 const current=legacyRenewalAssessment();current.settings.retained_licensed_cores=32;
 for(const choice of ['all','none']){
  current.settings.source_retention=choice;current.settings.retention_evidence='Saved obligation';
  const html=render({assessment:current});assert.match(html,new RegExp('<option value="'+choice+'" selected="">'));assert.match(html,/Clear saved core count/);assert.match(html,/Saved obligation/);assert.doesNotMatch(html,/<label>Retained source licensed cores/);
  assert.match(migrationInputError({...current.settings,retention_evidence:''},current.licensing.baseline),/selected source licence retirement option/);
 }
 current.settings.source_retention=undefined;
 const byCore=render({assessment:current});assert.match(byCore,/<option value="" selected="">Use scope or core count/);assert.match(byCore,/<label>Retained source licensed cores/);assert.match(byCore,/value="32"/);assert.doesNotMatch(byCore,/Clear saved core count/);
 assert.equal(migrationInputError(current.settings,current.licensing.baseline),null);
});
test('retirement edits clear the competing input and retained renewal counts respect the minimum',()=>{
 const saved={...defaultMigrationSettings(),source_retention:'all',retained_licensed_cores:32,retention_evidence:'Confirmed retirement plan'};
 const all={...saved,...migrationRetirementPatch('all')};assert.equal(all.source_retention,'all');assert.equal(all.retained_licensed_cores,undefined);assert.equal(all.retention_evidence,saved.retention_evidence);
 const none={...saved,...migrationRetirementPatch('none')};assert.equal(none.source_retention,'none');assert.equal(none.retained_licensed_cores,undefined);assert.doesNotMatch(JSON.stringify(none),/retained_licensed_cores/);
 const byCore={...saved,...migrationRetainedCorePatch('16')};assert.equal(byCore.source_retention,undefined);assert.equal(byCore.retained_licensed_cores,16);assert.equal(byCore.retention_evidence,saved.retention_evidence);
 const baseline=legacyRenewalAssessment().licensing.baseline;
 for(const value of [1,8,15])assert.match(migrationInputError({...byCore,retained_licensed_cores:value},baseline),/zero retained cores or at least 16/);
 for(const value of [0,16,32])assert.equal(migrationInputError({...byCore,retained_licensed_cores:value},baseline),null);
});

test('licence cost drivers expose source cores and target management and automation quantities',()=>{
 const current=benefitAssessment({negative:true});
 current.source.core_count={value:128};
 current.target.node_counts={primary:{worker:3,management_host:3},dr:{worker:0,management_host:0}};
 current.licensing.benefit.target_components=[{product:'ove',quantity:6,rate:'2500',native_currency:'USD',annual:'15000',currency:'USD'},{product:'aap',quantity:60,rate:'200',native_currency:'USD',annual:'12000',currency:'USD'}];
 const html=render({assessment:current});
 assert.match(html,/Why the target costs more/);assert.match(html,/128 physical cores/);assert.match(html,/3 worker hosts \+ 3 management hosts · 60 automated guest VMs/);assert.match(html,/\$15,000/);
 assert.doesNotMatch(html,/-\$[\d,]+ \/ year savings/);
});
