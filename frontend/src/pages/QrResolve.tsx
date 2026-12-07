import { useEffect } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { useI18n } from "@/lib/i18n";
import { api } from "@/services/api";
import { Notice, Page, PageHeader, Spinner } from "@/components/ui";
import { useAsync } from "@/hooks/useAsync";

/** Target of the printed QR code: /p/<token> → that plant's record (FR-23). */
export default function QrResolve() {
  const { token = "" } = useParams();
  const { t } = useI18n();
  const nav = useNavigate();
  const { data, loading } = useAsync(() => api.findPlantByQr(token), [token]);

  useEffect(() => { if (data) nav(`/plants/${data.id}`, { replace: true }); }, [data, nav]);

  if (loading || data) return <Spinner />;
  return <><PageHeader title={t("plants.title")} back="/plants" /><Page><Notice tone="danger">{t("plants.not_found")}</Notice></Page></>;
}
