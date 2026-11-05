const {test}=require('node:test'),assert=require('node:assert/strict'),fs=require('fs'),path=require('path'),Module=require('module'),ts=require('typescript');
const {NextRequest,NextResponse}=require('next/server');
function load(forwardRequest){
 const file=path.resolve(__dirname,'../../src/app/api/platform/ntt/deals/[id]/proposal-file/route.ts');
 const code=ts.transpileModule(fs.readFileSync(file,'utf8'),{compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2022}}).outputText;
 const mod=new Module(file);mod.paths=Module._nodeModulePaths(path.dirname(file));const native=mod.require.bind(mod);mod.require=name=>name==='@/lib/backend-proxy'?{forwardRequest}:native(name);mod._compile(code,file);return mod.exports.GET;
}
const context={params:Promise.resolve({id:'deal-1'})};
test('Word export uses authenticated proxy and a normal binary attachment',async()=>{
 let call;const bytes=Buffer.from('PK fixture Word document');
 const get=load(async(...args)=>{call=args;return NextResponse.json({filename:'NTT-R1.docx',mime_type:'application/vnd.openxmlformats-officedocument.wordprocessingml.document',content_base64:bytes.toString('base64')});});
 const request=new NextRequest('http://localhost/api/platform/ntt/deals/deal-1/proposal-file?format=docx&role=product');
 const response=await get(request,context);
 assert.equal(call[0],request);assert.equal(call[1],'GET');assert.equal(call[2],'/api/platform/ntt/deals/deal-1/proposal');
 assert.equal(response.headers.get('content-disposition'),'attachment; filename="NTT-R1.docx"');assert.equal(response.headers.get('cache-control'),'private, no-store');
 assert.deepEqual(Buffer.from(await response.arrayBuffer()),bytes);
});
test('unapproved access preserves the backend rejection instead of returning a file',async()=>{
 const rejected=NextResponse.json({error:'Forbidden'},{status:403});
 assert.equal(await load(async()=>rejected)(new NextRequest('http://localhost/export?format=pdf'),context),rejected);
});
test('unsupported format never calls the backend',async()=>{
 const result=await load(async()=>{throw Error('Unexpected call');})(new NextRequest('http://localhost/export?format=exe'),context);
 assert.equal(result.status,400);
});
test('mismatched content type cannot be served as a proposal file',async()=>{
 const result=await load(async()=>NextResponse.json({mime_type:'text/html',content_base64:'SGk='}))(new NextRequest('http://localhost/export?format=pdf'),context);
 assert.equal(result.status,502);
});
