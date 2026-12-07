import { Link } from "react-router-dom";
import { ChevronRight } from "lucide-react";
import { useI18n } from "@/lib/i18n";
import { CROP_EMOJI, getCrop, getDisease } from "@/lib/kb";
import type { Scan } from "@/services/types";
import { deviceView, formatDateTime, scanStatus, StatusBadge } from "./ui";
import { Smartphone } from "lucide-react";

export default function ScanRow({ scan }: { scan: Scan }) {
  const { t, pick, lang } = useI18n();
  const status = scanStatus(scan);
  const onDevice = !!scan.device && scan.status === "pending_upload";
  scan = deviceView(scan);
  const crop = getCrop(scan.crop_id);
  const title = status === "pending" ? t("history.pending")
    : status === "uncertain" ? t("status.uncertain")
    : pick(getDisease(scan.top_disease_id!)?.names);

  return (
    <Link to={`/result/${scan.id}`} className="flex items-center gap-3 p-3 active:bg-forest-50 rounded-xl">
      <img src={scan.thumb ?? undefined} alt="" className="h-14 w-14 rounded-lg object-cover bg-forest-50 shrink-0" />
      <div className="flex-1 min-w-0">
        <p className="font-semibold truncate">{title}</p>
        <p className="text-sm text-ink-faint truncate">{CROP_EMOJI[scan.crop_id]} {pick(crop?.names)} · {formatDateTime(scan.captured_at, lang)}</p>
        <div className="mt-1 flex flex-wrap gap-1.5">
          <StatusBadge status={status} />
          {onDevice && <span className="chip bg-info-bg text-info"><Smartphone size={12} aria-hidden />{t("ondevice.chip")}</span>}
          {scan.severity_pct != null && <span className="chip bg-gray-100 text-ink-soft">{t("severity.chip", { pct: scan.severity_pct < 1 ? "<1" : String(Math.round(scan.severity_pct)) })}</span>}
        </div>
      </div>
      <ChevronRight size={20} className="text-ink-faint shrink-0" aria-hidden />
    </Link>
  );
}
