import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { ArrowLeft, Printer } from "lucide-react";
import QRCode from "qrcode";
import { useI18n } from "@/lib/i18n";
import { CROP_EMOJI, getCrop } from "@/lib/kb";
import { api } from "@/services/api";
import { useAsync } from "@/hooks/useAsync";
import { Spinner } from "@/components/ui";
import { publicOrigin, qrOriginMissing } from "@/lib/native";

/** A4 sheet of cut-out QR labels, one per active plant. Codes encode /p/<token>, which resolves to the plant record. */
export default function QrSheet() {
  const { t, pick } = useI18n();
  const plants = useAsync(() => api.listPlants());
  const [codes, setCodes] = useState<Record<string, string>>({});
  useEffect(() => {
    (async () => {
      const out: Record<string, string> = {};
      for (const p of plants.data ?? [])
        out[p.id] = await QRCode.toDataURL(`${publicOrigin()}/p/${p.qr_token}`, { margin: 1, width: 300, errorCorrectionLevel: "M" });
      setCodes(out);
    })();
  }, [plants.data]);

  if (plants.loading) return <Spinner />;
  return (
    <div className="mx-auto max-w-[780px] bg-white p-6 space-y-4">
      <div className="no-print space-y-3">
        <div className="flex items-center justify-between gap-2">
          <Link to="/plants" className="btn-ghost px-3"><ArrowLeft size={18} aria-hidden />{t("plants.title")}</Link>
          <button className="btn-primary" onClick={() => window.print()} disabled={!plants.data?.length}><Printer size={18} aria-hidden />{t("report.print")}</button>
        </div>
        <h1 className="text-xl font-bold">{t("qr.sheet_title")}</h1>
        <p className="text-sm text-ink-soft">{t("qr.sheet_note")}</p>
        {qrOriginMissing() && <p className="text-sm text-warn">{t("qr.no_public_url")}</p>}
      </div>
      {!plants.data?.length ? <p className="text-ink-soft">{t("plants.empty")}</p> : (
        <div className="qr-grid grid grid-cols-2 sm:grid-cols-3 gap-0">
          {plants.data.map((p) => (
            <div key={p.id} className="qr-label border border-dashed border-gray-400 p-3 text-center space-y-1">
              {codes[p.id] && <img src={codes[p.id]} alt={`QR: ${p.label}`} className="mx-auto w-32 h-32" />}
              <p className="font-bold text-sm leading-tight">{p.label}</p>
              <p className="text-xs text-gray-600">{CROP_EMOJI[p.crop_id]} {pick(getCrop(p.crop_id)?.names)} · {p.qr_token.slice(0, 6)}</p>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
