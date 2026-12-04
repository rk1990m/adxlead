/** Static export: the built app in out/ is served by the Flask backend (same origin as /api). */
const nextConfig = {
  output: "export",
  images: { unoptimized: true },
  reactStrictMode: true,
  poweredByHeader: false,
};
export default nextConfig;
