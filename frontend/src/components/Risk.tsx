import clsx from "clsx";
import { AlertTriangle, Circle, ShieldAlert, ShieldCheck, TrendingUp } from "lucide-react";
import { useI18n } from "@/lib/i18n";
import type { OutlookDay, RiskItem, RiskLevel } from "@/services/types";

const STYLE: Record<RiskLevel, { cls: string; Icon: typeof ShieldAlert }> = {
  high: { cls: "bg-danger-bg text-danger", Icon: ShieldAlert },
  elevated: { cls: "bg-warn-bg text-warn", Icon: TrendingUp },
  low: { cls: "bg-ok-bg text-ok", Icon: ShieldCheck },
};

/** Icon + words + colour (never colour alone). */
export function RiskBadge({ level }: { level: RiskLevel }) {
  const { t } = useI18n();
  const { cls, Icon } = STYLE[level];
  return <span className={clsx("chip whitespace-nowrap", cls)}><Icon size={14} aria-hidden />{t(`level.${level}` as const)}</span>;
}

export const localeOf = (lang: string) => (lang === "kn" ? "kn-IN" : lang === "hi" ? "hi-IN" : "en-IN");
export const dayLabel = (iso: string, lang: string, opts: Intl.DateTimeFormatOptions = { weekday: "short" }) =>
  new Date(`${iso}T12:00:00Z`).toLocaleDateString(localeOf(lang), { ...opts, timeZone: "UTC" });

/** Seven day cells; the marker's shape carries the level (○ low, ↗ rising, ▲ high) as well as its colour. */
export function OutlookStrip({ days }: { days: OutlookDay[] }) {
  const { t, lang } = useI18n();
  const Mark = { low: Circle, elevated: TrendingUp, high: AlertTriangle } as const;
  const tone = { low: "text-forest-300", elevated: "text-warn", high: "text-danger" } as const;
  return (
    <ol className="grid grid-cols-7 gap-1" aria-label={t("alerts.next7")}>
      {days.map((d, i) => {
        const M = Mark[d.level];
        const name = i === 0 ? t("weather.today") : dayLabel(d.date, lang);
        return (
          <li key={d.date} className={clsx("flex flex-col items-center gap-1 rounded-lg py-1.5", d.level === "high" ? "bg-danger-bg" : d.level === "elevated" ? "bg-warn-bg" : "bg-forest-50/60")}>
            <span className="text-[11px] leading-none text-ink-soft truncate max-w-full px-0.5">{name}</span>
            <M size={16} className={tone[d.level]} strokeWidth={d.level === "low" ? 2 : 2.5} aria-hidden />
            <span className="sr-only">{t(`level.${d.level}` as const)}</span>
          </li>
        );
      })}
    </ol>
  );
}

/** One plain-language sentence for the numbers behind a level. */
export function whyText(t: ReturnType<typeof useI18n>["t"], r: Pick<RiskItem, "model" | "metrics" | "thresholds">, lang: string): string[] {
  const m = r.metrics as Record<string, number & string & boolean>, th = r.thresholds;
  const s = (v: unknown) => String(v ?? "—");
  switch (r.model) {
    case "jhulsacast":
      return [t("why.jhulsacast", { humid: s(m.humid_hours), humid_t: s(th.humid_hours), mild: s(m.mild_hours), mild_t: s(th.mild_hours) })];
    case "tomcast": {
      const out = [t("why.tomcast", { dsv: s(m.dsv_total), since: dayLabel(String(m.since), lang, { day: "numeric", month: "short" }), t: s(th.dsv_total) })];
      if (m.reset_by_spray) out.push(t("why.tomcast_reset"));
      return out;
    }
    case "blast_night":
      return [t("why.blast_night", { n: s(m.favourable_nights), m: s(m.nights), t: s(th.favourable_nights) })];
    default: {
      const out = [t("why.generic", { n: s(m.favourable_days), t: s(th.favourable_days) })];
      if (m.storm) out.push(t("why.storm"));
      return out;
    }
  }
}
