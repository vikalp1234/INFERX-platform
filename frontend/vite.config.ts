import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { configDefaults } from "vitest/config";
import { defineConfig } from "vite";

// The backend has no CORS configuration: the browser talks to the same origin and Vite
// forwards the API paths (dev and preview). Production hosting needs a same-origin proxy.
const backend = { target: "http://127.0.0.1:8000", changeOrigin: false };
const proxy = { "/v1": backend, "/health": backend };

export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: { proxy },
  preview: { proxy },
  test: {
    environment: "jsdom",
    setupFiles: ["./src/test/setup.ts"],
    css: false,
    exclude: [...configDefaults.exclude, "e2e/**"],
  },
});
