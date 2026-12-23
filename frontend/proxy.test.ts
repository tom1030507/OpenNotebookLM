import { NextRequest } from 'next/server';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { proxy } from './proxy';
import { AUTH_TOKEN_COOKIE } from './lib/session';


const requestFor = (path: string, cookie?: string) => new NextRequest(
  new URL(path, 'http://localhost:3000'),
  cookie ? { headers: { cookie } } : undefined,
);


describe('route protection proxy', () => {
  it.each([
    '/api',
    '/api/auth/token',
    '/api/projects',
  ])('lets the backend own authentication for signed-out API route %s', (path) => {
    const response = proxy(requestFor(path));

    expect(response.status).toBe(200);
    expect(response.headers.get('location')).toBeNull();
  });

  it('sends a signed-out visitor from the workspace to the login page', () => {
    const response = proxy(requestFor('/'));

    expect(response.status).toBe(307);
    expect(response.headers.get('location')).toBe('http://localhost:3000/login');
  });

  it('lets a signed-in visitor reach the workspace', () => {
    const response = proxy(
      requestFor('/', `${AUTH_TOKEN_COOKIE}=a-signed-token`),
    );

    expect(response.headers.get('location')).toBeNull();
    expect(response.status).toBe(200);
  });

  it('leaves the login page reachable while signed out', () => {
    const response = proxy(requestFor('/login'));

    expect(response.headers.get('location')).toBeNull();
  });

  it('sends a signed-in visitor from the login page to the workspace (#236)', () => {
    const response = proxy(
      requestFor('/login', `${AUTH_TOKEN_COOKIE}=a-signed-token`),
    );

    expect(response.status).toBe(307);
    expect(response.headers.get('location')).toBe('http://localhost:3000/');
  });

  it('protects other workspace routes as well', () => {
    const response = proxy(requestFor('/projects/project-1'));

    expect(response.headers.get('location')).toBe('http://localhost:3000/login');
  });
});


/** Read one directive's sources from the policy a browser would enforce. */
const directive = (policy: string | null, name: string): string[] => (
  (policy ?? '').split(';')
    .map((entry) => entry.trim().split(/\s+/))
    .find(([directiveName]) => directiveName === name)
    ?.slice(1) ?? []
);

describe('content security policy', () => {
  const policyOf = (path: string, cookie?: string) => (
    proxy(requestFor(path, cookie)).headers.get('content-security-policy')
  );

  afterEach(() => vi.unstubAllEnvs());

  it('runs only the scripts this response was rendered with', () => {
    const scripts = directive(policyOf('/login'), 'script-src');

    expect(scripts.filter((source) => source.startsWith("'nonce-"))).toHaveLength(1);
    // Any of these would let an injected script run anyway.
    expect(scripts).not.toContain("'unsafe-inline'");
    expect(scripts).not.toContain("'strict-dynamic'");
    expect(scripts).not.toContain("'unsafe-eval'");
  });

  it('never repeats the nonce, which an attacker could otherwise reuse', () => {
    expect(directive(policyOf('/login'), 'script-src'))
      .not.toEqual(directive(policyOf('/login'), 'script-src'));
  });

  it('hands the same nonce to the page, over whatever the client sent', () => {
    const request = requestFor('/', `${AUTH_TOKEN_COOKIE}=a-signed-token`);
    request.headers.set('x-nonce', 'chosen-by-the-client');
    const response = proxy(request);

    // How NextResponse.next passes request headers on to the renderer.
    const nonce = response.headers.get('x-middleware-request-x-nonce');
    const policy = response.headers.get('content-security-policy');
    expect(directive(policy, 'script-src')).toContain(`'nonce-${nonce}'`);
    expect(response.headers.get('x-middleware-request-content-security-policy')).toBe(policy);
  });

  it('keeps the page from sending data to, or being framed by, other sites', () => {
    const policy = policyOf('/', `${AUTH_TOKEN_COOKIE}=a-signed-token`);

    expect(directive(policy, 'connect-src')).toEqual(["'self'"]);
    // An answer can hold a Markdown image, whose address can carry data away.
    expect(directive(policy, 'img-src')).toEqual(["'self'", 'blob:', 'data:']);
    expect(directive(policy, 'form-action')).toEqual(["'self'"]);
    expect(directive(policy, 'frame-ancestors')).toEqual(["'none'"]);
    expect(directive(policy, 'base-uri')).toEqual(["'none'"]);
  });

  it('still allows the previews of PDFs, recordings and YouTube videos', () => {
    const policy = policyOf('/', `${AUTH_TOKEN_COOKIE}=a-signed-token`);

    expect(directive(policy, 'frame-src')).toEqual(['blob:', 'https://www.youtube.com']);
    expect(directive(policy, 'media-src')).toEqual(["'self'", 'blob:']);
  });

  it('allows eval in development only, where React needs it for error stacks', () => {
    vi.stubEnv('NODE_ENV', 'development');

    expect(directive(policyOf('/login'), 'script-src')).toContain("'unsafe-eval'");
  });
});
