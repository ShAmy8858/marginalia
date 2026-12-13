import type { NextConfig } from "next";

/** Headers that are the same on every response. The CSP is per request (src/middleware.ts). */
const SECURITY_HEADERS = [
  { key: "X-Content-Type-Options", value: "nosniff" },
  { key: "X-Frame-Options", value: "DENY" },
  { key: "Referrer-Policy", value: "strict-origin-when-cross-origin" },
  { key: "Permissions-Policy", value: "camera=(), microphone=(), geolocation=(), payment=(), usb=()" },
  { key: "Cross-Origin-Opener-Policy", value: "same-origin" },
  { key: "Strict-Transport-Security", value: "max-age=63072000; includeSubDomains" },
];

const nextConfig: NextConfig = {
  // The end-to-end run builds into its own folder so it never overwrites a dev build.
  distDir: process.env.NEXT_DIST_DIR ?? ".next",
  poweredByHeader: false,
  reactStrictMode: true,
  // Pages are dynamic (the CSP nonce), and Next.js 15 would then stream metadata into the body
  // for ordinary browsers. The metadata is static, so put it in <head> for every client.
  htmlLimitedBots: /.*/,
  async headers() {
    return [
      { source: "/:path*", headers: SECURITY_HEADERS },
      { source: "/desk/:path*", headers: [{ key: "Cache-Control", value: "no-store" }] },
      { source: "/desk", headers: [{ key: "Cache-Control", value: "no-store" }] },
    ];
  },
};

export default nextConfig;
