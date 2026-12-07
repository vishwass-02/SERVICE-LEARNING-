import { useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import clsx from "clsx";
import { AlarmClock, CheckCircle2, CircleDashed, CircleHelp, Minus, ShieldAlert, TrendingDown, TrendingUp, Leaf } from "lucide-react";
import { useI18n } from "@/lib/i18n";
import { CROP_EMOJI, getDisease } from "@/lib/kb";
import { api } from "@/services/api";
import type { ComparePhoto, PlantStatus, Reminder, TreatmentCategory } from "@/services/types";
import { Card, formatDate } from "./ui";

const STATUS: Record<PlantStatus, { cls: string; Icon: typeof CheckCircle2 }> = {
  not_checked:     { cls: "bg-gray-100 text-ink-soft", Icon: CircleDashed },
  healthy:         { cls: "bg-ok-bg text-ok", Icon: CheckCircle2 },
  needs_attention: { cls: "bg-warn-bg text-warn", Icon: ShieldAlert },
  improving:       { cls: "bg-ok-bg text-ok", Icon: TrendingDown },   // damage going down
  stable:          { cls: "bg-info-bg text-info", Icon: Minus },
  worsening:       { cls: "bg-danger-bg text-danger", Icon: TrendingUp },
};

/** Icon + words + colour, never colour alone (NFR-9). */
export function PlantStatusBadge({ status, size = "sm" }: { status: PlantStatus; size?: "sm" | "lg" }) {
  const { t } = useI18n();
  const { cls, Icon } = STATUS[status] ?? { cls: "bg-gray-100 text-ink-soft", Icon: CircleHelp };
  return (
    <span className={clsx("chip", cls, size === "lg" && "text-sm px-3 py-1")}>
      <Icon size={size === "lg" ? 16 : 14} aria-hidden /> {t(`pstatus.${status}` as const)}
    </span>
  );
}

export function changeText(t: ReturnType<typeof useI18n>["t"], pts: number | null | undefined) {
  if (pts == null) return null;
  const r = Math.round(pts);   // whole points: the measurement isn't more precise than that
  return t("pstatus.change", { sign: r > 0 ? "+" : r < 0 ? "−" : "", pts: String(Math.abs(r)) });
}

export function PhotoCompare({ first, latest }: { first: ComparePhoto; latest: ComparePhoto }) {
  const { t, pick, lang } = useI18n();
  const [map, setMap] = useState(false);
  const canMap = !!(first.overlay && latest.overlay);
  const tile = (p: ComparePhoto, label: string) => (
    <figure className="space-y-1">
      <div className="aspect-square rounded-xl overflow-hidden bg-forest-50">
        {(map ? p.overlay : p.image) && <img src={(map ? p.overlay : p.image) ?? undefined} alt="" className="h-full w-full object-cover" />}
      </div>
      <figcaption className="text-xs">
        <span className="font-semibold">{label}</span> · {formatDate(p.captured_at, lang)}<br />
        <span className="text-ink-soft">{p.disease_id ? pick(getDisease(p.disease_id)?.names) : "—"}{p.severity_pct != null ? ` · ${p.severity_pct < 1 ? "<1" : Math.round(p.severity_pct)}%` : ""}</span>
      </figcaption>
    </figure>
  );
  return (
    <Card className="space-y-3">
      <div className="flex items-center justify-between">
        <h2 className="font-semibold">{t("compare.title")}</h2>
        {canMap && (
          <label className="flex items-center gap-2 text-sm min-h-[40px]">
            <input type="checkbox" className="h-5 w-5 accent-forest" checked={map} onChange={(e) => setMap(e.target.checked)} />
            {t("compare.show_map")}
          </label>
        )}
      </div>
      <div className="grid grid-cols-2 gap-3">{tile(first, t("compare.first"))}{tile(latest, t("compare.latest"))}</div>
      <p className="text-xs text-ink-faint">{t("trend.caveat")}</p>
    </Card>
  );
}

const CATS: TreatmentCategory[] = ["cultural", "biological", "organic", "chemical", "other"];
const isoIn = (days: number) => { const d = new Date(); d.setDate(d.getDate() + days); return d.toISOString().slice(0, 10); };

export function LogForm({ plantId, onSaved }: { plantId: string; onSaved: () => void }) {
  const { t } = useI18n();
  const [kind, setKind] = useState<"note" | "treatment">("note");
  const [cat, setCat] = useState<TreatmentCategory | null>(null);
  const [product, setProduct] = useState("");
  const [dose, setDose] = useState("");
  const [applied, setApplied] = useState(isoIn(0));
  const [note, setNote] = useState("");
  const [days, setDays] = useState<number | null>(7);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  const valid = kind === "note" ? !!note.trim() : !!cat && !!(product.trim() || note.trim());
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    if (!valid) return;
    setBusy(true); setErr(null);
    try {
      await api.addLog({ plant_id: plantId, kind, note: note.trim() || null, reassess_on: days == null ? null : isoIn(days),
        ...(kind === "treatment" ? { treatment_category: cat, product: product.trim() || null, dose: dose.trim() || null, applied_on: applied } : {}) });
      setNote(""); setProduct(""); setDose(""); setCat(null);
      onSaved();
    } catch { setErr(t("common.error")); } finally { setBusy(false); }
  };

  return (
    <Card>
      <form onSubmit={submit} className="space-y-3">
        <h2 className="font-semibold">{t("log.title")}</h2>
        <div className="grid grid-cols-2 gap-1 rounded-xl bg-forest-50 p-1" role="tablist">
          {(["note", "treatment"] as const).map((k) => (
            <button type="button" key={k} role="tab" aria-selected={kind === k} onClick={() => setKind(k)}
              className={clsx("min-h-[40px] rounded-lg text-sm font-semibold", kind === k ? "bg-white shadow text-forest" : "text-ink-soft")}>
              {t(k === "note" ? "log.kind_note" : "log.kind_treatment")}
            </button>
          ))}
        </div>
        {kind === "treatment" && (
          <>
            <fieldset>
              <legend className="label mb-1.5">{t("log.category")}</legend>
              <div className="flex flex-wrap gap-2">
                {CATS.map((c) => (
                  <button type="button" key={c} aria-pressed={cat === c} onClick={() => setCat(c)}
                    className={clsx("chip min-h-[40px] px-3 border", cat === c ? "bg-forest text-white border-forest" : "bg-white border-forest-100")}>
                    {t(`log.cat.${c}` as const)}
                  </button>
                ))}
              </div>
            </fieldset>
            <label className="block space-y-1.5"><span className="label">{t("log.product")}</span>
              <input className="input" value={product} onChange={(e) => setProduct(e.target.value)} placeholder={t("log.product_ph")} maxLength={120} /></label>
            <div className="grid grid-cols-2 gap-2">
              <label className="block space-y-1.5"><span className="label">{t("log.dose")}</span>
                <input className="input" value={dose} onChange={(e) => setDose(e.target.value)} maxLength={120} /></label>
              <label className="block space-y-1.5"><span className="label">{t("log.applied_on")}</span>
                <input className="input" type="date" value={applied} max={isoIn(0)} onChange={(e) => setApplied(e.target.value)} /></label>
            </div>
          </>
        )}
        <textarea className="input py-3 min-h-[72px]" value={note} onChange={(e) => setNote(e.target.value)} placeholder={t("plants.note_ph")} maxLength={500} aria-label={t("log.kind_note")} />
        <fieldset>
          <legend className="label mb-1.5 flex items-center gap-1"><AlarmClock size={14} aria-hidden />{t("log.check_again")}</legend>
          <div className="flex flex-wrap gap-2">
            {[3, 7, 14].map((n) => (
              <button type="button" key={n} aria-pressed={days === n} onClick={() => setDays(n)}
                className={clsx("chip min-h-[40px] px-3 border", days === n ? "bg-forest text-white border-forest" : "bg-white border-forest-100")}>
                {t("log.in_days", { n: String(n) })}
              </button>
            ))}
            <button type="button" aria-pressed={days === null} onClick={() => setDays(null)}
              className={clsx("chip min-h-[40px] px-3 border", days === null ? "bg-forest text-white border-forest" : "bg-white border-forest-100")}>
              {t("log.no_reminder")}
            </button>
          </div>
        </fieldset>
        {kind === "treatment" && cat === "chemical" && <p className="text-xs text-warn">{t("treat.disclaimer")}</p>}
        {err && <p className="text-sm text-danger">{err}</p>}
        <button className="btn-primary w-full" disabled={!valid || busy}>{t("common.save")}</button>
      </form>
    </Card>
  );
}

export function reminderWhen(t: ReturnType<typeof useI18n>["t"], r: Reminder) {
  if (r.overdue_days === 1) return t("reminders.overdue_one");
  if (r.overdue_days > 0) return t("reminders.overdue", { n: String(r.overdue_days) });
  if (r.overdue_days === 0) return t("reminders.today");
  if (r.overdue_days === -1) return t("reminders.tomorrow");
  return t("reminders.in", { n: String(-r.overdue_days) });
}

export function RemindersCard({ items, onChecked }: { items: Reminder[]; onChecked: () => void }) {
  const { t } = useI18n();
  if (!items.length) return null;
  return (
    <section className="space-y-2">
      <h2 className="section-title flex items-center gap-1"><AlarmClock size={14} aria-hidden />{t("reminders.title")}</h2>
      <ul className="card divide-y divide-forest-50">
        {items.map((r) => (
          <li key={r.log_id} className="flex items-center gap-3 p-3">
            <Link to={`/plants/${r.plant_id}`} className="flex-1 min-w-0 flex items-center gap-3">
              <span className="text-2xl" aria-hidden>{CROP_EMOJI[r.crop_id]}</span>
              <span className="min-w-0">
                <span className="block font-semibold truncate">{r.plant_label}</span>
                <span className={clsx("text-sm", r.overdue_days > 0 ? "text-danger font-semibold" : "text-ink-soft")}>{reminderWhen(t, r)}</span>
                {r.note && <span className="block text-xs text-ink-faint truncate">{r.note}</span>}
              </span>
            </Link>
            <button className="btn-secondary px-3 text-sm min-h-[40px]" onClick={async () => { await api.markChecked(r.plant_id, r.log_id); onChecked(); }}>
              <Leaf size={16} aria-hidden />{t("log.mark_checked")}
            </button>
          </li>
        ))}
      </ul>
    </section>
  );
}
