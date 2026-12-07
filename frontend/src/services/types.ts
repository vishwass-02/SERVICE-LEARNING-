import type { CropId } from "@/lib/kb";

export type ScanStatus = "pending_upload" | "completed" | "uncertain";
export type DataSource = "SIMULATED" | "WEATHER_API" | "LIVE_SENSOR";
export type RiskLevel = "low" | "elevated" | "high";

export interface Prediction { disease_id: string; p: number }

export interface Scan {
  id: string;
  crop_id: CropId;
  plant_id: string | null;
  thumb: string | null;       // data URL (offline/mock) or short-lived signed URL (server)
  status: ScanStatus;
  top_disease_id: string | null;
  top_confidence: number | null;
  predictions: Prediction[];
  model_version: string | null;
  is_demo: boolean;           // true while the mock API is in use
  captured_at: string;        // ISO
  feedback: "correct" | "wrong" | null;
  severity_pct?: number | null;          // % of visible leaf area affected (segmentation model)
  severity_band?: "low" | "moderate" | "high" | null;
  severity_provisional?: boolean | null; // generic cut-offs, not validated for this disease
  severity_model?: string | null;
  severity_is_demo?: boolean | null;
  overlay?: string | null;               // lesion overlay image URL
  /** Why no answer was given: "no_leaf" = the photo doesn't show a plant leaf. */
  reject_reason?: "no_leaf" | null;
  /** Answer from the on-device model while offline; replaced by the server's when the scan uploads. */
  device?: import("@/lib/ondevice").DeviceResult | null;
}

export type PlantStatus = "not_checked" | "healthy" | "needs_attention" | "improving" | "stable" | "worsening";
export type TreatmentCategory = "cultural" | "biological" | "organic" | "chemical" | "other";

export interface Plant {
  id: string;
  crop_id: CropId;
  label: string;
  planted_on: string | null;
  qr_token: string;
  created_at: string;
  archived_at?: string | null;
  status?: PlantStatus;
  change_pts?: number | null;
  last_scan_at?: string | null;
  last_disease_id?: string | null;
  last_severity_pct?: number | null;
  next_check_on?: string | null;
}

export interface HealthLog {
  id: string;
  plant_id: string;
  scan_id: string | null;
  kind?: "note" | "treatment" | "scan";
  note: string | null;
  treatment_category?: TreatmentCategory | null;
  product?: string | null;
  dose?: string | null;
  applied_on?: string | null;
  reassess_on: string | null;
  reassess_done_at?: string | null;
  created_at: string;
  pending?: boolean;          // written offline, not yet on the server
}

export interface LogInput {
  plant_id: string;
  kind: "note" | "treatment";
  note: string | null;
  treatment_category?: TreatmentCategory | null;
  product?: string | null;
  dose?: string | null;
  applied_on?: string | null;
  reassess_on: string | null;
}

export interface TrendPoint { scan_id: string; captured_at: string; status: string; disease_id: string | null; severity_pct: number | null }
export interface ComparePhoto { scan_id: string; captured_at: string; disease_id: string | null; severity_pct: number | null; image: string | null; overlay: string | null }

export interface PlantSummary {
  plant: Plant;
  status: PlantStatus;
  change_pts: number | null;
  trend: TrendPoint[];
  first_scan: ComparePhoto | null;
  latest_scan: ComparePhoto | null;
  treatments: HealthLog[];
  next_check_on: string | null;
}

export interface Reminder { log_id: string; plant_id: string; plant_label: string; crop_id: CropId; reassess_on: string; overdue_days: number; note: string | null }

export interface DayForecast {
  date: string; tmax: number; tmin: number; rain_mm: number; rh_mean: number;
  rain_prob_max: number | null; wind_max: number; wet_hours: number;
}
export type { SprayWindow, OutlookDay, RiskItem, RiskNote } from "@/lib/risk";
import type { SprayWindow, RiskItem, RiskNote } from "@/lib/risk";

export interface WeatherSnapshot {
  observed_at: string;
  temperature_c: number;
  humidity_pct: number;
  rainfall_mm_24h: number;
  wind_kmh: number;
  source: DataSource;
  is_demo: boolean;
  days: DayForecast[];
  spray_windows: SprayWindow[];
}

export interface RiskReport {
  items: RiskItem[];
  notes: RiskNote[];
  generated_at: string;
  data_through: string | null;      // last forecast hour used (IST, naive)
  observed_through: string;         // 'now' (IST, naive) — later hours are forecast
}

export interface AlertReason {
  kind: "now" | "forecast";
  model: string;
  provisional: boolean;
  metrics: Record<string, number | string | boolean>;
  thresholds: Record<string, number>;
  expected_on: string | null;
}
export interface Alert {
  id: string; farm_id: string; disease_id: string; crop_id: CropId; level: RiskLevel; reason: AlertReason;
  valid_from: string; valid_to: string; read_at: string | null; active: boolean;
}

export interface SensorDevice {
  id: string;
  status: "LIVE" | "OFFLINE" | "STALE" | "SIMULATED";
  last_seen_at: string | null;
  reading: { temperature_c: number | null; humidity_pct: number | null; soil_moisture_pct: number | null; leaf_wetness: boolean | null; source: DataSource } | null;
}

export interface PredictInput { crop: CropId; image: Blob; thumb: string; plantId: string | null }

export interface ModelInfo {
  name: string;
  is_demo: boolean;
  confidence_threshold: number;
  temperature: number;
  input_size: number | null;
  metrics: { controlled_macro_f1: number | null; field_macro_f1: number | null; unsupported_rejected: number | null; ece_val: number | null };
  activated_at: string | null;
  severity_model?: { name: string; is_demo: boolean; metrics: { lesion_iou: number | null; severity_mae_pts: number | null } } | null;
}

/** Error with the API's machine-readable code, e.g. "FARM_LOCATION_MISSING", "RATE_LIMITED". */
export class ApiError extends Error {
  constructor(public status: number, public code: string, message: string) { super(message); }
}

/** Contract the UI depends on. Implemented by mockApi (on-device demo) and httpApi (FastAPI backend). */
export interface Api {
  predict(input: PredictInput): Promise<Scan>;
  syncPending(): Promise<number>;
  /** Scans + records waiting to be sent. */
  pendingCount(): Promise<number>;
  /** Active classifier for offline use, or null when there is none to download (e.g. demo). */
  getOnDeviceManifest(): Promise<import("@/lib/ondevice").OnDeviceManifest | null>;
  downloadOnDeviceModel(m: import("@/lib/ondevice").OnDeviceManifest): Promise<ArrayBuffer>;
  /** When data shown offline was last fetched from the server (ISO), or null. */
  lastUpdated(): Promise<string | null>;
  /** While online, refresh saved copies of history, plants and their records so they open offline. */
  prefetch(): Promise<void>;
  listScans(): Promise<Scan[]>;
  getScan(id: string): Promise<Scan | undefined>;
  setFeedback(id: string, fb: "correct" | "wrong"): Promise<void>;
  listPlants(): Promise<Plant[]>;
  getPlant(id: string): Promise<Plant | undefined>;
  findPlantByQr(token: string): Promise<Plant | undefined>;
  createPlant(p: { crop_id: CropId; label: string; planted_on: string | null }): Promise<Plant>;
  listLogs(plantId: string): Promise<HealthLog[]>;
  addLog(l: LogInput): Promise<HealthLog>;
  updatePlant(id: string, patch: { label?: string; planted_on?: string | null; archived?: boolean }): Promise<Plant>;
  getPlantSummary(id: string): Promise<PlantSummary | undefined>;
  markChecked(plantId: string, logId: string): Promise<void>;
  listReminders(daysAhead?: number): Promise<Reminder[]>;
  getWeather(): Promise<WeatherSnapshot>;
  /** Create/update the user's farm location (needed for weather & risk). */
  setFarmLocation(lat: number, lon: number): Promise<void>;
  /** The farm's (rounded) location, or null if not shared yet. */
  getFarmLocation(): Promise<{ lat: number; lon: number } | null>;
  getRisk(crops: CropId[]): Promise<RiskReport>;
  listAlerts(unreadOnly?: boolean): Promise<Alert[]>;
  markAlertRead(id: string): Promise<void>;
  getSensors(): Promise<SensorDevice[]>;
  getActiveModel(): Promise<ModelInfo | null>;
  clearAll(): Promise<void>;
}
