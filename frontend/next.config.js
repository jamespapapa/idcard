const backendOrigin = process.env.BACKEND_INTERNAL_ORIGIN || "http://localhost:8000";
const allowedDevOrigins = (
  process.env.NEXT_ALLOWED_DEV_ORIGINS || "ryann-oceanlike-toxophily.ngrok-free.dev"
)
  .split(",")
  .map((item) => item.trim())
  .filter(Boolean);

/** @type {import('next').NextConfig} */
const nextConfig = {
  reactStrictMode: true,
  allowedDevOrigins,
  async rewrites() {
    return [
      {
        source: '/api/backend/:path*',
        destination: `${backendOrigin}/:path*`,
      },
    ];
  },
};

module.exports = nextConfig;
