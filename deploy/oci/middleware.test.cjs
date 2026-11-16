const test=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),Module=require('node:module'),ts=require('typescript');
const file=__dirname+'/middleware.ts';
const m=new Module(file,module);m.filename=file;m.paths=module.paths;
const NextResponse={next:()=>({kind:'next',headers:new Headers()}),redirect:url=>({kind:'redirect',url:String(url)})};
function Response(body,options){return {body,...options};}Object.assign(Response,NextResponse);
m.require=id=>id==='next/server'?{NextResponse:Response}:{default:()=>({kind:'host'})};
m._compile(ts.transpileModule(fs.readFileSync(file,'utf8'),{compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2020}}).outputText,file);
const request=(path,cookie='')=>({url:'https://studio.example'+path,nextUrl:new URL('https://studio.example'+path),headers:new Headers({cookie})});
test('Vercel requires a gateway; API authorization stays at the gateway',async()=>{
 delete process.env.NTT_API_ORIGIN;assert.equal((await m.exports.default(request('/ntt'))).status,503);
 process.env.NTT_API_ORIGIN='https://gateway.example';
 global.fetch=()=>{throw Error('API middleware should not fetch');};
 assert.equal((await m.exports.default(request('/api/platform/ntt'))).kind,'next');
 assert.equal((await m.exports.default(request('/api/auth/register'))).status,403);
});
test('protected pages require a verified gateway session; failure is not anonymous success',async()=>{
 process.env.NTT_API_ORIGIN='https://gateway.example';
 global.fetch=async(url,options)=>{assert.equal(url,'https://gateway.example/api/auth/session');assert.equal(options.headers.cookie,'session=fixture');return {ok:true,json:async()=>({})};};
 const denied=await m.exports.default(request('/ntt','session=fixture'));assert.match(denied.url,/sign-in\?callbackUrl=%2Fntt/);
 global.fetch=async()=>({ok:true,json:async()=>({user:{id:'u',orgId:'o'}})});
 assert.equal((await m.exports.default(request('/ntt'))).kind,'next');
 global.fetch=async()=>{throw Error('offline')};assert.equal((await m.exports.default(request('/ntt'))).status,503);
});
test('password reset requirement survives deployment boundary',async()=>{
 process.env.NTT_API_ORIGIN='https://gateway.example';global.fetch=async()=>({ok:true,json:async()=>({user:{id:'u',orgId:'o',mustChangePassword:true}})});
 assert.match((await m.exports.default(request('/ntt'))).url,/change-password/);
});
