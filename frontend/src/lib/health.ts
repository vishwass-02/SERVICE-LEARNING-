/**
 * Plant status from scan history — same rules as backend/app/services/health.py (keep them in sync).
 * Used by the on-device demo mode; the server computes it when the backend is connected.
 */
import { getDisease } from "./kb";
import type { PlantStatus, Scan } from "@/services/types";

export const CHANGE_PTS = 5;

export function plantStatus(scansOldestFirst: Scan[]): { status: PlantStatus; change_pts: number | null } {
  if (!scansOldestFirst.length) return { status: "not_checked", change_pts: null };
  const confident = scansOldestFirst.filter((s) => s.status === "completed" && s.top_disease_id);
  if (!confident.length) return { status: "needs_attention", change_pts: null };
  const latest = confident[confident.length - 1];
  if (getDisease(latest.top_disease_id!)?.is_healthy) return { status: "healthy", change_pts: null };
  const same = confident.filter((s) => s.top_disease_id === latest.top_disease_id && s.severity_pct != null);
  if (same.length < 2 || latest.severity_pct == null) return { status: "needs_attention", change_pts: null };
  const change = Math.round((same[same.length - 1].severity_pct! - same[same.length - 2].severity_pct!) * 10) / 10;
  return { status: change >= CHANGE_PTS ? "worsening" : change <= -CHANGE_PTS ? "improving" : "stable", change_pts: change };
}
