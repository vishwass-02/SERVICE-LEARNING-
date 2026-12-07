/**
 * Api implementation backed by the FastAPI server (Phase 3).
 * Offline behaviour (FR-14, NFR-7): scans taken without internet are queued in IndexedDB and uploaded
 * later with an idempotency key; the last fetched lists are cached so history opens offline.
 */
import { createStore, del, get, keys, set } from "idb-keyval";
import { diseases, type CropId } from "@/lib/kb";
import { classify as classifyOnDevice, type OnDeviceManifest } from "@/lib/ondevice";
import { ApiError, type Api, type HealthLog, type ModelInfo, type PlantSummary, type Reminder, type Plant, type PredictInput, type RiskReport, type Alert, type Scan, type SensorDevice, type WeatherSnapshot } from "./types";

const BASE = (import.meta.env.VITE_API_URL as string | undefined)?.replace(/\/$/, "") ?? "";
const pendingDb = createStore("ph-http-pending", "items");   // localId -> { scan, blob }
const mapDb = createStore("ph-http-map", "ids");             // localId -> serverId after sync
const cacheDb = createStore("ph-http-cache", "kv");          // last good responses
const outboxDb = createStore("ph-http-outbox", "ops");       // records written offline, replayed in order
const metaDb = createStore("ph-http-meta", "kv");            // bookkeeping (last successful fetch time)

/** A write made without a connection. Replayed by syncPending(); `at` keeps them in order. */
type Op =
  | { id: string; at: string; kind: "log"; plantId: string; body: Record<string, unknown> }
  | { id: string; at: string; kind: "checked"; plantId: string; logId: string }
  | { id: string; at: string; kind: "alert_read"; alertId: string };

type Pending = { scan: Scan; blob: Blob };
const uid = () => crypto.randomUUID();

let tokenProvider: () => string | null = () => null;
let onUnauthorized: () => void = () => {};
export function configureHttpApi(opts: { token: () => string | null; onUnauthorized: () => void }) {
  tokenProvider = opts.token;
  onUnauthorized = opts.onUnauthorized;
}

async function req<T>(path: string, init: RequestInit = {}): Promise<T> {
  const token = tokenProvider();
  let res: Response;
  try {
    res = await fetch(BASE + path, {
      ...init,
      headers: { ...(init.body instanceof FormData ? {} : { "Content-Type": "application/json" }),
                 ...(token ? { Authorization: `Bearer ${token}` } : {}), ...init.headers },
    });
  } catch {
    throw new ApiError(0, "NETWORK", "No connection");
  }
  if (res.status === 204) return undefined as T;
  const body = await res.json().catch(() => ({}));
  if (!res.ok) {
    const err = body?.error ?? {};
    if (res.status === 401) onUnauthorized();
    throw new ApiError(res.status, err.code ?? "HTTP_ERROR", err.message ?? res.statusText);
  }
  return body as T;
}

async function cached<T>(key: string, fetcher: () => Promise<T>): Promise<T> {
  try {
    const v = await fetcher();
    await set(key, v, cacheDb);
    await set("last_fetch", new Date().toISOString(), metaDb);
    return v;
  } catch (e) {
    if (e instanceof ApiError && e.code === "NETWORK") {
      const v = await get<T>(key, cacheDb);
      if (v !== undefined) return v;
    }
    throw e;
  }
}

async function upload(p: Pending): Promise<Scan> {
  const fd = new FormData();
  fd.append("image", p.blob, "leaf.jpg");
  fd.append("crop_id", p.scan.crop_id);
  if (p.scan.plant_id) fd.append("plant_id", p.scan.plant_id);
  fd.append("captured_at", p.scan.captured_at);
  fd.append("client_id", p.scan.id);
  return req<Scan>("/api/predict", { method: "POST", body: fd });
}

async function pendingScans(): Promise<Scan[]> {
  const out: Scan[] = [];
  for (const k of await keys(pendingDb)) {
    const p = await get<Pending>(k, pendingDb);
    if (p) out.push(p.scan);
  }
  return out;
}

const isNetwork = (e: unknown) => e instanceof ApiError && e.code === "NETWORK";

async function enqueue(op: Op) { await set(op.at + ":" + op.id, op, outboxDb); }
async function outbox(): Promise<[string, Op][]> {
  const ks = ((await keys(outboxDb)) as string[]).sort();
  const out: [string, Op][] = [];
  for (const k of ks) { const op = await get<Op>(k, outboxDb); if (op) out.push([k, op]); }
  return out;
}
/** Edit a saved response in place so the screen reflects an offline change until the next sync. */
async function patchCache<T>(key: string, fn: (v: T) => T) {
  const v = await get<T>(key, cacheDb);
  if (v !== undefined) await set(key, fn(v), cacheDb);
}

async function primaryFarm(): Promise<{ id: string; latitude: number | null; longitude: number | null } | undefined> {
  const farms = await cached("farms", () => req<{ id: string; latitude: number | null; longitude: number | null }[]>("/api/farms"));
  return farms.find((f) => f.latitude != null) ?? farms[0];
}

function localLog(plantId: string, body: Record<string, unknown>, at: string): HealthLog {
  return {
    id: `local-${body.client_id}`, plant_id: plantId, scan_id: null, kind: body.kind as HealthLog["kind"],
    note: (body.note as string) ?? null, treatment_category: (body.treatment_category as HealthLog["treatment_category"]) ?? null,
    product: (body.product as string) ?? null, dose: (body.dose as string) ?? null,
    applied_on: (body.applied_on as string) ?? (body.kind === "treatment" ? at.slice(0, 10) : null),
    reassess_on: (body.reassess_on as string) ?? null, reassess_done_at: null, created_at: at, pending: true,
  };
}

export const httpApi: Api = {
  async predict(input: PredictInput) {
    const localScan: Scan = {
      id: "local-" + uid(), crop_id: input.crop, plant_id: input.plantId, thumb: input.thumb, status: "pending_upload",
      top_disease_id: null, top_confidence: null, predictions: [], model_version: null, is_demo: false,
      captured_at: new Date().toISOString(), feedback: null,
    };
    const pending: Pending = { scan: localScan, blob: input.image };
    const saveOffline = async () => {
      // answer now with the phone's copy of the model, if downloaded; the server re-checks on upload
      try { localScan.device = await classifyOnDevice(input.image, input.crop, diseases.filter((d) => d.crop_id === input.crop).map((d) => d.id)); }
      catch (e) { console.warn("on-device check failed", e); localScan.device = null; }   // → "saved, will check later"
      await set(localScan.id, pending, pendingDb);
      return localScan;
    };
    if (!navigator.onLine) return saveOffline();
    try {
      return await upload(pending);
    } catch (e) {
      if (e instanceof ApiError && e.code === "NETWORK") return saveOffline();   // connection dropped mid-upload
      throw e;
    }
  },

  async syncPending() {
    if (!navigator.onLine) return 0;
    let n = 0;
    // 1. records written offline, oldest first (a 'checked' may refer to a note written offline)
    for (const [k, op] of await outbox()) {
      try {
        if (op.kind === "log") {
          const saved = await req<HealthLog>(`/api/plants/${op.plantId}/logs`, { method: "POST", body: JSON.stringify(op.body) });
          await set(`local-${op.body.client_id}`, saved.id, mapDb);
        } else if (op.kind === "checked") {
          const logId = op.logId.startsWith("local-") ? await get<string>(op.logId, mapDb) : op.logId;
          if (logId) await req(`/api/plants/${op.plantId}/logs/${logId}/checked`, { method: "POST" });
        } else {
          await req(`/api/alerts/${op.alertId}/read`, { method: "POST" });
        }
        await del(k, outboxDb);
        n++;
      } catch (e) {
        if (isNetwork(e) || (e instanceof ApiError && (e.status === 429 || e.status >= 500))) return n;   // try later, keep order
        await del(k, outboxDb);   // rejected for good (e.g. plant deleted) — don't block the queue
      }
    }
    // 2. scans
    for (const k of (await keys(pendingDb)) as string[]) {
      const p = await get<Pending>(k, pendingDb);
      if (!p) continue;
      try {
        const s = await upload(p);
        await set(k, s.id, mapDb);
        await del(k, pendingDb);
        n++;
      } catch (e) {
        if (e instanceof ApiError && (e.code === "NETWORK" || e.status === 429)) break;  // try later
        await del(k, pendingDb);   // permanently rejected (e.g. invalid image) — don't retry forever
      }
    }
    return n;
  },

  async listScans() {
    const server = await cached("scans", () => req<Scan[]>("/api/scans?limit=100"));
    return [...(await pendingScans()), ...server].sort((a, b) => b.captured_at.localeCompare(a.captured_at));
  },

  async getScan(id) {
    if (id.startsWith("local-")) {
      const p = await get<Pending>(id, pendingDb);
      if (p) return p.scan;
      const serverId = await get<string>(id, mapDb);
      if (!serverId) return undefined;
      id = serverId;
    }
    try {
      return await cached(`scan:${id}`, () => req<Scan>(`/api/scans/${id}`));
    } catch (e) {
      if (e instanceof ApiError && e.status === 404) return undefined;
      throw e;
    }
  },

  async setFeedback(id, fb) {
    await req(`/api/scans/${id}/feedback`, { method: "POST", body: JSON.stringify({ feedback: fb }) });
  },

  listPlants: () => cached("plants", () => req<Plant[]>("/api/plants")),
  async getPlant(id) {
    try { return await cached(`plant:${id}`, () => req<Plant>(`/api/plants/${id}`)); }
    catch (e) { if (e instanceof ApiError && e.status === 404) return undefined; throw e; }
  },
  async findPlantByQr(token) {
    try { return await req<Plant>(`/api/plants/qr/${encodeURIComponent(token)}`); }
    catch (e) { if (e instanceof ApiError && e.status === 404) return undefined; throw e; }
  },
  createPlant: (p) => req<Plant>("/api/plants", { method: "POST", body: JSON.stringify(p) }),
  async listLogs(plantId) {
    const server = await cached(`logs:${plantId}`, () => req<HealthLog[]>(`/api/plants/${plantId}/logs`));
    // records still in the outbox (shown with a 'waiting to sync' mark); drop any the server already has
    const queued = (await outbox()).flatMap(([, op]) => (op.kind === "log" && op.plantId === plantId ? [op] : []));
    const local = queued.filter((op) => !server.some((l) => l.id === `local-${op.body.client_id}`))
      .map((op) => localLog(op.plantId, op.body, op.at));
    const checked = new Set((await outbox()).flatMap(([, op]) => (op.kind === "checked" ? [op.logId] : [])));
    return [...local, ...server.filter((l) => !l.id.startsWith("local-"))]
      .map((l) => (checked.has(l.id) && !l.reassess_done_at ? { ...l, reassess_done_at: new Date().toISOString() } : l));
  },
  async addLog({ plant_id, ...input }) {
    const cid = uid();
    const at = new Date().toISOString();
    const body = { ...input, client_id: cid, recorded_at: at };
    const queue = async () => { await enqueue({ id: cid, at, kind: "log", plantId: plant_id, body }); return localLog(plant_id, body, at); };
    if (!navigator.onLine) return queue();
    try { return await req<HealthLog>(`/api/plants/${plant_id}/logs`, { method: "POST", body: JSON.stringify(body) }); }
    catch (e) { if (isNetwork(e)) return queue(); throw e; }
  },
  updatePlant: (id, patch) => req<Plant>(`/api/plants/${id}`, { method: "PATCH", body: JSON.stringify(patch) }),
  async getPlantSummary(id) {
    try { return await cached(`summary:${id}`, () => req<PlantSummary>(`/api/plants/${id}/summary`)); }
    catch (e) { if (e instanceof ApiError && e.status === 404) return undefined; throw e; }
  },
  async markChecked(plantId, logId) {
    const queue = async () => {
      const at = new Date().toISOString();
      await enqueue({ id: uid(), at, kind: "checked", plantId, logId });
      for (const d of [1, 3]) await patchCache<Reminder[]>(`reminders:${d}`, (rs) => rs.filter((r) => r.log_id !== logId));
      await patchCache<PlantSummary>(`summary:${plantId}`, (sm) => ({ ...sm, next_check_on: null }));   // until the next sync
    };
    if (!navigator.onLine || logId.startsWith("local-")) return queue();
    try { await req(`/api/plants/${plantId}/logs/${logId}/checked`, { method: "POST" }); }
    catch (e) { if (isNetwork(e)) return queue(); throw e; }
  },
  async listReminders(daysAhead = 3) {
    const rs = await cached(`reminders:${daysAhead}`, () => req<Reminder[]>(`/api/reminders?days_ahead=${daysAhead}`));
    const done = new Set((await outbox()).flatMap(([, op]) => (op.kind === "checked" ? [op.logId] : [])));
    return rs.filter((r) => !done.has(r.log_id));
  },

  async getWeather() {
    const farm = await primaryFarm();
    if (!farm || farm.latitude == null) throw new ApiError(400, "FARM_LOCATION_MISSING", "Farm location needed");
    return cached("weather:v2", () => req<WeatherSnapshot>(`/api/weather?farm_id=${farm.id}`));
  },

  async setFarmLocation(lat, lon) {
    // ~100 m precision is plenty for regional weather and keeps exact home locations out of the DB (NFR-12).
    const round = (v: number) => Math.round(v * 1000) / 1000;
    const loc = { latitude: round(lat), longitude: round(lon) };
    const existing = await primaryFarm();      // update the farm the plants are on; don't create a second, empty one
    if (existing) await req(`/api/farms/${existing.id}`, { method: "PATCH", body: JSON.stringify(loc) });
    else await req("/api/farms", { method: "POST", body: JSON.stringify({ name: "My farm", ...loc }) });
  },

  async getRisk(_crops: CropId[]) {
    const farm = await primaryFarm();
    if (!farm || farm.latitude == null) throw new ApiError(400, "FARM_LOCATION_MISSING", "Farm location needed");
    return cached("risk:v2", () => req<RiskReport>(`/api/risk/${farm.id}`));
  },
  async listAlerts(unreadOnly = false) {
    const as = await cached(`alerts:${unreadOnly}`, () => req<Alert[]>(`/api/alerts${unreadOnly ? "?unread_only=true" : ""}`));
    const read = new Set((await outbox()).flatMap(([, op]) => (op.kind === "alert_read" ? [op.alertId] : [])));
    return as.filter((a) => !(unreadOnly && read.has(a.id))).map((a) => (read.has(a.id) && !a.read_at ? { ...a, read_at: new Date().toISOString() } : a));
  },
  async markAlertRead(id) {
    const queue = () => enqueue({ id: uid(), at: new Date().toISOString(), kind: "alert_read", alertId: id });
    if (!navigator.onLine) return queue();
    try { await req(`/api/alerts/${id}/read`, { method: "POST" }); }
    catch (e) { if (isNetwork(e)) return queue(); throw e; }
  },

  getSensors: () => cached("devices", () => req<SensorDevice[]>("/api/devices")),
  async getActiveModel() {
    try { return await cached("model", () => req<ModelInfo>("/api/model")); }
    catch (e) { if (e instanceof ApiError && e.status === 404) return null; throw e; }
  },

  async getFarmLocation() {
    try {
      const f = await primaryFarm();
      return f && f.latitude != null && f.longitude != null ? { lat: f.latitude, lon: f.longitude } : null;
    } catch { return null; }
  },
  async getOnDeviceManifest() {
    try { return await req<OnDeviceManifest>("/api/model/ondevice"); }
    catch (e) { if (e instanceof ApiError && e.status === 404) return null; throw e; }
  },
  async downloadOnDeviceModel(m) {
    const token = tokenProvider();
    const r = await fetch(BASE + m.model_path, { headers: token ? { Authorization: `Bearer ${token}` } : {} })
      .catch(() => { throw new ApiError(0, "NETWORK", "No connection"); });
    if (!r.ok) throw new ApiError(r.status, "HTTP_ERROR", r.statusText);
    return r.arrayBuffer();
  },
  async pendingCount() {
    return (await keys(pendingDb)).length + (await keys(outboxDb)).length;
  },
  async lastUpdated() { return (await get<string>("last_fetch", metaDb)) ?? null; },
  async prefetch() {
    if (!navigator.onLine) return;
    try {
      await Promise.all([httpApi.listScans(), httpApi.listReminders(1), httpApi.listReminders(3), httpApi.getActiveModel()]);
      const plants = await httpApi.listPlants();
      for (const p of plants.slice(0, 40)) await Promise.all([httpApi.getPlantSummary(p.id), httpApi.listLogs(p.id)]);
      await Promise.allSettled([httpApi.getWeather(), httpApi.getRisk([]), httpApi.listAlerts(false), httpApi.listAlerts(true)]);
    } catch { /* best effort: next visit tries again */ }
  },

  async clearAll() {
    for (const store of [pendingDb, mapDb, cacheDb, outboxDb, metaDb]) for (const k of await keys(store)) await del(k, store);
  },
};
