// Processi gestiti da pm2: `pm2 start ecosystem.config.cjs`
//
// - api:      FastAPI (uvicorn) su 127.0.0.1:8000
// - worker:   indicizzazione dei documenti (processo separato, FR-API-007)
// - frontend: interfaccia React (Vite) su 127.0.0.1:5173, se `frontend/` esiste
//
// Modalità: per default sviluppo (frontend con `vite` e ricaricamento a caldo).
// Con `NODE_ENV=production pm2 start ecosystem.config.cjs` il frontend serve la build
// (`npm run build` prima) tramite `vite preview`. La configurazione applicativa resta nel `.env`.
const fs = require("node:fs");
const path = require("node:path");

const root = __dirname;
const production = process.env.NODE_ENV === "production";
const logs = path.join(root, "logs");

const common = {
  cwd: root,
  interpreter: "none", // eseguibili nativi (uv, npm), non script Node
  autorestart: true,
  max_restarts: 10,
  min_uptime: "10s", // un crash entro 10 s conta come avvio fallito
  restart_delay: 3000,
  exp_backoff_restart_delay: 1000,
  merge_logs: true,
  time: true,
  env: { PYTHONUNBUFFERED: "1" },
};

const apps = [
  {
    ...common,
    name: "api",
    script: "uv",
    args: "run --no-sync fastapi run --host 127.0.0.1 --port 8000",
    kill_timeout: 10000, // chiusura delle richieste in corso
    out_file: path.join(logs, "api.out.log"),
    error_file: path.join(logs, "api.err.log"),
  },
  {
    ...common,
    name: "worker",
    script: "uv",
    args: "run --no-sync python -m chatbot_aziendale.worker",
    kill_timeout: 30000, // il worker termina il documento in corso su SIGINT/SIGTERM
    out_file: path.join(logs, "worker.out.log"),
    error_file: path.join(logs, "worker.err.log"),
  },
];

const frontendDir = path.join(root, "frontend");
if (fs.existsSync(path.join(frontendDir, "package.json"))) {
  apps.push({
    ...common,
    name: "frontend",
    cwd: frontendDir,
    script: "npm",
    args: production ? "run preview" : "run dev",
    env: { NODE_ENV: production ? "production" : "development" },
    out_file: path.join(logs, "frontend.out.log"),
    error_file: path.join(logs, "frontend.err.log"),
  });
}

module.exports = { apps };
