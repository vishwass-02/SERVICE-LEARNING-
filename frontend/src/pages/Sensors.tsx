import { Cpu, Droplets, Sprout, Thermometer, CloudDrizzle } from "lucide-react";
import { useI18n } from "@/lib/i18n";
import { api, IS_DEMO } from "@/services/api";
import { useAsync } from "@/hooks/useAsync";
import { Card, EmptyState, Notice, Page, PageHeader, Spinner, formatDateTime } from "@/components/ui";

export default function Sensors() {
  const { t, lang } = useI18n();
  const { data, loading } = useAsync(() => api.getSensors());

  return (
    <>
      <PageHeader title={t("sensors.title")} back />
      <Page>
        {IS_DEMO && <Notice tone="demo">{t("sensors.simulated_note")}</Notice>}
        {loading ? <Spinner /> : !data?.length ? <EmptyState icon={<Cpu size={40} />} text={t("sensors.none")} /> : data.map((d) => (
          <Card key={d.id} className="space-y-3">
            <div className="flex items-center justify-between">
              <p className="font-mono font-semibold">{d.id}</p>
              {/* Every reading shows its source (FR-31). */}
              <span className="chip bg-amber-100 text-amber-900 border border-amber-300">{d.status}</span>
            </div>
            {d.reading ? (
              <div className="grid grid-cols-2 gap-3 text-sm">
                <p className="flex items-center gap-2"><Thermometer size={18} className="text-danger" aria-hidden />{d.reading.temperature_c ?? "—"} °C</p>
                <p className="flex items-center gap-2"><Droplets size={18} className="text-info" aria-hidden />{d.reading.humidity_pct ?? "—"}% RH</p>
                <p className="flex items-center gap-2"><Sprout size={18} className="text-forest" aria-hidden />{d.reading.soil_moisture_pct ?? "—"}% · {t("sensors.soil")}</p>
                <p className="flex items-center gap-2"><CloudDrizzle size={18} className="text-info" aria-hidden />{t("sensors.leaf_wet")}: {d.reading.leaf_wetness == null ? "—" : d.reading.leaf_wetness ? t("common.yes") : t("common.no")}</p>
              </div>
            ) : <p className="text-sm text-ink-soft">—</p>}
            <p className="text-xs text-ink-faint">{t("sensors.last_seen")}: {d.last_seen_at ? formatDateTime(d.last_seen_at, lang) : "—"}{d.reading ? ` · ${d.reading.source}` : ""}</p>
          </Card>
        ))}
      </Page>
    </>
  );
}
