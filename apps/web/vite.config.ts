/// <reference types="vitest/config" />
import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";

// Backend URL untuk proxy dev server. Bukan rahasia; JANGAN taruh API key di VITE_*.
const backendUrl = process.env.AICOS_BACKEND_URL ?? "http://127.0.0.1:8000";
// Alamat dashboard dev. Bawaan hanya komputer ini; WEB_HOST=0.0.0.0 di .env membuka akses dari jaringan lokal (LAN).
const webHost = process.env.AICOS_WEB_HOST || "127.0.0.1";

export default defineConfig({
  plugins: [react(), tailwindcss()],
  clearScreen: false,
  server: {
    host: webHost,
    port: 5173,
    strictPort: true,
    proxy: { "/api": { target: backendUrl, changeOrigin: true, ws: true } },
  },
  preview: {
    host: webHost,
    port: 4173,
    proxy: { "/api": { target: backendUrl, changeOrigin: true, ws: true } },
  },
  test: {
    environment: "jsdom",
    globals: true,
    setupFiles: ["./src/test/setup.ts"],
    include: ["src/**/*.test.{ts,tsx}"],
  },
});
