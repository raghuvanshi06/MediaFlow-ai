import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  reactStrictMode: true,
  // Private local tool: no image CDN, no telemetry-driven optimisations needed.
  poweredByHeader: false,
};

export default nextConfig;
