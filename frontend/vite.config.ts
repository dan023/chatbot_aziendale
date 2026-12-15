/// <reference types="vitest/config" />
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// In sviluppo e in `vite preview` le chiamate /api vanno al backend FastAPI:
// stessa origine per il browser, niente CORS e streaming SSE invariato.
const apiTarget = process.env.API_URL ?? "http://127.0.0.1:8000";
// `xfwd`: il backend riceve l'IP reale del browser in X-Forwarded-For (uvicorn se ne fida
// solo se arriva da 127.0.0.1): serve al rate limiting per indirizzo (NFR-SEC-006).
const proxy = { "/api": { target: apiTarget, changeOrigin: false, xfwd: true } };

export default defineConfig({
  plugins: [react()],
  server: { host: "127.0.0.1", port: 5173, strictPort: true, proxy },
  preview: { host: "127.0.0.1", port: 5173, strictPort: true, proxy },
  // React + nucleo di PrimeReact (~150 kB gzip); le pagine sono caricate a parte
  build: { chunkSizeWarningLimit: 600 },
  test: {
    environment: "jsdom",
    setupFiles: ["./src/test/setup.ts"],
    css: false,
    restoreMocks: true,
  },
});
