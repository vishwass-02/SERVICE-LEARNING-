/**
 * Line-for-line port of backend/app/risk_engine/models.py, used by the on-device demo so it shows
 * the same models, thresholds and outlook as the real backend. Keep the two in step:
 * backend/tests/test_risk_parity.py runs both on the same inputs and compares the output.
 *
 * Times are naive local (IST) strings "YYYY-MM-DDTHH:MM", handled as UTC milliseconds so no time-zone
 * conversion ever happens. Self-contained (no app imports) so Node can run it directly in the parity test.
 */
export type Level = "low" | "elevated" | "high";
export const RANK: Record<Level, number> = { low: 0, elevated: 1, high: 2 };

export interface Hour { t: string; temp: number; rh: number; rain: number; wind: number; rain_prob: number | null }
interface H extends Hour { ms: number; day: string; hour: number; wet: boolean }
export interface DiseaseIn {
  id: string; crop_id?: string; is_healthy?: boolean;
  rule_hints?: { temp_c_min?: number; temp_c_max?: number; rh_pct_min?: number | null; needs_leaf_wetness?: boolean } | null;
}
interface Result { level: Level; metrics: Record<string, number | string | boolean>; thresholds: Record<string, number> }
export interface OutlookDay { date: string; level: Level }
export interface RiskItem {
  disease_id: string; crop_id: string | undefined; model: string; provisional: boolean; sources: string[];
  level: Level; metrics: Result["metrics"]; thresholds: Result["thresholds"];
  outlook: OutlookDay[]; peak_level: Level; first_high_on: string | null;
}
export interface RiskNote { disease_id: string; crop_id: string | undefined; reason: "vector_borne" }
export interface SprayWindow { date: string; start: string; end: string }

const HOUR = 3_600_000, DAY = 24 * HOUR;
const WET_RH = 90, WET_RAIN_MM = 0.1;
const toMs = (t: string) => Date.parse(t.length === 16 ? `${t}:00Z` : t.endsWith("Z") ? t : `${t}Z`);
const fromMs = (ms: number) => new Date(ms).toISOString().slice(0, 16);
const dayOf = (ms: number) => new Date(ms).toISOString().slice(0, 10);
const addDays = (d: string, n: number) => dayOf(Date.parse(`${d}T00:00:00Z`) + n * DAY);
const at = (d: string, hour: number) => Date.parse(`${d}T00:00:00Z`) + hour * HOUR;

export function prepare(hours: Hour[]): H[] {
  return hours.map((h) => {
    const ms = toMs(h.t);
    return { ...h, ms, day: dayOf(ms), hour: new Date(ms).getUTCHours(), wet: h.rh >= WET_RH || h.rain >= WET_RAIN_MM };
  });
}

const windowOf = (hs: H[], end: number, days: number) => hs.filter((h) => end - days * DAY < h.ms && h.ms <= end);
function byDay(hs: H[]): Map<string, H[]> {
  const m = new Map<string, H[]>();
  for (const h of hs) { const a = m.get(h.day); if (a) a.push(h); else m.set(h.day, [h]); }
  return m;
}

// ---------------------------------------------------------------- JHULSACAST
const JH_HUMID_H = 90, JH_MILD_H = 115;
function jhulsacast(hs: H[], end: number): Result {
  const w = windowOf(hs, end, 7);
  const humid = w.filter((h) => h.rh > 85).length;
  const mild = w.filter((h) => h.temp >= 7.2 && h.temp <= 26.6).length;
  const level: Level = humid >= JH_HUMID_H && mild >= JH_MILD_H ? "high"
    : humid >= (JH_HUMID_H * 2) / 3 && mild >= (JH_MILD_H * 2) / 3 ? "elevated" : "low";
  return { level, metrics: { humid_hours: humid, mild_hours: mild, hours: w.length }, thresholds: { humid_hours: JH_HUMID_H, mild_hours: JH_MILD_H } };
}

// ---------------------------------------------------------------- TOM-CAST
const DSV_TABLE: [number, number, (number | null)[]][] = [
  [13, 18, [7, 16, 21, null]], [18, 21, [4, 9, 16, 23]], [21, 26, [3, 6, 13, 21]], [26, 30, [4, 9, 16, 23]],
];
const TC_HIGH = 15, TC_ELEVATED = 10, TC_MAX_DAYS = 14;
export function dsv(wetHours: number, meanTemp: number | null): number {
  if (!wetHours || meanTemp == null) return 0;
  const t = Math.floor(meanTemp + 0.5);
  for (const [lo, hi, bounds] of DSV_TABLE) {
    if (lo <= t && t < hi) {
      let v = 0;
      bounds.forEach((b, i) => { if (b != null && wetHours >= b) v = i + 1; });
      return v;
    }
  }
  return 0;
}
function tomcast(hs: H[], end: number, resetOn: string | null): Result {
  let startDay = dayOf(end - (TC_MAX_DAYS - 1) * DAY);
  if (resetOn && resetOn > startDay) startDay = addDays(resetOn, 1);
  const days = byDay(hs.filter((h) => h.ms <= end && h.day >= startDay));
  let total = 0, n = 0;
  for (const d of [...days.keys()].sort()) {
    const wet = days.get(d)!.filter((h) => h.wet);
    total += dsv(wet.length, wet.length ? wet.reduce((s, h) => s + h.temp, 0) / wet.length : null); n++;
  }
  const level: Level = total >= TC_HIGH ? "high" : total >= TC_ELEVATED ? "elevated" : "low";
  const reset = !!resetOn && startDay === addDays(resetOn, 1);
  return { level, metrics: { dsv_total: total, days: n, since: startDay, reset_by_spray: reset }, thresholds: { dsv_total: TC_HIGH } };
}

// ---------------------------------------------------------------- rice blast nights
const BN_TMIN = 15, BN_TMAX = 24, BN_HUMID_H = 6, BN_HIGH = 5, BN_ELEVATED = 3;
function blastNight(hs: H[], end: number): Result {
  let fav = 0, nights = 0;
  const lastEvening = dayOf(end - 30 * HOUR);
  for (let k = 0; k < 7; k++) {
    const ev = at(addDays(lastEvening, -k), 18);
    const night = hs.filter((h) => ev <= h.ms && h.ms < ev + 12 * HOUR && h.ms <= end);
    if (night.length < 9) continue;
    nights++;
    const nmin = Math.min(...night.map((h) => h.temp));
    const humid = night.filter((h) => h.rh >= 90).length;
    if (BN_TMIN <= nmin && nmin <= BN_TMAX && humid >= BN_HUMID_H) fav++;
  }
  const level: Level = fav >= BN_HIGH ? "high" : fav >= BN_ELEVATED ? "elevated" : "low";
  return { level, metrics: { favourable_nights: fav, nights }, thresholds: { favourable_nights: BN_HIGH } };
}

// ---------------------------------------------------------------- generic (provisional)
const GEN_HOURS = 8, GEN_HIGH = 4, GEN_ELEVATED = 2, STORM_RAIN_MM = 20, STORM_WIND_KMH = 25;
function generic(hs: H[], end: number, hints: NonNullable<DiseaseIn["rule_hints"]>, stormTrigger: boolean): Result {
  const days = byDay(windowOf(hs, end, 7));
  let fav = 0, storm = false;
  for (const dayHours of days.values()) {
    const n = dayHours.filter((h) => hints.temp_c_min! <= h.temp && h.temp <= hints.temp_c_max! && h.rh >= hints.rh_pct_min!
      && (h.wet || !hints.needs_leaf_wetness)).length;
    if (n >= GEN_HOURS) fav++;
    if (dayHours.reduce((s, h) => s + h.rain, 0) >= STORM_RAIN_MM && Math.max(...dayHours.map((h) => h.wind)) >= STORM_WIND_KMH) storm = true;
  }
  let level: Level = fav >= GEN_HIGH ? "high" : fav >= GEN_ELEVATED ? "elevated" : "low";
  if (stormTrigger && storm && level !== "high") level = level === "low" ? "elevated" : "high";
  const metrics: Result["metrics"] = { favourable_days: fav, days: days.size };
  if (stormTrigger) metrics.storm = storm;
  return { level, metrics, thresholds: { favourable_days: GEN_HIGH } };
}

// ---------------------------------------------------------------- dispatch
export const SPECS: Record<string, { model: string; provisional: boolean; sources: string[] }> = {
  potato_late_blight: { model: "jhulsacast", provisional: false, sources: ["cpri_jhulsacast_punjab", "cpri_late_blight_forecasting"] },
  tomato_late_blight: { model: "jhulsacast", provisional: true, sources: ["cpri_jhulsacast_punjab"] },
  tomato_early_blight: { model: "tomcast", provisional: false, sources: ["ucipm_dsv_table", "madden_1978_fast"] },
  potato_early_blight: { model: "tomcast", provisional: true, sources: ["ucipm_dsv_table", "tomcast_potato_china_2023"] },
  rice_blast: { model: "blast_night", provisional: true, sources: ["crri_rice_forecasting_1971", "uasb_blast_weather_2022"] },
};
export function specFor(d: DiseaseIn) {
  const h = d.rule_hints;
  if (d.is_healthy || !h || h.rh_pct_min == null) return null;
  return SPECS[d.id] ?? { model: "generic", provisional: true, sources: [] };
}
function run(d: DiseaseIn, hs: H[], end: number, resetOn: string | null): Result {
  const m = specFor(d)!.model;
  if (m === "jhulsacast") return jhulsacast(hs, end);
  if (m === "tomcast") return tomcast(hs, end, resetOn);
  if (m === "blast_night") return blastNight(hs, end);
  return generic(hs, end, d.rule_hints!, d.id === "rice_bacterial_leaf_blight");
}

export function assess(diseases: DiseaseIn[], hours: Hour[], now: string, resets: Record<string, string> = {}, outlookDays = 7) {
  const hs = prepare(hours);
  const nowMs = toMs(now);
  const lastT = hs.length ? Math.max(...hs.map((h) => h.ms)) : nowMs;
  const items: RiskItem[] = [], notes: RiskNote[] = [];
  for (const d of diseases) {
    const spec = specFor(d);
    if (!spec) { if (!d.is_healthy) notes.push({ disease_id: d.id, crop_id: d.crop_id, reason: "vector_borne" }); continue; }
    const reset = resets[d.crop_id ?? ""] ?? null;
    const cur = run(d, hs, nowMs, reset);
    const outlook: OutlookDay[] = [];
    for (let k = 0; k < outlookDays; k++) {
      const dayEnd = at(addDays(dayOf(nowMs), k), 23);
      if (dayEnd > lastT + HOUR) break;
      outlook.push({ date: dayOf(dayEnd), level: run(d, hs, dayEnd, reset).level });
    }
    const peak = outlook.reduce<OutlookDay | null>((p, o) => (!p || RANK[o.level] > RANK[p.level] ? o : p), null);
    items.push({
      disease_id: d.id, crop_id: d.crop_id, model: spec.model, provisional: spec.provisional, sources: spec.sources,
      level: cur.level, metrics: cur.metrics, thresholds: cur.thresholds, outlook,
      peak_level: peak ? peak.level : cur.level, first_high_on: outlook.find((o) => o.level === "high")?.date ?? null,
    });
  }
  items.sort((a, b) => RANK[b.level] - RANK[a.level] || RANK[b.peak_level] - RANK[a.peak_level] || (a.disease_id < b.disease_id ? -1 : a.disease_id > b.disease_id ? 1 : 0));
  return { items, notes };
}

// ---------------------------------------------------------------- spray windows
const SPRAY_WIND_KMH = 15, SPRAY_MAX_TEMP = 32, SPRAY_DRY_AFTER_H = 4, SPRAY_RAIN_PROB = 40;
export function sprayWindows(hours: Hour[], now: string, days = 3, minLen = 2): SprayWindow[] {
  const nowMs = toMs(now);
  const floor = nowMs - (nowMs % HOUR);
  const hs = prepare(hours).filter((h) => h.ms >= floor).sort((a, b) => a.ms - b.ms);
  const idx = new Map(hs.map((h) => [h.ms, h]));
  const horizon = nowMs + days * DAY;
  const ok: number[] = [];
  for (const h of hs) {
    if (h.ms > horizon || !(h.hour >= 6 && h.hour < 18)) continue;
    const nxt = Array.from({ length: SPRAY_DRY_AFTER_H + 1 }, (_, i) => idx.get(h.ms + i * HOUR));
    if (nxt.some((x) => !x)) continue;
    const dry = nxt.every((x) => x!.rain < WET_RAIN_MM && (x!.rain_prob == null || x!.rain_prob < SPRAY_RAIN_PROB));
    if (dry && h.wind < SPRAY_WIND_KMH && h.temp < SPRAY_MAX_TEMP) ok.push(h.ms);
  }
  const out: SprayWindow[] = [];
  let start: number | null = null, prev: number | null = null;
  for (const t of [...ok, null]) {
    if (t != null && prev != null && t - prev === HOUR && dayOf(t) === dayOf(prev)) { prev = t; continue; }
    if (start != null && prev != null && (prev - start) / HOUR + 1 >= minLen)
      out.push({ date: dayOf(start), start: fromMs(start).slice(11), end: fromMs(prev + HOUR).slice(11) });
    start = prev = t;
  }
  return out;
}
