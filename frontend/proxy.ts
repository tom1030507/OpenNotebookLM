import { NextResponse } from 'next/server';
import type { NextRequest } from 'next/server';

import { contentSecurityPolicy } from './lib/contentSecurityPolicy';
import { AUTH_TOKEN_COOKIE } from './lib/session';

// Public routes that don't require authentication
const publicRoutes = ['/login', '/register'];

const isPublicRoute = (pathname: string) => publicRoutes.some(
  (route) => pathname === route || pathname.startsWith(`${route}/`),
);

const isApiRoute = (pathname: string) => (
  pathname === '/api' || pathname.startsWith('/api/')
);

/**
 * Let the page render, with a policy that names the scripts of this response.
 *
 * The renderer gets the policy too, because Next.js reads the nonce for its own
 * scripts from it. The layout reads it from `x-nonce`.
 */
const renderPage = (request: NextRequest): NextResponse => {
  const nonce = btoa(crypto.randomUUID());
  const policy = contentSecurityPolicy(nonce, process.env.NODE_ENV === 'development');

  const headers = new Headers(request.headers);
  headers.set('x-nonce', nonce);
  headers.set('Content-Security-Policy', policy);

  const response = NextResponse.next({ request: { headers } });
  response.headers.set('Content-Security-Policy', policy);
  return response;
};

export function proxy(request: NextRequest) {
  const { pathname } = request.nextUrl;

  // API authentication belongs to FastAPI. Redirecting here turns backend
  // JSON errors (and signed-out login/register calls) into login-page HTML.
  if (isApiRoute(pathname)) {
    return NextResponse.next();
  }

  if (isPublicRoute(pathname)) {
    // A signed-in visitor shown the login form reads it as a lost session
    // (#236). A stale cookie costs one bounce: the workspace's first refused
    // request clears it and comes back here.
    if (request.cookies.get(AUTH_TOKEN_COOKIE)) {
      return NextResponse.redirect(new URL('/', request.url));
    }
    return renderPage(request);
  }

  // The workspace keeps its token in localStorage, which the server
  // cannot read, so sign-in mirrors it into this cookie and sign-out expires it
  // (see lib/session.ts).
  if (!request.cookies.get(AUTH_TOKEN_COOKIE)) {
    return NextResponse.redirect(new URL('/login', request.url));
  }

  return renderPage(request);
}

// Configure which routes the proxy runs on
export const config = {
  matcher: [
    /*
     * Match all request paths except for the ones starting with:
     * - _next/static (static files)
     * - _next/image (image optimization files)
     * - favicon.ico (favicon file)
     * - API routes (FastAPI owns their authentication)
     * - public files
     */
    '/((?!api(?:/|$)|_next/static|_next/image|favicon.ico|.*\\..*).*)',
  ],
};
