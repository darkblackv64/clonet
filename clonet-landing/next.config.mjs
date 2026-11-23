/** @type {import('next').NextConfig} */
const nextConfig = {
  reactStrictMode: true,
  // Serve the image files exactly as exported, with no extra re-encoding at quality 75.
  images: { unoptimized: true },
};

export default nextConfig;
