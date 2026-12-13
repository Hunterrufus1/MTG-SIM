import type { NextConfig } from "next";

// The production build is plain static files (`out/`) that the app's own server (`mtgsim app`) serves next to
// the API at /api. In development, `next dev` proxies /api/* to the API instead.
const api = process.env.MTGSIM_API_URL ?? "http://127.0.0.1:8765/api";
const dev = process.env.NODE_ENV !== "production";

const nextConfig: NextConfig = dev
  ? {
      async rewrites() {
        return [{ source: "/api/:path*", destination: `${api}/:path*` }];
      },
    }
  : {
      output: "export",
      trailingSlash: true,
      images: { unoptimized: true },
    };

export default nextConfig;
