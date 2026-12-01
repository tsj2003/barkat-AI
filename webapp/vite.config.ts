import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import path from "node:path";

export default defineConfig({
  plugins: [react()],
  resolve: {
    alias: { "@": path.resolve(__dirname, "src") },
  },
  server: {
    port: 5173,
    proxy: {
      "/api": {
        target: "http://127.0.0.1:5180",
        changeOrigin: true,
        timeout: 120_000,
        proxyTimeout: 120_000,
        xfwd: true,
      },
      "/invoices": "http://127.0.0.1:5180",
      "/health": "http://127.0.0.1:5180",
      "/login-bg.png": "http://127.0.0.1:5180",
      "/login-bg.jpg": "http://127.0.0.1:5180",
    },
  },
  build: {
    outDir: "dist",
    emptyOutDir: true,
  },
});
