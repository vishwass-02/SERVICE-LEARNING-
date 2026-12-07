import { defineConfig, type Plugin } from "vite";
import react from "@vitejs/plugin-react";
import { VitePWA } from "vite-plugin-pwa";
import fs from "node:fs";
import path from "node:path";

/** Serve LiteRT.js's WebAssembly runtime from our own origin at /litert/ (Phase 9 on-device detection), so it works
 *  offline and with no third-party CDN. Copied from node_modules at build time; not committed. Each variant is
 *  ~11 MB, but a phone only fetches the one its browser needs, and only when the farmer downloads the model. */
function litertWasm(only?: string[]): Plugin {
  const src = path.resolve(__dirname, "node_modules/@litertjs/core/wasm");
  return {
    name: "litert-wasm",
    configureServer(server) {
      server.middlewares.use("/litert", (req, res, next) => {
        const f = path.join(src, path.basename((req.url ?? "").split("?")[0]));
        if (!fs.existsSync(f)) return next();
        res.setHeader("Content-Type", f.endsWith(".wasm") ? "application/wasm" : "text/javascript");
        fs.createReadStream(f).pipe(res);
      });
    },
    writeBundle(opts) {
      const out = path.join(opts.dir ?? "dist", "litert");
      fs.mkdirSync(out, { recursive: true });
      for (const f of fs.readdirSync(src)) {
        if (only && !only.some((o) => f.startsWith(o))) continue;
        fs.copyFileSync(path.join(src, f), path.join(out, f));
      }
    },
  };
}

// VITE_ARTIFACT=1: self-contained demo for a claude.ai artifact — relative paths, no service worker, no LiteRT.
const artifact = !!process.env.VITE_ARTIFACT;
// VITE_NATIVE=1: the Android/iOS app (Capacitor). Files ship inside the app, so no service worker is needed; only the
// two LiteRT runtimes a phone WebView uses are bundled (SIMD build + compat fallback; no threads without COOP/COEP).
const native = !!process.env.VITE_NATIVE;

export default defineConfig({
  base: artifact ? "./" : "/",
  resolve: {
    alias: {
      "@": path.resolve(__dirname, "src"),
      // Single source of truth: the app reads the Phase 1 knowledge base directly.
      "@kb": path.resolve(__dirname, "../knowledge_base"),
    },
  },
  server: { fs: { allow: [".."] }, host: true },
  plugins: artifact ? [react()] : native ? [react(), litertWasm(["litert_wasm_internal.", "litert_wasm_compat_internal."])] : [
    react(),
    litertWasm(),
    VitePWA({
      registerType: "autoUpdate",
      includeAssets: ["icons/icon.svg"],
      manifest: false, // we ship public/manifest.json ourselves
      workbox: {
        globPatterns: ["**/*.{js,css,html,svg,png,woff2}"],
        globIgnores: ["litert/**"],                        // fetched on demand, see runtimeCaching
        navigateFallback: "/index.html",
        navigateFallbackDenylist: [/^\/litert\//, /^\/api\//],
        maximumFileSizeToCacheInBytes: 3 * 1024 * 1024,
        runtimeCaching: [
          {
            urlPattern: ({ url }) => url.pathname.startsWith("/litert/"),
            handler: "CacheFirst",
            // ignoreVary: the runtime .js is requested by a <script crossorigin> tag (sends Origin) but was cached
            // by a plain fetch, and the server answers with "Vary: Origin" — without this the offline lookup misses.
            options: { cacheName: "litert-runtime", expiration: { maxEntries: 8 }, matchOptions: { ignoreVary: true } },
          },
        ],
      },
    }),
  ],
  build: { target: "es2020", chunkSizeWarningLimit: 400 },
});
