/** @type {import('next').NextConfig} */
const nextConfig = {
  reactStrictMode: true,
  // The BFF base URL the browser uses (task R14). Config-driven; the
  // default matches the BFF dev default (BFF_PORT=4000).
  env: {
    NEXT_PUBLIC_BFF_URL:
      process.env.NEXT_PUBLIC_BFF_URL ?? "http://localhost:4000",
  },
};

module.exports = nextConfig;
