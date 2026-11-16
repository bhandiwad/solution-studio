import type { NextConfig } from 'next';
import hostConfig from './agentfabric.next.config';

const origin = process.env.NTT_API_ORIGIN?.replace(/\/$/, '');
if (origin && !/^https:\/\/[^/]+$/.test(origin)) throw new Error('NTT_API_ORIGIN must be an HTTPS origin.');

const config: NextConfig = {
  ...hostConfig,
  output: 'standalone',
  async redirects() {
    return [{ source: '/', destination: '/ntt', permanent: false }, ...(await hostConfig.redirects?.() || [])];
  },
  async rewrites() {
    const existing = await hostConfig.rewrites?.() || [];
    if (!origin) return existing;
    const routes = Array.isArray(existing) ? { beforeFiles: [], afterFiles: existing, fallback: [] } : existing;
    return { ...routes, beforeFiles: [{ source: '/api/:path*', destination: `${origin}/api/:path*` }, ...(routes.beforeFiles || [])] };
  },
};
export default config;
