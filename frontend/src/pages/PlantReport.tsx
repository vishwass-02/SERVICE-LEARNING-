import { useMemo } from "react";
import { Link, useParams } from "react-router-dom";
import { ArrowLeft, Printer } from "lucide-react";
import { useI18n } from "@/lib/i18n";
import { getCrop, getDisease } from "@/lib/kb";
import { api } from "@/services/api";
import { useAsync } from "@/hooks/useAsync";
import { Spinner, formatDate } from "@/components/ui";
import SeverityTrend from "@/components/SeverityTrend";
import { changeText, PlantStatusBadge } from "@/components/Monitoring";

/** Printable one-plant health report. Rendered outside the app shell so print output has no nav chrome. */
export default function PlantReport() {
  const { id = "" } = useParams();
  const { t, pick, lang } = useI18n();
  const summary = useAsync(() => api.getPlantSummary(id), [id]);
  const logs = useAsync(() => api.listLogs(id), [id]);
  const notes = useMemo(() => (logs.data ?? []).filter((l) => l.kind === "note" && l.note), [logs.data]);

  if (!summary.data) return summary.loading ? <Spinner /> : <p className="p-6">{t("plants.not_found")}</p>;
  const s = summary.data, p = s.plant;
  const pct = (v: number | null) => (v == null ? "—" : `${v < 1 ? "<1" : Math.round(v)}%`);

  return (
    <div className="report mx-auto max-w-[780px] bg-white p-6 sm:p-10 text-ink space-y-6">
      <div className="no-print flex items-center justify-between gap-2">
        <Link to={`/plants/${p.id}`} className="btn-ghost px-3"><ArrowLeft size={18} aria-hidden />{p.label}</Link>
        <button className="btn-primary" onClick={() => window.print()}><Printer size={18} aria-hidden />{t("report.print")}</button>
      </div>

      <header className="border-b border-forest-100 pb-4">
        <p className="text-xs uppercase tracking-wide text-ink-faint">{t("app.name")} · {t("report.title")}</p>
        <h1 className="text-2xl font-bold">{p.label}</h1>
        <p className="text-sm text-ink-soft">
          {pick(getCrop(p.crop_id)?.names)}
          {p.planted_on && ` · ${t("plants.planted_on")}: ${formatDate(p.planted_on, lang)}`}
          {` · ${t("report.generated", { date: formatDate(new Date().toISOString(), lang) })}`}
        </p>
      </header>

      <section className="flex flex-wrap items-center gap-3">
        <span className="font-semibold">{t("report.status")}:</span>
        <PlantStatusBadge status={s.status} size="lg" />
        {changeText(t, s.change_pts) && <span className="text-sm text-ink-soft">{changeText(t, s.change_pts)}</span>}
        {s.next_check_on && <span className="text-sm text-ink-soft">· {t("plants.next_check", { date: formatDate(s.next_check_on, lang) })}</span>}
      </section>

      <section className="avoid-break space-y-2">
        <h2 className="text-lg font-semibold">{t("trend.title")}</h2>
        <SeverityTrend points={s.trend} interactive={false} />
      </section>

      {s.first_scan && s.latest_scan && (
        <section className="avoid-break grid grid-cols-2 gap-4">
          {[[s.first_scan, t("compare.first")], [s.latest_scan, t("compare.latest")]].map(([ph, label]) => {
            const c = ph as typeof s.first_scan & object;
            return (
              <figure key={label as string} className="space-y-1">
                {c.image && <img src={c.image} alt="" className="w-full aspect-square object-cover rounded-lg" />}
                <figcaption className="text-xs"><b>{label as string}</b> · {formatDate(c.captured_at, lang)} · {c.disease_id ? pick(getDisease(c.disease_id)?.names) : "—"} · {pct(c.severity_pct)}</figcaption>
              </figure>
            );
          })}
        </section>
      )}

      <section className="avoid-break space-y-2">
        <h2 className="text-lg font-semibold">{t("report.scans")}</h2>
        {!s.trend.length ? <p className="text-sm text-ink-soft">{t("report.none")}</p> : (
          <table className="w-full text-sm border-collapse">
            <thead><tr className="text-left border-b border-forest-100"><th className="py-1">{t("trend.date")}</th><th>{t("trend.result")}</th><th className="text-right">{t("trend.damage")}</th></tr></thead>
            <tbody>{s.trend.map((r) => (
              <tr key={r.scan_id} className="border-b border-forest-50">
                <td className="py-1">{formatDate(r.captured_at, lang)}</td>
                <td>{r.disease_id ? pick(getDisease(r.disease_id)?.names) : t("status.uncertain")}</td>
                <td className="text-right tabular-nums">{pct(r.severity_pct)}</td>
              </tr>))}
            </tbody>
          </table>
        )}
      </section>

      <section className="avoid-break space-y-2">
        <h2 className="text-lg font-semibold">{t("plants.treatments")}</h2>
        {!s.treatments.length ? <p className="text-sm text-ink-soft">{t("report.none")}</p> : (
          <table className="w-full text-sm border-collapse">
            <thead><tr className="text-left border-b border-forest-100"><th className="py-1">{t("log.applied_on")}</th><th>{t("log.category")}</th><th>{t("log.product")}</th><th>{t("log.dose")}</th></tr></thead>
            <tbody>{s.treatments.map((l) => (
              <tr key={l.id} className="border-b border-forest-50 align-top">
                <td className="py-1">{formatDate(l.applied_on ?? l.created_at, lang)}</td>
                <td>{t(`log.cat.${l.treatment_category ?? "other"}` as const)}</td>
                <td>{l.product}{l.note ? <span className="block text-ink-soft">{l.note}</span> : null}</td>
                <td>{l.dose ?? "—"}</td>
              </tr>))}
            </tbody>
          </table>
        )}
      </section>

      {!!notes.length && (
        <section className="avoid-break space-y-2">
          <h2 className="text-lg font-semibold">{t("report.notes")}</h2>
          <ul className="text-sm space-y-1">{notes.map((n) => <li key={n.id}><span className="text-ink-faint">{formatDate(n.created_at, lang)}</span> — {n.note}</li>)}</ul>
        </section>
      )}

      <footer className="border-t border-forest-100 pt-3 text-xs text-ink-faint">{t("report.disclaimer")}</footer>
    </div>
  );
}
