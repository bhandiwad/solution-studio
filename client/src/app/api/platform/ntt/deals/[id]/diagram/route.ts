import { NextRequest, NextResponse } from 'next/server';
import { forwardRequest } from '@/lib/backend-proxy';

export async function GET(request: NextRequest, context: {params: Promise<{id: string}>}) {
  const format = request.nextUrl.searchParams.get('format');
  if (format && !['svg', 'd2'].includes(format)) {
    return NextResponse.json({error: 'Choose SVG or D2.'}, {status: 400});
  }
  const {id} = await context.params;
  const response = await forwardRequest(request, 'GET', `/api/platform/ntt/deals/${encodeURIComponent(id)}/diagram`, 'architecture', {timeoutMs: 30000});
  if (!format || !response.ok) return response;
  const artifact = await response.json();
  if (typeof artifact[format] !== 'string') {
    return NextResponse.json({error: 'The architecture export was incomplete.'}, {status: 502});
  }
  return new NextResponse(artifact[format], {headers: {
    'Content-Type': format === 'svg' ? 'image/svg+xml; charset=utf-8' : 'text/plain; charset=utf-8',
    'Content-Disposition': `attachment; filename="solution-architecture.${format}"`,
    'Cache-Control': 'private, no-store',
    'X-Content-Type-Options': 'nosniff',
  }});
}
