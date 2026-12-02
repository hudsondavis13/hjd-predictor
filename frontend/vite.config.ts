import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

// In dev, /api/* is forwarded to the FastAPI server so the browser never
// needs CORS. For a deployed build, set VITE_API_URL to the API's origin.
export default defineConfig({
  plugins: [react()],
  server: {
    proxy: {
      "/api": {
        target: "http://127.0.0.1:8000",
        changeOrigin: true,
        rewrite: (path) => path.replace(/^\/api/, ""),
      },
    },
  },
  test: {
    environment: "node",
    include: ["src/**/*.test.ts"],
  },
});
