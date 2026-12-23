import { afterEach, describe, expect, test, vi } from 'vitest';


afterEach(() => {
  vi.unstubAllEnvs();
  vi.resetModules();
});


describe('browser API routing', () => {
  test('uses the frontend origin instead of exposing a backend host', async () => {
    vi.stubEnv('NEXT_PUBLIC_API_URL', 'http://backend:8000/api');

    const { API_BASE_URL, apiUrl } = await import('./api');

    expect(API_BASE_URL).toBe('/api');
    expect(apiUrl('/projects')).toBe('/api/projects');
  });

  test('proxies API requests to the configured internal backend', async () => {
    vi.stubEnv('BACKEND_INTERNAL_URL', 'http://internal-backend:9000/');

    const { default: nextConfig } = await import('../next.config');
    expect(nextConfig.rewrites).toBeTypeOf('function');

    const rewrites = await nextConfig.rewrites!();

    expect(rewrites).toContainEqual({
      source: '/api/:path*',
      destination: 'http://internal-backend:9000/api/:path*',
    });
  });

  test('sends the headers that do not depend on the page with every response', async () => {
    const { default: nextConfig } = await import('../next.config');

    const [everything] = await nextConfig.headers!();

    expect(everything.source).toBe('/:path*');
    expect(Object.fromEntries(everything.headers.map(({ key, value }) => [key, value]))).toEqual({
      'X-Content-Type-Options': 'nosniff',
      'X-Frame-Options': 'DENY',
      // YouTube refuses to play an embedded video without a referrer.
      'Referrer-Policy': 'strict-origin-when-cross-origin',
      'Permissions-Policy': 'camera=(), geolocation=(), microphone=()',
    });
    expect(nextConfig.poweredByHeader).toBe(false);
  });

  test('buffers uploads up to the backend limit plus multipart allowance', async () => {
    vi.stubEnv('MAX_FILE_SIZE_MB', '12');

    const { default: nextConfig } = await import('../next.config');

    expect(nextConfig.experimental?.proxyClientMaxBodySize).toBe('14mb');
  });
});
