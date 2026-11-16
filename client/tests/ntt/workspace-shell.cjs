const {test}=require('node:test'),assert=require('node:assert/strict'),fs=require('fs'),path=require('path'),Module=require('module'),ts=require('typescript');
const React=require('react'),{renderToStaticMarkup}=require('react-dom/server');
function render(pathname){
 const file=path.resolve(__dirname,'../../src/app/components/ConditionalShell.tsx');
 const output=ts.transpileModule(fs.readFileSync(file,'utf8'),{compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2022,jsx:ts.JsxEmit.ReactJSX,esModuleInterop:true}}).outputText;
 const stats={session:0,sharedShell:0,gate:0};const nativeRequire=Module.createRequire(file);
 const mod=new Module(file);mod.require=name=>{
  if(name==='@/components/application-access')return {ApplicationAccessProvider:({children})=>children,ApplicationGate:({children})=>{stats.gate++;return children}};
  if(name==='next/navigation')return {usePathname:()=>pathname};
  if(name==='next/dynamic')return ()=>({children})=>{stats.sharedShell++;return children};
  if(name==='next-auth/react')return {SessionProvider:({children})=>{stats.session++;return children}};
  if(name==='next-themes')return {ThemeProvider:({children})=>children};
  return nativeRequire(name);
 };mod._compile(output,file);
 const html=renderToStaticMarkup(React.createElement(mod.exports.default,null,React.createElement('main',null,'Workspace')));
 return {...stats,html};
}

test('all four solution applications share authentication and gating but preserve their own shells',()=>{
 for(const pathname of ['/ntt','/ntt/opportunity','/itops','/itops/incidents','/noc','/noc/topology','/secops','/secops/cases']){
  const result=render(pathname);assert.equal(result.session,1);assert.equal(result.gate,1);assert.equal(result.sharedShell,0);assert.match(result.html,/Workspace/);
 }
});

test('AgentFabric routes retain their session provider and shared shell',()=>{
 for(const pathname of ['/platform','/ntt-other']){
  const result=render(pathname);assert.equal(result.session,1);assert.equal(result.sharedShell,1);assert.match(result.html,/Workspace/);
 }
});

test('other standalone and authentication routes retain their session provider',()=>{
 for(const pathname of ['/sign-in','/setup-org','/secops']){
  const result=render(pathname);assert.equal(result.session,1);assert.equal(result.sharedShell,0);
 }
});
