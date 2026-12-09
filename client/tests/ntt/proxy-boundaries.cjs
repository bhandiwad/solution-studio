const {test}=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path'),Module=require('node:module'),ts=require('typescript');
const {NextRequest,NextResponse}=require('next/server');
function load(forwardRequest){
 const file=path.resolve(__dirname,'../../src/app/api/platform/ntt/[[...path]]/route.ts');
 const code=ts.transpileModule(fs.readFileSync(file,'utf8'),{compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2022}}).outputText;
 const mod=new Module(file);mod.paths=Module._nodeModulePaths(path.dirname(file));const native=mod.require.bind(mod);
 mod.require=name=>name==='@/lib/backend-proxy'?{forwardRequest}:native(name);mod._compile(code,file);return mod.exports;
}
const context=path=>({params:Promise.resolve({path})});

test('architecture review gets enough gateway time for the bounded model call',async()=>{
 let timeout;
 const proxy=load(async(_request,_method,_url,_resource,options)=>{timeout=options.timeoutMs;return NextResponse.json({ok:true})});
 await proxy.POST(new NextRequest('http://localhost/api/platform/ntt/deals/fixture/architecture-review',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({revision:1,role:'architect'})}),context(['deals','fixture','architecture-review']));
 assert.equal(timeout,90000);
});

test('NTT proxy preserves authenticated request context and prevents caching',async()=>{
 let seen;
 const proxy=load(async(request,method,url,resource,options)=>{
  seen={method,url,options,cookie:request.cookies.get('session')?.value,body:await request.json()};
  return NextResponse.json({ok:true});
 });
 const request=new NextRequest('http://localhost/api/platform/ntt/deals/deal-1/research?role=sales',{method:'POST',headers:{'Content-Type':'application/json','Cookie':'session=fixture-session'},body:JSON.stringify({query:'Protect all workloads'})});
 const result=await proxy.POST(request,context(['deals','deal-1','research']));
 assert.equal(result.status,200);assert.equal(result.headers.get('Cache-Control'),'private, no-store');
 assert.equal(seen.cookie,'fixture-session');assert.equal(seen.options.timeoutMs,90000);
 assert.deepEqual(seen.body,{query:'Protect all workloads'});assert.equal(seen.url,'/api/platform/ntt/deals/deal-1/research');
});

test('NTT proxy rejects oversized declared and chunked JSON before forwarding',async()=>{
 const proxy=load(()=>{throw new Error('Oversized body must not reach the shared proxy')});
 const declared=new NextRequest('http://localhost/api/platform/ntt/deals',{method:'POST',headers:{'Content-Type':'application/json','Content-Length':String(5*1024*1024)},body:'{}'});
 assert.equal((await proxy.POST(declared,context(['deals']))).status,413);
 let cancelled=false,pulls=0;
 const stream=new ReadableStream({pull(controller){pulls++;controller.enqueue(new Uint8Array(64*1024))},cancel(){cancelled=true}});
 const chunked=new NextRequest('http://localhost/api/platform/ntt/deals',{method:'POST',headers:{'Content-Type':'application/json'},body:stream,duplex:'half'});
 assert.equal((await proxy.POST(chunked,context(['deals']))).status,413);
 assert.equal(cancelled,true);assert.ok(pulls<70);
});

test('NTT base route and multipart uploads retain server authorization and streaming',async()=>{
 let seen;
 const proxy=load(async(request,method,url)=>{seen={url,method,body:request.body};return NextResponse.json({ok:true})});
 await proxy.GET(new NextRequest('http://localhost/api/platform/ntt'),context(undefined));
 assert.equal(seen.url,'/api/platform/ntt');
 const request=new NextRequest('http://localhost/api/platform/ntt/context',{method:'POST',headers:{'Content-Type':'multipart/form-data; boundary=fixture'},body:'fixture'});
 const stream=request.body;
 await proxy.POST(request,context(['context']));assert.equal(seen.body,stream);
});
