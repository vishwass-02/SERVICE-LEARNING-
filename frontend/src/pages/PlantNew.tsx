import { useState, type FormEvent } from "react";
import { useNavigate } from "react-router-dom";
import clsx from "clsx";
import { useI18n } from "@/lib/i18n";
import { CROP_EMOJI, crops, type CropId } from "@/lib/kb";
import { api, ApiError } from "@/services/api";
import { Page, PageHeader } from "@/components/ui";

export default function PlantNew() {
  const { t, pick } = useI18n();
  const nav = useNavigate();
  const [crop, setCrop] = useState<CropId | null>(null);
  const [label, setLabel] = useState("");
  const [planted, setPlanted] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    if (!crop || !label.trim()) return;
    setBusy(true); setErr(null);
    try {
      const p = await api.createPlant({ crop_id: crop, label: label.trim(), planted_on: planted || null });
      nav(`/plants/${p.id}`, { replace: true });
    } catch (e) {
      // a new plant needs the server (it issues the QR code), so it isn't queued like records are
      setErr(e instanceof ApiError && e.code === "NETWORK" ? t("offline.needs_internet") : t("common.error"));
      setBusy(false);
    }
  };

  return (
    <>
      <PageHeader title={t("plants.add")} back="/plants" />
      <Page>
        <form onSubmit={submit} className="space-y-5">
          <fieldset className="space-y-2">
            <legend className="label mb-2">{t("plants.crop")}</legend>
            <div className="grid grid-cols-3 gap-2">
              {crops.map((c) => (
                <button type="button" key={c.id} aria-pressed={crop === c.id} onClick={() => setCrop(c.id)}
                  className={clsx("card min-h-[72px] flex flex-col items-center justify-center text-sm font-semibold", crop === c.id && "border-2 border-forest bg-forest-50")}>
                  <span className="text-2xl" aria-hidden>{CROP_EMOJI[c.id]}</span>{pick(c.names)}
                </button>
              ))}
            </div>
          </fieldset>
          <label className="block space-y-1.5">
            <span className="label">{t("plants.label")}</span>
            <input className="input" value={label} onChange={(e) => setLabel(e.target.value)} placeholder={t("plants.label_ph")} maxLength={60} required />
          </label>
          <label className="block space-y-1.5">
            <span className="label">{t("plants.planted_on")}</span>
            <input className="input" type="date" value={planted} max={new Date().toISOString().slice(0, 10)} onChange={(e) => setPlanted(e.target.value)} />
          </label>
          {err && <p className="text-sm text-danger" role="alert">{err}</p>}
          <button className="btn-primary w-full text-lg" disabled={!crop || !label.trim() || busy}>{t("common.save")}</button>
        </form>
      </Page>
    </>
  );
}
