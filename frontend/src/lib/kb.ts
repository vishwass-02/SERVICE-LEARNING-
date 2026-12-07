// Typed, read-only access to the Phase 1 knowledge base (knowledge_base/*.json).
import cropsJson from "@kb/crops.json";
import diseasesJson from "@kb/diseases.json";
import treatmentsJson from "@kb/treatments.json";
import referencesJson from "@kb/references.json";
import type { Lang } from "./i18n";

export type Names = Partial<Record<Lang, string | null>>;
export type CropId = "tomato" | "potato" | "rice" | "maize" | "chilli";
export type VerificationStatus = "partially_cited" | "source_cited" | "expert_verified";

export interface Crop { id: CropId; names: Names; scientific_name: string; family: string; v1_supported: boolean }

export interface Disease {
  id: string;
  crop_id: CropId;
  is_healthy: boolean;
  names: Names;
  pathogen?: { scientific_name: string; type: string; vector?: string };
  affected_parts?: string[];
  symptoms?: string[];
  favourable_conditions?: string[];
  spread?: string[];
  lookalikes?: string[];
  rule_hints?: { temp_c_min: number; temp_c_max: number; rh_pct_min: number | null; needs_leaf_wetness: boolean; from_source: boolean; notes?: string };
  verification: { status: VerificationStatus; reviewed_by: string | null; sources: string[]; gaps?: string[] };
}

export interface SourcedItem { agent?: string; active_ingredient?: string; input?: string; dose_as_published?: string; source: string }

export interface Treatment {
  disease_id: string;
  cultural: string[];
  biological: SourcedItem[];
  organic?: SourcedItem[];
  chemical: SourcedItem[];
  preventive: string[];
  seek_expert_if: string[];
  notes?: string;
  chemical_review: { status: "not_applicable" | "pending" | "approved" | "rejected"; notes: string };
}

export interface Reference { id: string; type: string; publisher: string; title: string; url: string; accessed: string }

export const crops = cropsJson.crops as Crop[];
export const diseases = diseasesJson.diseases as Disease[];
export const KB_LAST_REVIEWED: string = diseasesJson._meta.last_reviewed;
const treatments = treatmentsJson.treatments as Treatment[];
const references = referencesJson.references as Reference[];

const diseaseById = new Map(diseases.map((d) => [d.id, d]));
const treatmentById = new Map(treatments.map((t) => [t.disease_id, t]));
const refById = new Map(references.map((r) => [r.id, r]));

export const getCrop = (id: string) => crops.find((c) => c.id === id);
export const getDisease = (id: string) => diseaseById.get(id);
export const getReference = (id: string) => refById.get(id);
export const diseasesForCrop = (crop: CropId) => diseases.filter((d) => d.crop_id === crop);

/**
 * SRS FR-17 / C-4: chemical entries are stripped here unless approved,
 * so no screen can render them by accident. The backend will apply the same rule.
 */
export function getTreatment(diseaseId: string): (Treatment & { chemicalVisible: boolean }) | undefined {
  const t = treatmentById.get(diseaseId);
  if (!t) return undefined;
  const chemicalVisible = t.chemical_review.status === "approved";
  return { ...t, chemical: chemicalVisible ? t.chemical : [], chemicalVisible };
}

export const kbStats = {
  awaitingReview: diseases.filter((d) => !d.verification.reviewed_by).length,
  total: diseases.length,
  chemicalHidden: treatments.reduce((n, t) => n + (t.chemical_review.status === "approved" ? 0 : t.chemical.length), 0),
  partiallyCited: diseases.filter((d) => d.verification.status === "partially_cited").length,
};

export const CROP_EMOJI: Record<CropId, string> = { tomato: "🍅", potato: "🥔", rice: "🌾", maize: "🌽", chilli: "🌶️" };
