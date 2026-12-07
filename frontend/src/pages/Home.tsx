import { Link } from "react-router-dom";
import { AlertTriangle, Camera, ChevronDown, ChevronRight, CloudRain, MapPin, Sprout } from "lucide-react";
import clsx from "clsx";
import { useI18n, type Lang } from "@/lib/i18n";
import { crops, getCrop, getDisease } from "@/lib/kb";
import { placeName } from "@/lib/districts";
import { api } from "@/services/api";
import { useAsync } from "@/hooks/useAsync";
import { EmptyState, Page, deviceView, scanStatus, type HealthStatus } from "@/components/ui";
import { useOnSynced } from "@/hooks/useOnSynced";
import { RemindersCard } from "@/components/Monitoring";
import { VoiceNavButton } from "@/components/Voice";
import TomatoArt from "@/components/TomatoArt";
import PhoneLinkCard from "@/components/PhoneLink";
import type { Scan } from "@/services/types";

const LANGS: [Lang, string][] = [["kn", "ಕನ್ನಡ"], ["hi", "हिन्दी"], ["en", "English"]];

export default function Home() {
  const { t, pick, lang, setLang } = useI18n();
  const scans = useAsync(() => api.listScans());
  const reminders = useAsync(() => api.listReminders(1));
  const farm = useAsync(() => api.getFarmLocation());
  useOnSynced(scans.reload);
  const weather = useAsync(() => api.getWeather());
  const risk = useAsync(() => api.getRisk(crops.map((c) => c.id)));
  const alerts = useAsync(() => api.listAlerts(true), [risk.data]);
  const report = risk.data && !Array.isArray(risk.data) ? risk.data : null;
  const top = report?.items[0];
  const unread = alerts.data?.length ?? 0;
  const raised = top && top.level !== "low";

  return (
    <>
      <header className="px-4 pt-safe">
        <div className="max-w-xl mx-auto pt-5">
          <div className="flex items-center gap-2">
            <Sprout size={32} strokeWidth={2.4} className="text-forest shrink-0" aria-hidden />
            <h1 className="text-[26px] font-extrabold tracking-tight text-ink">{t("app.name")}</h1>
            <label className="relative ml-auto">
              <span className="sr-only">{t("settings.language")}</span>
              <select value={lang} onChange={(e) => setLang(e.target.value as Lang)}
                className="appearance-none h-10 pl-4 pr-9 rounded-xl border-2 border-forest/80 bg-transparent font-semibold text-ink focus:outline-none focus-visible:ring-2 focus-visible:ring-leaf">
                {LANGS.map(([l, name]) => <option key={l} value={l}>{name}</option>)}
              </select>
              <ChevronDown size={18} className="pointer-events-none absolute right-3 top-1/2 -translate-y-1/2 text-ink" aria-hidden />
            </label>
          </div>
          <p className="mt-1.5 flex items-center gap-1.5 text-ink font-semibold">
            <MapPin size={20} className="text-forest shrink-0" aria-hidden />
            {farm.data ? <span title={t("home.place_approx")}>{placeName(farm.data.lat, farm.data.lon)}</span>
              : <Link to="/weather" className="underline underline-offset-2">{t("home.set_location")}</Link>}
          </p>
        </div>
      </header>

      <Page className="pt-3">
        {/* hero */}
        <section className="relative overflow-hidden rounded-[28px] bg-forest text-white shadow-md min-h-[232px]" aria-labelledby="hero-title">
          <TomatoArt className="absolute inset-y-0 right-0 h-full w-[62%]" />
          {/* blend the picture's left edge into the card colour */}
          <div className="absolute inset-y-0 left-[38%] w-[30%] bg-gradient-to-r from-forest via-forest/60 to-transparent" aria-hidden />
          <div className="relative z-10 p-5 pr-0 max-w-[16.5rem] space-y-3">
            <h2 id="hero-title" className="text-[34px] leading-[1.05] font-extrabold tracking-tight [text-wrap:balance]">{t("home.hero_title")}</h2>
            <Link to="/scan" className="pill-btn w-full bg-paper text-forest shadow-sm">
              <Camera size={24} strokeWidth={2.4} aria-hidden />{t("home.scan_cta")}
            </Link>
            <VoiceNavButton variant="hero" />
          </div>
        </section>

        <PhoneLinkCard />

        {/* weather + risk */}
        <div className="grid grid-cols-2 gap-3">
          <Link to="/weather" className="rounded-2xl bg-tile p-3.5 flex items-center gap-3 active:opacity-90 min-w-0">
            <CloudRain size={34} className="text-forest shrink-0" aria-hidden />
            <span className="w-px self-stretch bg-forest/15" aria-hidden />
            <span className="min-w-0">
              <span className="block text-sm font-medium text-ink-soft">{t("home.weather")}</span>
              <span className="block text-[26px] leading-tight font-extrabold text-ink tabular-nums">
                {weather.data ? `${Math.round(weather.data.temperature_c)}°C` : "—"}
              </span>
              <span className="block text-sm text-ink-soft truncate">
                {weather.data ? (weather.data.is_demo ? t("common.demo") : `${weather.data.humidity_pct}% · ${weather.data.rainfall_mm_24h} mm`) : ""}
              </span>
            </span>
          </Link>
          <Link to="/alerts" className={clsx("relative rounded-2xl p-3.5 flex items-center gap-3 active:opacity-90 min-w-0", raised ? "bg-[#FDF0DA]" : "bg-ok-bg")}>
            <AlertTriangle size={34} className={clsx("shrink-0", raised ? "text-[#D97706]" : "text-ok")} aria-hidden />
            <span className={clsx("w-px self-stretch", raised ? "bg-[#D97706]/25" : "bg-ok/20")} aria-hidden />
            <span className="min-w-0">
              <span className="block text-sm font-medium text-ink-soft">{t("home.risk_alert")}</span>
              {raised ? (
                <>
                  <span className="block text-lg leading-tight font-extrabold text-ink">{pick(getDisease(top.disease_id)?.names)}</span>
                  <span className="block text-sm text-ink-soft truncate" title={t(`level.${top.level}` as const)}>{pick(getCrop(top.crop_id as never)?.names)}</span>
                </>
              ) : <span className="block text-lg leading-tight font-extrabold text-ok">{top ? t("home.risk_none") : "—"}</span>}
            </span>
            {unread > 0 && <span className="absolute -top-1.5 -right-1.5 chip bg-danger text-white shadow">{t("home.alerts_new", { n: String(unread) })}</span>}
          </Link>
        </div>

        {reminders.data && <RemindersCard items={reminders.data} onChecked={() => reminders.reload()} />}

        <section className="space-y-2.5">
          <div className="flex items-baseline justify-between">
            <h2 className="text-xl font-extrabold text-ink">{t("home.recent_scans")}</h2>
            {!!scans.data?.length && <Link to="/history" className="text-sm font-semibold text-forest py-2">{t("common.see_all")}</Link>}
          </div>
          {scans.data && scans.data.length === 0 ? (
            <EmptyState icon={<Camera size={36} />} text={t("home.no_scans")} />
          ) : (
            <ul className="space-y-2.5">
              {scans.data?.slice(0, 3).map((s) => <li key={s.id}><ScanCard scan={s} /></li>)}
            </ul>
          )}
        </section>
      </Page>
    </>
  );
}

const PILL: Record<HealthStatus, string> = {
  attention: "bg-[#FDE9C4] text-[#7C4A03]",
  healthy: "bg-ok-bg text-ok",
  uncertain: "bg-info-bg text-info",
  pending: "bg-gray-100 text-ink-soft",
};

function ScanCard({ scan }: { scan: Scan }) {
  const { t, pick } = useI18n();
  const status = scanStatus(scan);
  const s = deviceView(scan);
  const disease = s.top_disease_id && status === "attention" ? pick(getDisease(s.top_disease_id)?.names) : null;
  return (
    <Link to={`/result/${scan.id}`} className="card flex items-center gap-4 p-2.5 pr-4 active:bg-forest-50">
      <img src={s.thumb ?? undefined} alt="" className="h-[72px] w-[100px] rounded-xl object-cover bg-forest-50 shrink-0" />
      <span className="flex-1 min-w-0 space-y-1">
        <span className="block text-lg font-bold text-ink truncate">{pick(getCrop(s.crop_id)?.names)}</span>
        <span className={clsx("inline-block rounded-lg px-2.5 py-0.5 text-sm font-semibold", PILL[status])}>{t(`status.${status}` as const)}</span>
        {disease && <span className="block text-xs text-ink-soft truncate">{disease}</span>}
      </span>
      <ChevronRight size={22} className="text-ink shrink-0" aria-hidden />
    </Link>
  );
}
