import { NextResponse, type NextRequest } from 'next/server';

// The Oracle gateway owns sessions and all API authorization.
export default async function middleware(request: NextRequest) {
  const origin = process.env.NTT_API_ORIGIN?.replace(/\/$/, '');
  if (!origin) return new NextResponse('Service unavailable', { status: 503 });
  if (!/^https:\/\/[^/]+$/.test(origin)) return new NextResponse('Service unavailable', { status: 503 });
  const path = request.nextUrl.pathname;
  if (path === '/sign-up' || path === '/api/auth/register') return new NextResponse('Account provisioning is managed by your administrator.', { status: 403 });
  if (path.startsWith('/api/') || path === '/terms') return NextResponse.next();
  let session;
  try {
    const response = await fetch(`${origin}/api/auth/session`, {
      headers: { cookie: request.headers.get('cookie') || '' },
      cache: 'no-store', signal: AbortSignal.timeout(8000),
    });
    if (!response.ok) throw new Error('Session service unavailable');
    session = await response.json();
  } catch {
    return new NextResponse('Sign-in service is temporarily unavailable. Please refresh.', { status: 503, headers: { 'Retry-After': '5', 'Cache-Control': 'no-store' } });
  }
  const user = session?.user;
  if (!user?.id && path !== '/sign-in' && path !== '/change-password') {
    const destination = new URL('/sign-in', request.url);
    destination.searchParams.set('callbackUrl', path + request.nextUrl.search);
    return NextResponse.redirect(destination);
  }
  if (user?.id) {
    if (user.mustChangePassword && path !== '/change-password') {
      const destination = new URL('/change-password', request.url);
      destination.searchParams.set('callbackUrl', path + request.nextUrl.search);
      return NextResponse.redirect(destination);
    }
    if ((!user.orgId || user.orgName?.toLowerCase() === 'default organization') && path !== '/setup-org' && path !== '/change-password') return NextResponse.redirect(new URL('/setup-org', request.url));
    if (path === '/sign-in') return NextResponse.redirect(new URL('/ntt', request.url));
  }
  const response = NextResponse.next();
  response.headers.set('Cache-Control', 'private, no-store');
  response.headers.set('X-Content-Type-Options', 'nosniff');
  response.headers.set('Referrer-Policy', 'strict-origin-when-cross-origin');
  response.headers.set('Content-Security-Policy', "default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob: https:; font-src 'self' data:; connect-src 'self'; worker-src 'self' blob:; frame-ancestors 'none'; base-uri 'self'; object-src 'none'; form-action 'self'");
  return response;
}
export const config = { matcher: ['/((?!.+\\.[\\w]+$|_next).*)', '/', '/(api|trpc)(.*)'] };
