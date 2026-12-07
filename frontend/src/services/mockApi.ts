/**
 * Mock implementation of the Api contract, stored in IndexedDB on the device.
 * Every result it produces is flagged is_demo = true and the UI shows a DEMO warning.
 * Replace with HttpApi in Phase 3 — screens do not change.
 */
import { createStore, get, set, del, keys, getMany, clear } from "idb-keyval";
import { diseases, diseasesForCrop, type CropId } from "@/lib/kb";
import type { Alert, Api, HealthLog, Plant, PlantSummary, PredictInput, Reminder, RiskReport, Scan, SensorDevice, WeatherSnapshot } from "./types";
import { assess, sprayWindows, type Hour } from "@/lib/risk";
import { plantStatus } from "@/lib/health";
import { checkLeaf } from "@/lib/leafcheck";

const scansDb = createStore("ph-scans", "scans");
const blobsDb = createStore("ph-pending", "blobs");     // pending images waiting for internet
const plantsDb = createStore("ph-plants", "plants");
const logsDb = createStore("ph-logs", "logs");

export const DEMO_MODEL = "demo-mock-0";
export const DEMO_THRESHOLD = 0.6;

const uid = () => (crypto.randomUUID ? crypto.randomUUID() : Math.random().toString(36).slice(2) + Date.now().toString(36));
const token = () => Array.from(crypto.getRandomValues(new Uint8Array(8)), (b) => b.toString(16).padStart(2, "0")).join("");
const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms));

async function all<T>(store: ReturnType<typeof createStore>): Promise<T[]> {
  const k = await keys(store);
  return (await getMany(k, store)).filter(Boolean) as T[];
}

/** Hash of the image bytes, so the same photo always gives the same demo answer. */
async function photoHash(image: Blob) {
  const buf = new Uint8Array(await image.arrayBuffer());
  let h = 2166136261;
  for (let i = 0; i < buf.length; i += 97) { h ^= buf[i]; h = Math.imul(h, 16777619) >>> 0; }
  return h;
}

const r3 = (x: number) => Math.round(x * 1000) / 1000;

/** Demo result from the photo's colours (see lib/leafcheck): no leaf -> not identified; clean leaf -> healthy;
 *  spotted leaf -> one of the crop's diseases (which one is a demo pick, the colours can't tell diseases apart). */
async function demoClassify(crop: CropId, image: Blob) {
  const h = await photoHash(image);
  const check = await checkLeaf(image);
  const classes = diseasesForCrop(crop);
  const healthy = classes.find((d) => d.id.endsWith("_healthy"));
  const sick = classes.filter((d) => !d.id.endsWith("_healthy"));
  const pick = (k: number) => sick[(h >>> k) % sick.length]?.id ?? classes[0].id;

  if (check && !check.isLeaf) return { noLeaf: true, predictions: [], lesion: 0 };
  const lesion = check?.lesionShare ?? 0;
  let preds: { disease_id: string; p: number }[];
  const clean = !!check && lesion < 0.05 && check.offShare < 0.06;
  if (clean && healthy) {
    const top = 0.97 - lesion * 3 - check!.offShare * 2 - (h % 5) / 100;   // ~0.75–0.97: cleaner leaf, surer answer
    preds = [{ disease_id: healthy.id, p: top }, { disease_id: pick(0), p: (1 - top) * 0.7 }, { disease_id: pick(5), p: (1 - top) * 0.3 }];
  } else if (!check || lesion < 0.08) {
    // not clearly clean, not clearly spotted (or the photo couldn't be read) -> honest "not sure"
    preds = [{ disease_id: pick(0), p: 0.45 }, { disease_id: healthy?.id ?? pick(3), p: 0.35 }, { disease_id: pick(5), p: 0.2 }];
  } else {
    const top = Math.min(0.9, 0.62 + lesion * 0.6 + (h % 5) / 100);
    const second = sick.length > 1 ? pick(7) : healthy?.id ?? pick(7);
    preds = [{ disease_id: pick(0), p: top }, { disease_id: second === pick(0) ? (healthy?.id ?? second) : second, p: (1 - top) * 0.7 },
             { disease_id: healthy?.id ?? pick(9), p: (1 - top) * 0.3 }];
  }
  const seen = new Set<string>();
  preds = preds.filter((p) => !seen.has(p.disease_id) && !!seen.add(p.disease_id));
  return { noLeaf: false, predictions: preds.map((p) => ({ ...p, p: r3(p.p) })), lesion };
}

async function classifyInto(scan: Scan, image: Blob): Promise<Scan> {
  await sleep(900);                                     // simulate network + inference
  const { noLeaf, predictions, lesion } = await demoClassify(scan.crop_id, image);
  if (noLeaf) {
    return { ...scan, predictions: [], status: "uncertain", top_disease_id: null, top_confidence: null,
             model_version: DEMO_MODEL, reject_reason: "no_leaf", severity_pct: null, severity_band: null };
  }
  const top = predictions[0];
  const uncertain = top.p < DEMO_THRESHOLD;
  const healthy = top.disease_id.endsWith("_healthy");
  // severity = share of the leaf covered by spots (demo estimate)
  const sev = uncertain || healthy ? null : Math.max(1, Math.min(90, Math.round(lesion * 1000) / 10));
  return {
    severity_pct: sev,
    severity_band: sev == null ? null : sev <= 5 ? "low" : sev <= 25 ? "moderate" : "high",
    severity_provisional: sev == null ? null : true,
    severity_model: sev == null ? null : "demo-severity",
    severity_is_demo: sev == null ? null : true,
    overlay: null,
    ...scan,
    predictions,
    status: uncertain ? "uncertain" : "completed",
    top_disease_id: uncertain ? null : top.disease_id,  // FR-11: no name presented when unsure
    top_confidence: top.p,
    model_version: DEMO_MODEL,
    reject_reason: null,
  };
}

// ---------------------------------------------------------------- demo weather + risk (Phase 8)
const IST_MS = 5.5 * 3_600_000;
const nowIst = () => new Date(Date.now() + IST_MS).toISOString().slice(0, 16);

/** Deterministic, plausible hourly weather for a Bengaluru-area farm in the north-east-monsoon tail:
 *  cool humid nights, warm afternoons, a showery spell around today that dries out over the coming week.
 *  14 past days + 7 forecast days, like the real Open-Meteo request. Not real weather. */
export function demoHours(): Hour[] {
  const now = Date.parse(`${nowIst()}:00Z`);
  const start = now - (now % 86_400_000) - 14 * 86_400_000;
  const out: Hour[] = [];
  for (let i = 0; i < 21 * 24; i++) {
    const ms = start + i * 3_600_000;
    const d = Math.floor(i / 24) - 14;                 // day offset from today
    const hr = i % 24;
    const wave = Math.sin(((hr - 9) / 24) * 2 * Math.PI);        // peaks mid-afternoon
    const spell = d >= -4 && d <= 1;                             // showery days
    const noise = Math.sin(i * 12.9898) * 43758.5453 % 1;         // deterministic jitter in (−1, 1)
    const temp = 22.5 + 5.5 * wave + (spell ? -1.5 : 0) + noise * 0.8;
    const rh = Math.min(99, Math.max(40, 80 - 20 * wave + (spell ? 10 : -4) + noise * 4));
    const rain = spell && (hr === 15 || hr === 16 || (d % 2 === 0 && hr === 4)) ? 3.2 : 0;
    const wind = 6 + 5 * Math.max(0, wave) + (d === 2 ? 14 : 0);
    out.push({ t: new Date(ms).toISOString().slice(0, 16), temp: +temp.toFixed(1), rh: Math.round(rh), rain,
               wind: +wind.toFixed(1), rain_prob: rain ? 80 : spell ? 35 : 10 });
  }
  return out;
}

function demoWeather(): WeatherSnapshot {
  const hs = demoHours();
  const now = nowIst();
  const today = now.slice(0, 10);
  const nowH = hs.filter((h) => h.t <= now);
  const cur = nowH[nowH.length - 1] ?? hs[0];
  const byDay = new Map<string, Hour[]>();
  for (const h of hs) if (h.t.slice(0, 10) >= today) (byDay.get(h.t.slice(0, 10)) ?? byDay.set(h.t.slice(0, 10), []).get(h.t.slice(0, 10))!).push(h);
  const days = [...byDay.entries()].map(([date, v]) => ({
    date, tmax: Math.round(Math.max(...v.map((h) => h.temp))), tmin: Math.round(Math.min(...v.map((h) => h.temp))),
    rain_mm: +v.reduce((a, h) => a + h.rain, 0).toFixed(1), rh_mean: Math.round(v.reduce((a, h) => a + h.rh, 0) / v.length),
    rain_prob_max: Math.max(...v.map((h) => h.rain_prob ?? 0)), wind_max: Math.round(Math.max(...v.map((h) => h.wind))),
    wet_hours: v.filter((h) => h.rh >= 90 || h.rain >= 0.1).length,
  }));
  const dayAgo = new Date(Date.parse(`${now}:00Z`) - 86_400_000).toISOString().slice(0, 16);
  return {
    observed_at: new Date().toISOString(), temperature_c: cur.temp, humidity_pct: cur.rh,
    rainfall_mm_24h: +nowH.filter((h) => h.t > dayAgo).reduce((a, h) => a + h.rain, 0).toFixed(1),
    wind_kmh: cur.wind, source: "WEATHER_API", is_demo: true, days, spray_windows: sprayWindows(hs, now),
  };
}

const ALERTS_KEY = "ph.demo.alerts";
const loadAlerts = (): Alert[] => { try { return JSON.parse(localStorage.getItem(ALERTS_KEY) ?? "[]"); } catch { return []; } };
const saveAlerts = (a: Alert[]) => { try { localStorage.setItem(ALERTS_KEY, JSON.stringify(a)); } catch { /* private mode */ } };

/** Same rule as backend services/risk.write_alerts: high now, or high expected within 3 days. */
function syncDemoAlerts(items: RiskReport["items"]) {
  const now = new Date();
  const today = nowIst().slice(0, 10);
  const lookahead = new Date(Date.parse(`${today}T00:00:00Z`) + 3 * 86_400_000).toISOString().slice(0, 10);
  const alerts = loadAlerts();
  for (const r of items) {
    const kind = r.level === "high" ? "now" : r.first_high_on && r.first_high_on <= lookahead ? "forecast" : null;
    if (!kind) continue;
    const active = alerts.find((a) => a.disease_id === r.disease_id && new Date(a.valid_to) > now);
    const reason = { kind, model: r.model, provisional: r.provisional, metrics: r.metrics, thresholds: r.thresholds,
                     expected_on: kind === "forecast" ? r.first_high_on : null } as Alert["reason"];
    if (active) { if (active.reason.kind === "forecast" && kind === "now") active.reason = reason; continue; }
    alerts.push({ id: uid(), farm_id: "demo", disease_id: r.disease_id, crop_id: r.crop_id as CropId, level: "high", reason,
                  valid_from: now.toISOString(), valid_to: new Date(now.getTime() + (kind === "now" ? 1 : 4) * 86_400_000).toISOString(),
                  read_at: null, active: true });
  }
  saveAlerts(alerts);
}

async function plantScans(plantId: string): Promise<Scan[]> {
  return (await all<Scan>(scansDb)).filter((s) => s.plant_id === plantId).sort((a, b) => a.captured_at.localeCompare(b.captured_at));
}

async function enrich(p: Plant): Promise<Plant> {
  const hist = await plantScans(p.id);
  const st = plantStatus(hist);
  const last = hist[hist.length - 1];
  const next = (await all<HealthLog>(logsDb))
    .filter((l) => l.plant_id === p.id && l.reassess_on && !l.reassess_done_at).map((l) => l.reassess_on!).sort()[0] ?? null;
  return { ...p, status: st.status, change_pts: st.change_pts, next_check_on: next,
    last_scan_at: last?.captured_at ?? null, last_disease_id: last?.top_disease_id ?? null, last_severity_pct: last?.severity_pct ?? null };
}

export const mockApi: Api = {
  async predict({ crop, image, thumb, plantId }: PredictInput) {
    const base: Scan = {
      id: uid(), crop_id: crop, plant_id: plantId, thumb, status: "pending_upload",
      top_disease_id: null, top_confidence: null, predictions: [], model_version: null,
      is_demo: true, captured_at: new Date().toISOString(), feedback: null,
    };
    if (!navigator.onLine) {                            // FR-14: keep for later
      await set(base.id, image, blobsDb);
      await set(base.id, base, scansDb);
      return base;
    }
    const done = await classifyInto(base, image);
    await set(done.id, done, scansDb);
    if (plantId) {
      const log: HealthLog = { id: uid(), plant_id: plantId, scan_id: done.id, kind: "scan", note: null, reassess_on: null, created_at: done.captured_at };
      await set(log.id, log, logsDb);
    }
    return done;
  },

  async syncPending() {
    if (!navigator.onLine) return 0;
    const ids = (await keys(blobsDb)) as string[];
    let n = 0;
    for (const id of ids) {
      const [scan, blob] = await Promise.all([get<Scan>(id, scansDb), get<Blob>(id, blobsDb)]);
      if (!scan || !blob) { await del(id, blobsDb); continue; }
      const done = await classifyInto(scan, blob);
      await set(id, done, scansDb);
      await del(id, blobsDb);
      n++;
    }
    return n;
  },

  async listScans() {
    return (await all<Scan>(scansDb)).sort((a, b) => b.captured_at.localeCompare(a.captured_at));
  },
  getScan: (id) => get<Scan>(id, scansDb),
  async setFeedback(id, fb) {
    const s = await get<Scan>(id, scansDb);
    if (s) await set(id, { ...s, feedback: fb }, scansDb);
  },

  async listPlants() {
    const plants = (await all<Plant>(plantsDb)).filter((p) => !p.archived_at).sort((a, b) => b.created_at.localeCompare(a.created_at));
    return Promise.all(plants.map(enrich));
  },
  async getPlant(id) {
    const p = await get<Plant>(id, plantsDb);
    return p ? enrich(p) : undefined;
  },
  async updatePlant(id, patch) {
    const p = await get<Plant>(id, plantsDb);
    if (!p) throw new Error("not found");
    const next: Plant = { ...p, ...(patch.label !== undefined ? { label: patch.label } : {}),
      ...("planted_on" in patch ? { planted_on: patch.planted_on ?? null } : {}),
      ...(patch.archived !== undefined ? { archived_at: patch.archived ? new Date().toISOString() : null } : {}) };
    await set(id, next, plantsDb);
    return enrich(next);
  },
  async getPlantSummary(id): Promise<PlantSummary | undefined> {
    const p = await get<Plant>(id, plantsDb);
    if (!p) return undefined;
    const plant = await enrich(p);
    const hist = await plantScans(id);
    const logs = (await all<HealthLog>(logsDb)).filter((l) => l.plant_id === id);
    const confident = hist.filter((s) => s.status === "completed");
    const photo = (s: Scan | undefined) => s ? { scan_id: s.id, captured_at: s.captured_at, disease_id: s.top_disease_id,
      severity_pct: s.severity_pct ?? null, image: s.thumb, overlay: s.overlay ?? null } : null;
    return {
      plant, status: plant.status!, change_pts: plant.change_pts ?? null, next_check_on: plant.next_check_on ?? null,
      trend: hist.map((s) => ({ scan_id: s.id, captured_at: s.captured_at, status: s.status, disease_id: s.top_disease_id, severity_pct: s.severity_pct ?? null })),
      first_scan: confident.length >= 2 ? photo(confident[0]) : null,
      latest_scan: photo(confident[confident.length - 1]),
      treatments: logs.filter((l) => l.kind === "treatment").sort((a, b) => (b.applied_on ?? b.created_at).localeCompare(a.applied_on ?? a.created_at)),
    };
  },
  async markChecked(_plantId, logId) {
    const l = await get<HealthLog>(logId, logsDb);
    if (l && !l.reassess_done_at) await set(logId, { ...l, reassess_done_at: new Date().toISOString() }, logsDb);
  },
  async listReminders(daysAhead = 3): Promise<Reminder[]> {
    const plants = new Map((await all<Plant>(plantsDb)).filter((p) => !p.archived_at).map((p) => [p.id, p]));
    const today = new Date(); today.setHours(0, 0, 0, 0);
    const limit = new Date(today); limit.setDate(limit.getDate() + daysAhead);
    return (await all<HealthLog>(logsDb))
      .filter((l) => l.reassess_on && !l.reassess_done_at && plants.has(l.plant_id) && new Date(l.reassess_on) <= limit)
      .map((l) => {
        const p = plants.get(l.plant_id)!;
        const overdue = Math.round((today.getTime() - new Date(l.reassess_on! + "T00:00:00").getTime()) / 86_400_000);
        return { log_id: l.id, plant_id: p.id, plant_label: p.label, crop_id: p.crop_id, reassess_on: l.reassess_on!, overdue_days: overdue, note: l.note };
      })
      .sort((a, b) => a.reassess_on.localeCompare(b.reassess_on) || a.plant_label.localeCompare(b.plant_label));
  },
  async findPlantByQr(t) { return (await all<Plant>(plantsDb)).find((p) => p.qr_token === t); },
  async createPlant(p) {
    const plant: Plant = { ...p, id: uid(), qr_token: token(), created_at: new Date().toISOString() };
    await set(plant.id, plant, plantsDb);
    return plant;
  },
  async listLogs(plantId) {
    return (await all<HealthLog>(logsDb)).filter((l) => l.plant_id === plantId).sort((a, b) => b.created_at.localeCompare(a.created_at));
  },
  async addLog(l) {
    const log: HealthLog = { ...l, id: uid(), scan_id: null, created_at: new Date().toISOString(),
      applied_on: l.applied_on ?? (l.kind === "treatment" ? new Date().toISOString().slice(0, 10) : null) };
    await set(log.id, log, logsDb);
    return log;
  },

  async getWeather() { await sleep(250); return demoWeather(); },
  async setFarmLocation() { /* demo weather ignores location */ },
  async getFarmLocation() { return { lat: 13.14, lon: 78.12 }; },   // demo farm near Kolar

  /** Same models as the backend (lib/risk.ts, parity-tested), on generated demo weather. */
  async getRisk(cropIds) {
    await sleep(200);
    const plants = await all<Plant>(plantsDb);
    const active = plants.filter((p) => !p.archived_at);
    const crops = active.length ? [...new Set(active.map((p) => p.crop_id))] : cropIds;
    const logs = await all<HealthLog>(logsDb);
    const resets: Record<string, string> = {};
    for (const l of logs) {
      const p = plants.find((x) => x.id === l.plant_id);
      if (p && l.kind === "treatment" && l.applied_on && ["chemical", "biological", "organic"].includes(l.treatment_category ?? "")
          && (!resets[p.crop_id] || l.applied_on > resets[p.crop_id])) resets[p.crop_id] = l.applied_on;
    }
    const hs = demoHours();
    const now = nowIst();
    const res = assess(diseases.filter((d) => crops.includes(d.crop_id)), hs, now, resets);
    syncDemoAlerts(res.items);
    return { ...res, generated_at: new Date().toISOString(), data_through: hs[hs.length - 1].t, observed_through: now.slice(0, 13) + ":00" };
  },

  async listAlerts(unreadOnly = false) {
    const now = new Date();
    const cutoff = now.getTime() - 7 * 86_400_000;
    return loadAlerts().map((a) => ({ ...a, active: new Date(a.valid_to) > now }))
      .filter((a) => new Date(a.valid_to).getTime() > cutoff && (!unreadOnly || (!a.read_at && a.active)))
      .sort((a, b) => Number(b.active) - Number(a.active) || b.valid_from.localeCompare(a.valid_from));
  },
  async markAlertRead(id) {
    saveAlerts(loadAlerts().map((a) => (a.id === id && !a.read_at ? { ...a, read_at: new Date().toISOString() } : a)));
  },

  async getSensors(): Promise<SensorDevice[]> {
    return [{
      id: "ESP32_SIM_001", status: "SIMULATED", last_seen_at: new Date(Date.now() - 4 * 60_000).toISOString(),
      reading: { temperature_c: 23.8, humidity_pct: 87, soil_moisture_pct: 41, leaf_wetness: true, source: "SIMULATED" },
    }];
  },

  async getActiveModel() {
    return { name: DEMO_MODEL, is_demo: true, confidence_threshold: DEMO_THRESHOLD, temperature: 1, input_size: null,
             metrics: { controlled_macro_f1: null, field_macro_f1: null, unsupported_rejected: null, ece_val: null }, activated_at: null };
  },

  // The demo keeps everything on the phone, so there's nothing to send or refresh.
  async pendingCount() { return 0; },
  async getOnDeviceManifest() { return null; },       // the demo's results are simulated; nothing to download
  async downloadOnDeviceModel() { throw new Error("not available in the demo"); },
  async lastUpdated() { return null; },
  async prefetch() {},

  async clearAll() {
    await Promise.all([clear(scansDb), clear(blobsDb), clear(plantsDb), clear(logsDb)]);
  },
};
