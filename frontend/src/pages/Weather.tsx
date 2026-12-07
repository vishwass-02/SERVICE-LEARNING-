import { useState } from "react";
import { CloudRain, Droplets, LocateFixed, Loader2, SprayCan, Sun, Thermometer, Umbrella, Wind } from "lucide-react";
import { dayLabel } from "@/components/Risk";
import { isNative, nativeLocation } from "@/lib/native";
import { useI18n } from "@/lib/i18n";
import { api, ApiError } from "@/services/api";
import type { WeatherSnapshot } from "@/services/types";
import { useAsync } from "@/hooks/useAsync";
import { Card, DemoChip, Notice, Page, PageHeader, Spinner } from "@/components/ui";

/** Asks for the farm location once (with consent), then shows weather for it. */
export function LocationPrompt({ onDone }: { onDone: () => void }) {
  const { t } = useI18n();
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const locate = async () => {
    if (isNative()) {
      setBusy(true); setErr(null);
      try { const { lat, lon } = await nativeLocation(); await api.setFarmLocation(lat, lon); onDone(); }
      catch { setErr(t("weather.location_denied")); }
      finally { setBusy(false); }
      return;
    }
    if (!("geolocation" in navigator)) { setErr(t("weather.location_denied")); return; }
    setBusy(true); setErr(null);
    navigator.geolocation.getCurrentPosition(
      async (pos) => {
        try { await api.setFarmLocation(pos.coords.latitude, pos.coords.longitude); onDone(); }
        catch { setErr(t("common.error")); }
        finally { setBusy(false); }
      },
      () => { setErr(t("weather.location_denied")); setBusy(false); },
      { enableHighAccuracy: false, timeout: 15000, maximumAge: 600000 },
    );
  };
  return (
    <Card className="space-y-3 text-center">
      <LocateFixed size={36} className="mx-auto text-forest" aria-hidden />
      <p>{t("weather.need_location")}</p>
      <button className="btn-primary w-full" onClick={() => void locate()} disabled={busy}>
        {busy ? <Loader2 className="animate-spin" size={20} aria-hidden /> : <LocateFixed size={20} aria-hidden />}{t("weather.use_location")}
      </button>
      <p className="text-xs text-ink-faint">{t("weather.location_privacy")}</p>
      {err && <Notice tone="danger">{err}</Notice>}
    </Card>
  );
}

export default function Weather() {
  const { t, lang } = useI18n();
  const { data: w, loading, error, reload } = useAsync(() => api.getWeather());
  const needLocation = error instanceof ApiError && error.code === "FARM_LOCATION_MISSING";

  return (
    <>
      <PageHeader title={t("weather.title")} back action={w?.is_demo ? <span className="pr-3"><DemoChip /></span> : undefined} />
      <Page>
        {loading ? <Spinner /> : needLocation ? <LocationPrompt onDone={reload} /> : error || !w ? (
          <Notice tone="warn">{t("weather.unavailable")} <button className="underline font-semibold" onClick={reload}>{t("common.retry")}</button></Notice>
        ) : (
          <>
            <Notice tone={w.is_demo ? "demo" : "info"}>{w.is_demo ? t("weather.demo_note") : t("weather.live_note")}</Notice>
            <div className="grid grid-cols-2 gap-3">
              {[
                { Icon: Thermometer, label: t("weather.temp"), value: `${Math.round(w.temperature_c)}°C`, cls: "text-danger" },
                { Icon: Droplets, label: t("weather.humidity"), value: `${Math.round(w.humidity_pct)}%`, cls: "text-info" },
                { Icon: Umbrella, label: t("weather.rain"), value: `${w.rainfall_mm_24h} mm`, cls: "text-info" },
                { Icon: Wind, label: t("weather.wind"), value: `${Math.round(w.wind_kmh)} km/h`, cls: "text-ink-soft" },
              ].map(({ Icon, label, value, cls }) => (
                <Card key={label} className="space-y-1">
                  <Icon size={20} className={cls} aria-hidden />
                  <p className="text-sm text-ink-soft">{label}</p>
                  <p className="text-2xl font-bold">{value}</p>
                </Card>
              ))}
            </div>
            <p className="text-xs text-ink-faint">{t("weather.estimate_note")} · {w.source === "WEATHER_API" ? "Open-Meteo" : w.source}</p>
            <SprayWindows w={w} />
            <section className="space-y-2">
              <h2 className="section-title">{t("weather.next_days")}</h2>
              <ul className="card divide-y divide-forest-50">
                {w.days.map((d, i) => {
                  const rainy = d.rain_mm >= 1 || (d.rain_prob_max ?? 0) >= 50;
                  return (
                    <li key={d.date} className="flex items-center gap-3 px-4 py-3">
                      <span className="w-[4.5rem] shrink-0 font-medium">{i === 0 ? t("weather.today") : dayLabel(d.date, lang, { weekday: "short", day: "numeric" })}</span>
                      {rainy ? <CloudRain size={20} className="text-info shrink-0" aria-hidden /> : <Sun size={20} className="text-warn shrink-0" aria-hidden />}
                      <span className="tabular-nums flex-1 whitespace-nowrap">{d.tmin}°/{d.tmax}°</span>
                      <span className="text-right text-sm leading-tight">
                        <span className="block tabular-nums text-info whitespace-nowrap">{d.rain_mm} mm</span>
                        {d.rain_prob_max != null && <span className="block text-xs text-ink-faint whitespace-nowrap">{t("weather.chance", { p: String(d.rain_prob_max) })}</span>}
                      </span>
                      <span className="w-14 text-right text-sm leading-tight">
                        <span className="block tabular-nums text-ink-soft">{d.rh_mean}%</span>
                        <span className="block text-xs text-ink-faint whitespace-nowrap">{t("weather.wet_hours", { n: String(d.wet_hours) })}</span>
                      </span>
                    </li>
                  );
                })}
              </ul>
            </section>
          </>
        )}
      </Page>
    </>
  );
}

function SprayWindows({ w }: { w: WeatherSnapshot }) {
  const { t, lang } = useI18n();
  const today = w.days[0]?.date;
  const byDay = new Map<string, WeatherSnapshot["spray_windows"]>();
  for (const s of w.spray_windows ?? []) byDay.set(s.date, [...(byDay.get(s.date) ?? []), s]);
  const name = (d: string, i: number) => d === today ? t("weather.today") : i === 1 && w.days[1]?.date === d ? t("weather.tomorrow") : dayLabel(d, lang, { weekday: "long" });
  return (
    <Card className="space-y-2">
      <h2 className="font-semibold flex items-center gap-2"><SprayCan size={18} className="text-forest" aria-hidden />{t("weather.spray_title")}</h2>
      {!byDay.size ? <p className="text-sm text-ink-soft">{t("weather.spray_none")}</p> : (
        <ul className="space-y-1.5">
          {[...byDay.entries()].map(([d, ws]) => (
            <li key={d} className="flex items-baseline gap-3">
              <span className="w-24 shrink-0 font-medium">{name(d, w.days.findIndex((x) => x.date === d))}</span>
              <span className="flex flex-wrap gap-1.5">
                {ws.map((s) => <span key={s.start} className="chip bg-forest-50 text-forest tabular-nums">{s.start}–{s.end}</span>)}
              </span>
            </li>
          ))}
        </ul>
      )}
      <p className="text-xs text-ink-faint">{t("weather.spray_rule")}</p>
    </Card>
  );
}
