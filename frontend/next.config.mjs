/** @type {import('next').NextConfig} */
const nextConfig = {
  images: { unoptimized: true },
  // Allows a temporary HTTPS tunnel to load Next development assets from a phone.
  allowedDevOrigins: ["*.trycloudflare.com"],
};
export default nextConfig;
