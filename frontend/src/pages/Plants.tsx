import { Link } from "react-router-dom";
import { AlarmClock, ChevronRight, Plus, Printer, Sprout } from "lucide-react";
import { useI18n } from "@/lib/i18n";
import { CROP_EMOJI, getCrop, getDisease } from "@/lib/kb";
import { api } from "@/services/api";
import { useAsync } from "@/hooks/useAsync";
import { EmptyState, Page, PageHeader, Spinner, formatDate } from "@/components/ui";
import { PlantStatusBadge } from "@/components/Monitoring";

export default function Plants() {
  const { t, pick, lang } = useI18n();
  const { data, loading } = useAsync(() => api.listPlants());
  const add = <Link to="/plants/new" className="btn-primary"><Plus size={20} aria-hidden />{t("plants.add")}</Link>;
  const today = new Date().toISOString().slice(0, 10);

  return (
    <>
      <PageHeader title={t("plants.title")} action={data?.length ? <Link to="/plants/new" className="btn-ghost min-w-touch px-3" aria-label={t("plants.add")}><Plus aria-hidden /></Link> : undefined} />
      <Page>
        {loading ? <Spinner /> : !data?.length ? (
          <EmptyState icon={<Sprout size={40} />} text={t("plants.empty")} action={add} />
        ) : (
          <>
            <ul className="card divide-y divide-forest-50">
              {data.map((p) => (
                <li key={p.id}>
                  <Link to={`/plants/${p.id}`} className="flex items-center gap-3 p-4 active:bg-forest-50">
                    <span className="h-12 w-12 rounded-xl bg-forest-50 grid place-items-center text-2xl shrink-0" aria-hidden>{CROP_EMOJI[p.crop_id]}</span>
                    <span className="flex-1 min-w-0 space-y-1">
                      <span className="block font-semibold truncate">{p.label}</span>
                      <span className="block text-sm text-ink-faint truncate">
                        {pick(getCrop(p.crop_id)?.names)}
                        {p.last_scan_at ? ` · ${t("plants.last_scan", { date: formatDate(p.last_scan_at, lang) })}` : ""}
                      </span>
                      <span className="flex flex-wrap items-center gap-1.5">
                        {p.status && <PlantStatusBadge status={p.status} />}
                        {p.last_disease_id && p.status !== "healthy" && !getDisease(p.last_disease_id)?.is_healthy && (
                          <span className="text-xs text-ink-soft">{pick(getDisease(p.last_disease_id)?.names)}
                            {p.last_severity_pct != null ? ` · ${p.last_severity_pct < 1 ? "<1" : Math.round(p.last_severity_pct)}%` : ""}</span>
                        )}
                      </span>
                      {p.next_check_on && (
                        <span className={`flex items-center gap-1 text-xs ${p.next_check_on <= today ? "text-danger font-semibold" : "text-ink-soft"}`}>
                          <AlarmClock size={12} aria-hidden />{t("plants.next_check", { date: formatDate(p.next_check_on, lang) })}
                        </span>
                      )}
                    </span>
                    <ChevronRight className="text-ink-faint shrink-0" aria-hidden />
                  </Link>
                </li>
              ))}
            </ul>
            <Link to="/plants/qr-sheet" className="btn-secondary w-full"><Printer size={18} aria-hidden />{t("plants.qr_sheet")}</Link>
          </>
        )}
      </Page>
    </>
  );
}
