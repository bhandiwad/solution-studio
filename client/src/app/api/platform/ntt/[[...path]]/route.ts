import {NextRequest,NextResponse} from 'next/server';
import {forwardRequest} from '@/lib/backend-proxy';

// Canvas updates carry inventory evidence; the backend applies tighter endpoint limits.
const JSON_LIMIT=4*1024*1024;
const MULTIPART_LIMIT=20*1024*1024;
type Context={params:Promise<{path?:string[]}>};

async function forward(request:NextRequest,context:Context,method:string){
 const {path=[]}=await context.params;
 const multipart=request.headers.get('content-type')?.toLowerCase().startsWith('multipart/form-data');
 const limit=multipart?MULTIPART_LIMIT:JSON_LIMIT;
 const tooLarge=()=>NextResponse.json({error:'Upload exceeds the allowed request size.'},{status:413,headers:{'Cache-Control':'private, no-store'}});
 let input=request;
 if(method==='POST'){
  const declared=Number(request.headers.get('content-length'));
  if(Number.isFinite(declared)&&declared>limit){await request.body?.cancel();return tooLarge()}
  if(!multipart&&request.body){
   // The shared proxy buffers JSON as text. Bound its input before that allocation,
   // including chunked requests that have no trustworthy Content-Length.
   const reader=request.body.getReader();const chunks:Uint8Array[]=[];let size=0;
   try{
    while(true){const {done,value}=await reader.read();if(done)break;size+=value.byteLength;
     if(size>limit){await reader.cancel();return tooLarge()}chunks.push(value)}
   }finally{reader.releaseLock()}
   const bytes=new Uint8Array(size);let offset=0;
   for(const chunk of chunks){bytes.set(chunk,offset);offset+=chunk.byteLength}
   const headers=new Headers(request.headers);headers.delete('content-length');
   input=new NextRequest(request.url,{method,headers,body:bytes});
  }
 }
 const timeoutMs=path[0]==='rfps'?100000:path.includes('proposal')?90000:path[0]==='voice'?40000:
  path[0]==='deals'&&['research','architecture-review'].includes(path[2])?90000:30000;
 const response=await forwardRequest(input,method,`/api/platform/ntt${path.length?'/'+path.map(encodeURIComponent).join('/'):''}`,'platform',{timeoutMs});
 response.headers.set('Cache-Control','private, no-store');
 return response;
}

export async function GET(request:NextRequest,context:Context){return forward(request,context,'GET')}
export async function POST(request:NextRequest,context:Context){return forward(request,context,'POST')}
