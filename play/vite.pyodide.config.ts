import fs from "node:fs";
import path from "node:path";
import { defineConfig, type Plugin } from "vite";

/**
 * AI 계산 측정 화면(pyodide-lab.html) 전용 개발 서버. 기존 vite.config.ts·Django 빌드와 관계없다.
 *
 *   .venv/Scripts/python.exe scripts/export_client_ai_jobs.py     측정할 판단과 브라우저용 파일을 .temp/client-ai/에 만든다
 *   node play/node_modules/vite/bin/vite.js --config play/vite.pyodide.config.ts
 *   → http://127.0.0.1:5176/pyodide-lab.html?auto
 */
const folder = path.resolve(__dirname, "../.temp/client-ai");

function samples(): Plugin {
  return {
    name: "lumen-client-ai",
    apply: "serve",
    configureServer(server) {
      server.middlewares.use("/__client-ai/", (req, res) => {
        const file = path.join(folder, path.basename((req.url || "/").split("?")[0]));
        if (!fs.existsSync(file) || !fs.statSync(file).isFile()) {
          res.statusCode = 404;
          res.end("scripts/export_client_ai_jobs.py를 먼저 실행하세요.");
          return;
        }
        res.setHeader("Content-Type", file.endsWith(".json") ? "application/json; charset=utf-8" : "application/octet-stream");
        res.setHeader("Cache-Control", "no-store");
        fs.createReadStream(file).pipe(res);
      });
    },
  };
}

export default defineConfig({
  root: __dirname,
  plugins: [samples()],
  server: { port: 5176, strictPort: true, host: "127.0.0.1" },
  worker: { format: "es" },
});
