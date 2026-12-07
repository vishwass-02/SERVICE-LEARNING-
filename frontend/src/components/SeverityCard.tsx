import { useState } from "react";
import clsx from "clsx";
import { Activity } from "lucide-react";
import { useI18n } from "@/lib/i18n";
import type { Scan } from "@/services/types";
import { Card, DemoChip } from "./ui";

const BAND_CLS = { low: "bg-forest-50 text-forest", moderate: "bg-warn-bg text-warn", high: "bg-danger-bg text-danger" } as const;

/** SRS FR-27/28: visible affected leaf area from the segmentation model, with the damage map it was measured on. */
export default function SeverityCard({ scan }: { scan: Scan }) {
  const { t } = useI18n();
  const [view, setView] = useState<"photo" | "map">("map");
  if (!scan.severity_model) return null;                       // no severity model active
  const pct = scan.severity_pct;

  return (
    <Card className="space-y-3">
      <div className="flex items-center justify-between">
        <h3 className="flex items-center gap-2 font-semibold"><Activity size={18} className="text-forest" aria-hidden />{t("severity.title")}</h3>
        {scan.severity_is_demo && <DemoChip />}
      </div>
      {pct == null ? <p className="text-ink-soft">{t("severity.not_measured")}</p> : (
        <>
          <div className="flex items-end gap-3">
            <span className="text-4xl font-bold tabular-nums">{pct < 1 ? "<1" : pct.toFixed(pct < 10 ? 1 : 0)}%</span>
            {scan.severity_band && <span className={clsx("chip mb-1.5", BAND_CLS[scan.severity_band])}>{t(`severity.${scan.severity_band}` as const)}</span>}
          </div>
          {/* 0–100 bar with the provisional band edges at 5% and 25% */}
          <div className="relative h-2.5 rounded-full bg-gradient-to-r from-forest-100 via-warn-bg to-danger-bg" aria-hidden>
            <span className="absolute top-1/2 -translate-y-1/2 -translate-x-1/2 h-4 w-4 rounded-full bg-ink border-2 border-white shadow" style={{ left: `${Math.min(100, pct)}%` }} />
          </div>
          <p className="text-sm text-ink-soft">{t("severity.note")}</p>
          {pct < 1 && <p className="text-sm text-ink-soft">{t("severity.trace")}</p>}
          {scan.severity_provisional && (
            <p className="text-xs text-warn"><span className="font-semibold">{t("severity.provisional")}:</span> {t("severity.provisional_note")}</p>
          )}
          {scan.overlay && (
            <div className="space-y-2">
              <div className="grid grid-cols-2 gap-1 rounded-xl bg-forest-50 p-1" role="tablist">
                {(["photo", "map"] as const).map((v) => (
                  <button key={v} role="tab" aria-selected={view === v} onClick={() => setView(v)}
                    className={clsx("min-h-[40px] rounded-lg text-sm font-semibold", view === v ? "bg-white shadow text-forest" : "text-ink-soft")}>
                    {t(v === "photo" ? "severity.photo" : "severity.map")}
                  </button>
                ))}
              </div>
              <img src={view === "map" ? scan.overlay : scan.thumb ?? undefined} alt={t("severity.map")}
                className="w-full aspect-square object-cover rounded-xl bg-ink" />
              {view === "map" && <p className="text-xs text-ink-faint">{t("severity.map_legend")}</p>}
            </div>
          )}
        </>
      )}
    </Card>
  );
}
