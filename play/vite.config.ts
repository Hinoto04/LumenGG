import fs from "node:fs";
import path from "node:path";
import { defineConfig, type Plugin } from "vite";
import react from "@vitejs/plugin-react";

const fixtureDir = path.resolve(__dirname, "fixtures");

/**
 * 개발 서버 전용: play/fixtures/*.json을 /__fixtures/ 아래로 제공한다.
 * 픽스처는 scripts/export-play-fixtures.ps1로 만든다.
 */
function fixtures(): Plugin {
  return {
    name: "lumen-play-fixtures",
    apply: "serve",
    configureServer(server) {
      server.watcher.add(fixtureDir);
      // 연출 편집기(?fixtures&studio): 쓸 수 있는 연출 그림 이름(public/effects/*.webp)
      server.middlewares.use("/__fx-assets/effects", (_req, res) => {
        const dir = path.resolve(__dirname, "public/effects");
        const names = fs.existsSync(dir)
          ? fs.readdirSync(dir).filter((file) => file.endsWith(".webp")).map((file) => file.slice(0, -5)).sort()
          : [];
        res.setHeader("Content-Type", "application/json; charset=utf-8");
        res.setHeader("Cache-Control", "no-store");
        res.end(JSON.stringify(names));
      });
      server.middlewares.use("/__fixtures/", (req, res) => {
        const name = decodeURIComponent((req.url || "/").slice(1).split("?")[0]);
        res.setHeader("Content-Type", "application/json; charset=utf-8");
        res.setHeader("Cache-Control", "no-store");
        if (!name || name === "index.json") {
          const files = fs.existsSync(fixtureDir)
            ? fs.readdirSync(fixtureDir).filter((file) => /^step-.*\.json$/.test(file)).sort()
            : [];
          res.end(JSON.stringify(files));
          return;
        }
        const file = path.join(fixtureDir, path.basename(name));
        if (!fs.existsSync(file)) {
          res.statusCode = 404;
          res.end("{}");
          return;
        }
        fs.createReadStream(file).pipe(res);
      });
    },
  };
}

/** 격리된 개발 게임 서버(scripts/serve-play-dev.ps1). 같은 출처로 프록시해 CORS·쿠키 문제를 피한다. */
const backend = process.env.LUMEN_PLAY_SERVER ?? "http://127.0.0.1:8874";

/**
 * vite build --mode django: Django가 /battlelog/play/에서 제공할 번들을 LumenGG/static/play/에 만든다.
 * 템플릿(templates/battlelog/play.html)이 이름으로 참조하므로 play.js·play.css에는 해시를 붙이지 않고,
 * 템플릿이 파일 수정 시각(?v=)으로 캐시를 무효화한다. 따로 받는 조각(chunks/: 로비, 대전 화면, 언어 사전 등)은
 * play.js가 상대 경로로 불러와 ?v=가 닿지 않으므로 이름에 내용 해시를 붙인다(lazyChunk.ts가 예전 조각을 못 찾으면 새로 고친다).
 */
const djangoBuild = {
  base: "/static/play/",
  // AI 계산 워커(src/ai/worker.ts)도 이름에 내용 해시를 붙인다.
  worker: { format: "es" as const, rollupOptions: { output: { entryFileNames: "chunks/[name]-[hash].js" } } },
  build: {
    outDir: path.resolve(__dirname, "../LumenGG/static/play"),
    emptyOutDir: true,
    cssCodeSplit: false,
    rollupOptions: {
      input: path.resolve(__dirname, "src/main.tsx"),
      output: {
        entryFileNames: "play.js",
        chunkFileNames: "chunks/[name]-[hash].js",
        // Vite가 동적 import마다 넣는 도우미는 시작 파일(play.js)이 아닌 조각에 둔다. 조각이 play.js에서
        // 가져오면 ?v= 없는 주소로 play.js가 한 번 더 실행된다(src/main.tsx).
        manualChunks: (id: string) => (id.includes("vite/preload-helper") ? "preload" : undefined),
        assetFileNames: (asset: { names?: string[] }) =>
          (asset.names ?? []).some((name) => name.endsWith(".css")) ? "play.css" : "assets/[name][extname]",
      },
    },
  },
};

export default defineConfig(({ mode }) => ({
  plugins: [react(), fixtures()],
  ...(mode === "django" ? djangoBuild : {}),
  server: {
    port: 5175,
    strictPort: true,
    // 그림 원본 폴더(git에 올리지 않는 큰 PNG)는 보지 않는다. 쓰는 중인 파일을 보려다 EBUSY로 서버가 꺼졌다.
    watch: { ignored: ["**/effects-src/**", "**/backdrops-src/**"] },
    proxy: {
      "/battlelog": backend,
      "/play-dev": backend,
      "/static": backend,
      "/ws": { target: backend, ws: true },
    },
  },
}));
