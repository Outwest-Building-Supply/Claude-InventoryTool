import type { NextConfig } from 'next';

// The dashboard is read-only and server-rendered per request (it needs the
// signed-in user), so nothing is prerendered with Outwest data at build time.
const nextConfig: NextConfig = {
  poweredByHeader: false,
  reactStrictMode: true,
  // PR #36: the Rules tab reads rules/rule_inventory.csv (read-only process
  // rules) at run time, so bundle it with the /api/rules function.
  outputFileTracingIncludes: {
    '/api/rules': ['./rules/rule_inventory.csv'],
  },
  async headers() {
    return [
      {
        source: '/:path*',
        headers: [
          { key: 'X-Frame-Options', value: 'DENY' },
          { key: 'X-Content-Type-Options', value: 'nosniff' },
          { key: 'Referrer-Policy', value: 'same-origin' },
        ],
      },
    ];
  },
};

export default nextConfig;
