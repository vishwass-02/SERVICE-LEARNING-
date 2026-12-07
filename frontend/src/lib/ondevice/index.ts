/**
 * On-device disease check (Phase 9, FR-15). Runs the server's own .tflite file with LiteRT.js so scans taken
 * without internet get an answer straight away. The scan is still uploaded later and the server's answer
 * replaces this one (it also adds severity, which stays server-side).
 *
 * Same rules as backend routes/scans.py: only the selected crop's classes, softmax with the calibrated
 * temperature, and "Not sure" below the model's confidence threshold. Preprocessing: ./preprocess.ts.
 */
import type { CropId } from "@/lib/kb";
import { preprocess, rgbaToRgb } from "./preprocess";
import { isNative } from "@/lib/native";

export interface OnDeviceManifest {
  name: string;
  bytes: number;
  sha256: string | null;
  model_path: string;
  metadata: {
    name: string; classes: string[]; output: string; temperature: number; confidence_threshold: number;
    restrict_to_selected_crop: boolean; is_demo: boolean; class_map_hash: string;
    input: { height: number; width: number; stored_short_side?: number };
  };
}
export interface DeviceResult {
  status: "completed" | "uncertain";
  top_disease_id: string | null;
  top_confidence: number;
  predictions: { disease_id: string; p: number }[];
  model: string;
  ms: number;
}

const CACHE = "ph-ondevice-v1";
const RUNTIME_CACHE = "litert-runtime";          // same cache the service worker serves /litert/ from
const KEY = "ph.ondevice";
const WASM_DIR = "/litert/";
// smallest module that uses a SIMD instruction (as in wasm-feature-detect)
const SIMD_PROBE = new Uint8Array([0, 97, 115, 109, 1, 0, 0, 0, 1, 5, 1, 96, 0, 1, 123, 3, 2, 1, 0, 10, 10, 1, 8, 0, 65, 0, 253, 15, 253, 98, 11]);
/** Website: let LiteRT pick from all variants. App: only two are bundled, so choose explicitly. */
function wasmEntry(): string {
  if (!isNative()) return WASM_DIR;
  const simd = (() => { try { return WebAssembly.validate(SIMD_PROBE); } catch { return false; } })();
  return `${WASM_DIR}${simd ? "litert_wasm_internal.js" : "litert_wasm_compat_internal.js"}`;
}
const modelUrl = (name: string) => `/__ondevice__/${encodeURIComponent(name)}.tflite`;

export function installedManifest(): OnDeviceManifest | null {
  try { return JSON.parse(localStorage.getItem(KEY) ?? "null"); } catch { return null; }
}

export const supported = () => typeof WebAssembly === "object" && "caches" in window && typeof createImageBitmap === "function";

// ------------------------------------------------------------------ runtime
type LiteRt = typeof import("@litertjs/core");
let lib: Promise<LiteRt> | null = null;
async function runtime(): Promise<LiteRt> {
  lib ??= (async () => {
    const m = await import("@litertjs/core");          // ~20 kB gz, loaded only when needed
    await m.loadLiteRt(wasmEntry());
    return m;
  })().catch((e) => { lib = null; throw e; });
  return lib;
}

let compiled: { name: string; model: Awaited<ReturnType<LiteRt["loadAndCompile"]>> } | null = null;
async function model(man: OnDeviceManifest) {
  if (compiled?.name === man.name) return compiled.model;
  const m = await runtime();
  const res = await (await caches.open(CACHE)).match(modelUrl(man.name));
  if (!res) throw new Error("on-device model missing from storage");
  const bytes = new Uint8Array(await res.arrayBuffer());
  compiled = { name: man.name, model: await m.loadAndCompile(bytes, { accelerator: "wasm" }) };
  return compiled.model;
}

async function sha256(buf: ArrayBuffer) {
  const h = await crypto.subtle.digest("SHA-256", buf);
  return [...new Uint8Array(h)].map((b) => b.toString(16).padStart(2, "0")).join("");
}

/** Download, verify and store the model; warm up the runtime so its files are cached for offline use. */
export async function install(man: OnDeviceManifest, bytes: ArrayBuffer): Promise<void> {
  if (man.sha256 && (await sha256(bytes)) !== man.sha256) throw new Error("checksum_mismatch");
  const cache = await caches.open(CACHE);
  for (const k of await cache.keys()) await cache.delete(k);           // one model at a time
  await cache.put(modelUrl(man.name), new Response(bytes, { headers: { "Content-Type": "application/octet-stream" } }));
  compiled = null;
  await runtime();
  // keep the runtime files the browser actually loaded (the variant depends on the browser's features)
  const rc = await caches.open(RUNTIME_CACHE);
  const used = performance.getEntriesByType("resource").map((e) => e.name).filter((u) => new URL(u).pathname.startsWith(WASM_DIR));
  await Promise.all(used.map(async (u) => { if (!(await rc.match(u, { ignoreVary: true }))) await rc.add(u).catch(() => undefined); }));
  localStorage.setItem(KEY, JSON.stringify(man));
  // test-run once so a broken download is caught now, not in the field
  await classifyPixels(new Uint8ClampedArray(64 * 48 * 4).fill(128), 64, 48, man.metadata.classes.slice(0, 2), man);
}

export async function uninstall() {
  localStorage.removeItem(KEY);
  compiled = null;
  await caches.delete(CACHE);
}

// ------------------------------------------------------------------ inference
async function classifyPixels(rgba: Uint8ClampedArray, w: number, h: number, classIds: string[], man: OnDeviceManifest): Promise<DeviceResult> {
  const t0 = performance.now();
  const meta = man.metadata;
  const size = meta.input.height;
  const x = preprocess(rgbaToRgb(rgba, w, h), size, meta.input.stored_short_side ?? 256);
  const m = await runtime();
  const net = await model(man);
  const input = new m.Tensor(x, [1, size, size, 3]);
  const out = await net.run(input);
  const t = (Array.isArray(out) ? out[0] : Object.values(out)[0]) as InstanceType<LiteRt["Tensor"]>;
  const logits = Array.from(t.toTypedArray() as Float32Array);
  input.delete(); t.delete();

  const idx = classIds.map((c) => meta.classes.indexOf(c)).filter((i) => i >= 0);
  if (!idx.length) throw new Error("model has no classes for this crop");
  const z = idx.map((i) => logits[i] / meta.temperature);
  const mx = Math.max(...z);
  const e = z.map((v) => Math.exp(v - mx));
  const s = e.reduce((a, b) => a + b, 0);
  const preds = idx.map((i, k) => ({ disease_id: meta.classes[i], p: Math.round((e[k] / s) * 1e4) / 1e4 }))
    .sort((a, b) => b.p - a.p).slice(0, 3);
  const uncertain = preds[0].p < meta.confidence_threshold;
  return { status: uncertain ? "uncertain" : "completed", top_disease_id: uncertain ? null : preds[0].disease_id,
           top_confidence: preds[0].p, predictions: preds, model: man.name, ms: Math.round(performance.now() - t0) };
}

/** Decode the same JPEG the server would receive and classify it for the chosen crop. */
export async function classify(image: Blob, crop: CropId, cropClassIds: string[]): Promise<DeviceResult | null> {
  const man = installedManifest();
  if (!man || !supported()) return null;
  const bmp = await createImageBitmap(image, { colorSpaceConversion: "none", premultiplyAlpha: "none" });
  const c = document.createElement("canvas");
  c.width = bmp.width; c.height = bmp.height;
  const ctx = c.getContext("2d", { willReadFrequently: true })!;
  ctx.drawImage(bmp, 0, 0);
  const px = ctx.getImageData(0, 0, c.width, c.height).data;
  bmp.close();
  void crop;
  return classifyPixels(px, c.width, c.height, cropClassIds, man);
}

/** For the parity check page/test: logits-free probabilities for a given RGBA image. */
export const _classifyPixels = classifyPixels;
