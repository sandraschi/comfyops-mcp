import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import path from "path";

// COMFYOPS_BACKEND_URL points the dev proxy at another backend.
const backend = process.env.COMFYOPS_BACKEND_URL ?? "http://localhost:11087";

export default defineConfig({
  plugins: [react()],
  resolve: {
    alias: {
      "@": path.resolve(__dirname, "./src"),
    },
  },
  build: {
    // The desktop app's WebView needs a code-split bundle (fleet Tauri pitfall 14).
    rollupOptions: {
      output: {
        manualChunks: {
          react: ["react", "react-dom"],
          icons: ["lucide-react"],
        },
      },
    },
  },
  server: {
    port: 11088,
    host: "0.0.0.0",
    proxy: {
      "/api": {
        target: backend,
        changeOrigin: true,
      },
      "/health": {
        target: backend,
        changeOrigin: true,
      },
    },
  },
});
