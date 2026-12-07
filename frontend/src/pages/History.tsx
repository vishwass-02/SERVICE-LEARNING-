import { History as HistoryIcon } from "lucide-react";
import { useI18n } from "@/lib/i18n";
import { api } from "@/services/api";
import { useAsync } from "@/hooks/useAsync";
import { useOnSynced } from "@/hooks/useOnSynced";
import { EmptyState, Page, PageHeader, Spinner } from "@/components/ui";
import ScanRow from "@/components/ScanRow";

export default function History() {
  const { t } = useI18n();
  const { data, loading, reload } = useAsync(() => api.listScans());
  useOnSynced(reload);   // AppShell uploads queued scans when the network returns

  return (
    <>
      <PageHeader title={t("history.title")} back />
      <Page>
        {loading ? <Spinner /> : !data?.length ? (
          <EmptyState icon={<HistoryIcon size={40} />} text={t("history.empty")} />
        ) : (
          <div className="card divide-y divide-forest-50">{data.map((s) => <ScanRow key={s.id} scan={s} />)}</div>
        )}
      </Page>
    </>
  );
}
