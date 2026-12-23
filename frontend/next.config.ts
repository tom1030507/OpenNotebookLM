import type { NextConfig } from 'next';

const nextConfig: NextConfig = {
  output: 'standalone',
  experimental: {
    agentUpgrade: false,
    proxyClientMaxBodySize: `${Number(process.env.MAX_FILE_SIZE_MB || 50) + 2}mb`,
  },
  // The dev-only badge sits over the sidebar's bottom-left corner, on top of the
  // Conversations toggle and the last conversation row, and swallows clicks there.
  devIndicators: false,
  // `next dev` would otherwise write its own AGENTS.md into the checkout; this
  // repository keeps its instructions in the one at the root. The upgrade
  // reminders below write to the same file.
  agentRules: false,
  poweredByHeader: false,
  // The Content-Security-Policy names the scripts of one response, so proxy.ts
  // sends it. These are the same for everything, API responses included.
  async headers() {
    return [
      {
        source: '/:path*',
        headers: [
          { key: 'X-Content-Type-Options', value: 'nosniff' },
          { key: 'X-Frame-Options', value: 'DENY' },
          { key: 'Referrer-Policy', value: 'strict-origin-when-cross-origin' },
          { key: 'Permissions-Policy', value: 'camera=(), geolocation=(), microphone=()' },
        ],
      },
    ];
  },
  async rewrites() {
    const backendUrl = (
      process.env.BACKEND_INTERNAL_URL || 'http://localhost:8000'
    ).replace(/\/+$/, '');

    return [
      {
        source: '/api/:path*',
        destination: `${backendUrl}/api/:path*`,
      },
    ];
  },
};

export default nextConfig;
