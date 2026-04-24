/** @type {import('next').NextConfig} */
const nextConfig = {
  // Optimize imports from common libraries to reduce bundle size
  experimental: {
    optimizePackageImports: [
      "lucide-react",
      "recharts",
      "@radix-ui/react-tooltip",
      "@radix-ui/react-dialog",
      "@radix-ui/react-dropdown-menu",
      "@radix-ui/react-select",
      "@radix-ui/react-tabs",
    ],
  },

  webpack: (config, { dev, isServer }) => {
    if (dev && !isServer) {
      // Increase chunk load timeout in dev mode (default is too low for 1000+ module bundles)
      config.output.chunkLoadTimeout = 60000; // 60 seconds

      // Prevent full-page reloads on HMR failures
      config.watchOptions = {
        ...config.watchOptions,
        aggregateTimeout: 300,
        poll: false,
      };
    }
    return config;
  },
};

module.exports = nextConfig;
