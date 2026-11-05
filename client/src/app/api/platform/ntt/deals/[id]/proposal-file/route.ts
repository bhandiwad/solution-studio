import {NextRequest, NextResponse} from 'next/server';
import {forwardRequest} from '@/lib/backend-proxy';

const formats = {pdf:'application/pdf',docx:'application/vnd.openxmlformats-officedocument.wordprocessingml.document'};

export async function GET(request: NextRequest, context: {params:Promise<{id:string}>}) {
  const format=request.nextUrl.searchParams.get('format');
  if (format!=='pdf'&&format!=='docx') return NextResponse.json({error:'Choose PDF or Word.'},{status:400});
  const {id}=await context.params;
  const response=await forwardRequest(request,'GET',`/api/platform/ntt/deals/${encodeURIComponent(id)}/proposal`,'proposal',{timeoutMs:90000});
  if (!response.ok) return response;
  const artifact=await response.json();
  if (artifact.mime_type!==formats[format]||typeof artifact.content_base64!=='string'||artifact.content_base64.length>28000000) {
    return NextResponse.json({error:'The proposal export was incomplete.'},{status:502});
  }
  const filename=String(artifact.filename||'proposal').replace(/[^a-zA-Z0-9._-]/g,'_');
  return new NextResponse(Buffer.from(artifact.content_base64,'base64'),{headers:{
    'Content-Type':formats[format],
    'Content-Disposition':`attachment; filename="${filename}"`,
    'Cache-Control':'private, no-store',
    'X-Content-Type-Options':'nosniff',
  }});
}
