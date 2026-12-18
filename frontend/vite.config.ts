/// <reference types="vitest/config" />
import react from "@vitejs/plugin-react";
import { defineConfig, type Plugin } from "vite";

// Il tema Lara di PrimeReact ha l'indaco scritto in ~300 regole. Invece di copiarne i 224 kB,
// si sostituiscono i suoi colori al momento dell'import: azioni e selezioni in inchiostro,
// grigi neutri al posto di quelli bluastri, anello di focus nella tinta dei dati.
const LEDGER_COLOURS: Record<string, string> = {
  "#6366f1": "#141414", // primario: pulsanti, selezioni, caselle
  "#4f46e5": "#2b2b2b", // primario al passaggio del mouse
  "#4338ca": "#0a0a0a", // testo evidenziato
  "#eef2ff": "#ededed", // sfondo evidenziato: la pillola grigia
  "#c7d2fe": "#9db4d9", // anello di focus
  "rgba(99, 102, 241,": "rgba(20, 20, 20,",
  "#4b5563": "#1f1f1f", // testo: inchiostro pieno, non grigio
  "#374151": "#1f1f1f",
  "#6b7280": "#6b6b6b",
  "#e5e7eb": "#e6e6e6",
  "#d1d5db": "#d4d4d4",
  "#f3f4f6": "#f0f0f0",
  "#f9fafb": "#f8f8f8",
};

function ledgerTheme(): Plugin {
  const pattern = new RegExp(
    Object.keys(LEDGER_COLOURS)
      .map((k) => k.replace(/[()]/g, "\\$&"))
      .join("|"),
    "gi",
  );
  return {
    name: "ledger-theme",
    enforce: "pre",
    transform(code, id) {
      if (!/lara-light-indigo[\\/]theme\.css/.test(id)) return null;
      return code.replace(pattern, (m) => LEDGER_COLOURS[m.toLowerCase()] ?? m);
    },
  };
}

// In sviluppo e in `vite preview` le chiamate /api vanno al backend FastAPI:
// stessa origine per il browser, niente CORS e streaming SSE invariato.
const apiTarget = process.env.API_URL ?? "http://127.0.0.1:8000";
// `xfwd`: il backend riceve l'IP reale del browser in X-Forwarded-For (uvicorn se ne fida
// solo se arriva da 127.0.0.1): serve al rate limiting per indirizzo (NFR-SEC-006).
const proxy = { "/api": { target: apiTarget, changeOrigin: false, xfwd: true } };

export default defineConfig({
  plugins: [ledgerTheme(), react()],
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
