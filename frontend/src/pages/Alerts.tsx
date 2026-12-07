import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { BellRing, Bug, ChevronRight, ShieldAlert } from "lucide-react";
import clsx from "clsx";
import { useI18n } from "@/lib/i18n";
import { CROP_EMOJI, crops, getCrop, getDisease } from "@/lib/kb";
import { api, ApiError, IS_DEMO } from "@/services/api";
import { LocationPrompt } from "./Weather";
import { useAsync } from "@/hooks/useAsync";
import { Card, EmptyState, Notice, Page, PageHeader, SourceList, Spinner } from "@/components/ui";
import { dayLabel, OutlookStrip, RiskBadge, whyText } from "@/components/Risk";
import type { Alert, RiskItem } from "@/services/types";
import type { CropId } from "@/lib/kb";

export default function Alerts() {
  const { t, pick, lang } = useI18n();
  const risk = useAsync(() => api.getRisk(crops.map((c) => c.id)));
  const alerts = useAsync(() => api.listAlerts(), [risk.data]);     // risk evaluation raises alerts; read them after
  const [crop, setCrop] = useState<CropId | "all">("all");
  const needLocation = risk.error instanceof ApiError && risk.error.code === "FARM_LOCATION_MISSING";
  const r = risk.data && !Array.isArray(risk.data) ? risk.data : null;

  const cropIds = useMemo(() => [...new Set((r?.items ?? []).map((i) => i.crop_id as CropId))], [r]);
  const items = (r?.items ?? []).filter((i) => crop === "all" || i.crop_id === crop);
  const notes = (r?.notes ?? []).filter((n) => crop === "all" || n.crop_id === crop);
  const activeAlerts = (alerts.data ?? []).filter((a) => a.active && (crop === "all" || a.crop_id === crop));

  const fmtTime = (iso: string) => new Date(`${iso.slice(0, 16)}:00Z`).toLocaleString(lang === "kn" ? "kn-IN" : lang === "hi" ? "hi-IN" : "en-IN",
    { timeZone: "UTC", day: "numeric", month: "short", hour: "numeric", minute: "2-digit" });

  return (
    <>
      <PageHeader title={t("alerts.title")} back />
      <Page>
        <Notice tone={IS_DEMO ? "demo" : "info"}>{IS_DEMO ? t("alerts.illustrative") : t("alerts.rule_note")}</Notice>
        {risk.loading && !r ? <Spinner /> : needLocation ? <LocationPrompt onDone={risk.reload} />
          : risk.error || !r ? <Notice tone="warn">{t("weather.unavailable")} <button className="underline font-semibold" onClick={risk.reload}>{t("common.retry")}</button></Notice>
          : (
          <>
            {r.data_through && (
              <p className="text-xs text-ink-faint">
                {t("alerts.updated", { time: fmtTime(r.observed_through), date: dayLabel(r.data_through.slice(0, 10), lang, { day: "numeric", month: "short" }) })}
              </p>
            )}

            {cropIds.length > 1 && (
              <div className="flex gap-2 overflow-x-auto -mx-4 px-4 pb-1" role="tablist" aria-label={t("plants.crop")}>
                {(["all", ...cropIds] as const).map((c) => (
                  <button key={c} role="tab" aria-selected={crop === c} onClick={() => setCrop(c)}
                    className={clsx("chip min-h-[40px] px-3 border shrink-0", crop === c ? "bg-forest text-white border-forest" : "bg-white border-forest-100")}>
                    {c === "all" ? t("alerts.all_crops") : <>{CROP_EMOJI[c]} {pick(getCrop(c)?.names)}</>}
                  </button>
                ))}
              </div>
            )}

            {!!activeAlerts.length && (
              <section className="space-y-2">
                <h2 className="section-title flex items-center gap-1"><BellRing size={14} aria-hidden />{t("alerts.new")}</h2>
                {activeAlerts.map((a) => <AlertCard key={a.id} a={a} onRead={alerts.reload} />)}
              </section>
            )}

            {!items.length && !notes.length ? <EmptyState icon={<ShieldAlert size={40} />} text={t("alerts.empty")} /> : (
              <ul className="space-y-3">
                {items.map((it) => <li key={it.disease_id}><RiskCard it={it} /></li>)}
                {notes.map((n) => (
                  <li key={n.disease_id}>
                    <Card className="space-y-1">
                      <p className="flex items-center gap-2 font-semibold"><span aria-hidden>{CROP_EMOJI[n.crop_id as CropId]}</span>{pick(getDisease(n.disease_id)?.names)}</p>
                      <p className="text-sm flex items-center gap-1.5 text-ink-soft"><Bug size={14} aria-hidden />{t("alerts.vector_title")}</p>
                      <p className="text-sm">{t("alerts.vector_note")}</p>
                    </Card>
                  </li>
                ))}
              </ul>
            )}
          </>
        )}
      </Page>
    </>
  );
}

function AlertCard({ a, onRead }: { a: Alert; onRead: () => void }) {
  const { t, pick, lang } = useI18n();
  const d = getDisease(a.disease_id);
  const unread = !a.read_at;
  return (
    <Card className={clsx("space-y-2", unread ? "border-2 border-danger" : "opacity-80")}>
      <div className="flex items-start gap-3">
        <span className="text-2xl" aria-hidden>{CROP_EMOJI[a.crop_id]}</span>
        <div className="flex-1 min-w-0">
          <p className="font-semibold">{pick(d?.names)}</p>
          <p className={clsx("text-sm font-semibold", a.reason.kind === "now" ? "text-danger" : "text-warn")}>
            {a.reason.kind === "now" ? t("alerts.kind_now")
              : t("alerts.kind_forecast", { date: dayLabel(a.reason.expected_on!, lang, { weekday: "long", day: "numeric", month: "short" }) })}
          </p>
          {whyText(t, a.reason, lang).map((s) => <p key={s} className="text-sm text-ink-soft">{s}</p>)}
        </div>
        <RiskBadge level="high" />
      </div>
      <div className="flex gap-2">
        <Link to={`/treatment/${a.disease_id}`} className="btn-primary flex-1 min-h-[44px]">{t("alerts.what_to_do")}</Link>
        {unread && <button className="btn-secondary min-h-[44px] px-4" onClick={async () => { await api.markAlertRead(a.id); onRead(); }}>{t("alerts.got_it")}</button>}
      </div>
    </Card>
  );
}

function RiskCard({ it }: { it: RiskItem }) {
  const { t, pick, lang } = useI18n();
  const d = getDisease(it.disease_id);
  const showPeak = it.peak_level !== it.level && it.outlook.length;
  const peakDay = it.outlook.find((o) => o.level === it.peak_level)?.date;
  return (
    <Card className="space-y-3">
      <div className="flex items-start gap-3">
        <span className="text-2xl" aria-hidden>{CROP_EMOJI[it.crop_id as CropId]}</span>
        <div className="flex-1 min-w-0">
          <Link to={`/library/${it.disease_id}`} className="font-semibold underline-offset-2 hover:underline flex items-center gap-0.5">
            {pick(d?.names)}<ChevronRight size={16} className="text-ink-faint" aria-hidden />
          </Link>
          {showPeak && peakDay ? (
            <p className="text-sm text-ink-soft">{t("alerts.peak", { level: t(`level.${it.peak_level}` as const), date: dayLabel(peakDay, lang, { weekday: "long" }) })}</p>
          ) : null}
        </div>
        <RiskBadge level={it.level} />
      </div>
      {whyText(t, it, lang).map((s) => <p key={s} className="text-sm">{s}</p>)}
      {!!it.outlook.length && (
        <div className="space-y-1">
          <p className="text-xs font-semibold text-ink-faint">{t("alerts.next7")}</p>
          <OutlookStrip days={it.outlook} />
        </div>
      )}
      <details className="text-sm group">
        <summary className="cursor-pointer text-forest font-semibold min-h-[36px] flex items-center">{t("alerts.how")}</summary>
        <div className="space-y-2 pt-1">
          <p className="font-medium">{t(`model.${it.model}` as "model.generic")}</p>
          {it.provisional && <p className="text-warn"><span className="chip bg-warn-bg text-warn mr-1">{t("alerts.provisional")}</span>{t("alerts.provisional_note")}</p>}
          {it.model === "tomcast" && <p className="text-ink-soft">{t("alerts.spray_reset_hint")}</p>}
          <SourceList ids={it.sources} />
        </div>
      </details>
    </Card>
  );
}
