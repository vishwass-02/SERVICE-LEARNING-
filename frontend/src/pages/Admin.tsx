import { useI18n } from "@/lib/i18n";
import { diseases, kbStats } from "@/lib/kb";
import { api } from "@/services/api";
import { useAsync } from "@/hooks/useAsync";
import { Card, DemoChip, Notice, Page, PageHeader, Spinner, VerificationChip } from "@/components/ui";

const pct = (v: number | null | undefined) => (v == null ? "—" : `${(v * 100).toFixed(1)}%`);

export default function Admin() {
  const { t } = useI18n();
  const gaps = diseases.filter((d) => d.verification.gaps?.length);
  const model = useAsync(() => api.getActiveModel());

  return (
    <>
      <PageHeader title={t("admin.title")} back />
      <Page>
        <Notice tone="info">{t("admin.note")}</Notice>
        <Card className="space-y-3">
          <div className="flex items-center justify-between">
            <h2 className="font-semibold">{t("admin.model")}</h2>
            {model.data?.is_demo && <DemoChip />}
          </div>
          {model.loading ? <Spinner /> : !model.data ? <p className="text-ink-soft">{t("admin.no_model")}</p> : (
            <>
              <p className="font-mono text-lg">{model.data.name}</p>
              {model.data.is_demo && <p className="text-sm text-warn">{t("admin.demo_model")}</p>}
              <dl className="grid grid-cols-2 gap-2 text-sm">
                <div className="rounded-xl bg-forest-50 p-3"><dt className="text-ink-soft">{t("admin.threshold")}</dt><dd className="text-xl font-bold">{model.data.confidence_threshold}</dd></div>
                <div className="rounded-xl bg-forest-50 p-3"><dt className="text-ink-soft">{t("admin.metric_controlled")}</dt><dd className="text-xl font-bold">{pct(model.data.metrics.controlled_macro_f1)}</dd></div>
                <div className="rounded-xl bg-forest-50 p-3"><dt className="text-ink-soft">{t("admin.metric_field")}</dt><dd className="text-xl font-bold">{pct(model.data.metrics.field_macro_f1)}</dd></div>
                <div className="rounded-xl bg-forest-50 p-3"><dt className="text-ink-soft">{t("admin.metric_unsupported")}</dt><dd className="text-xl font-bold">{pct(model.data.metrics.unsupported_rejected)}</dd></div>
              </dl>
            </>
          )}
        </Card>
        <Card className="space-y-2">
          <div className="flex items-center justify-between">
            <h2 className="font-semibold">{t("admin.severity_model")}</h2>
            {model.data?.severity_model?.is_demo && <DemoChip />}
          </div>
          {!model.data?.severity_model ? <p className="text-ink-soft text-sm">{t("admin.severity_off")}</p> : (
            <>
              <p className="font-mono">{model.data.severity_model.name}</p>
              <dl className="grid grid-cols-2 gap-2 text-sm">
                <div className="rounded-xl bg-forest-50 p-3"><dt className="text-ink-soft">{t("admin.metric_lesion_iou")}</dt><dd className="text-xl font-bold">{pct(model.data.severity_model.metrics.lesion_iou)}</dd></div>
                <div className="rounded-xl bg-forest-50 p-3"><dt className="text-ink-soft">{t("admin.metric_sev_mae")}</dt><dd className="text-xl font-bold">{model.data.severity_model.metrics.severity_mae_pts ?? "—"}</dd></div>
              </dl>
            </>
          )}
        </Card>
        <Card className="space-y-3">
          <h2 className="font-semibold">{t("admin.kb_status")}</h2>
          <dl className="grid grid-cols-2 gap-3">
            <div className="rounded-xl bg-forest-50 p-3"><dt className="text-sm text-ink-soft">{t("admin.awaiting_review")}</dt><dd className="text-2xl font-bold">{kbStats.awaitingReview}/{kbStats.total}</dd></div>
            <div className="rounded-xl bg-warn-bg p-3"><dt className="text-sm text-ink-soft">{t("admin.chemical_hidden")}</dt><dd className="text-2xl font-bold">{kbStats.chemicalHidden}</dd></div>
          </dl>
        </Card>
        <Card className="space-y-3">
          <h2 className="font-semibold">{t("admin.gaps")} ({gaps.length})</h2>
          <ul className="space-y-3 text-sm">
            {gaps.map((d) => (
              <li key={d.id} className="space-y-1">
                <div className="flex items-center gap-2"><span className="font-mono">{d.id}</span><VerificationChip status={d.verification.status} /></div>
                <p className="text-ink-soft">{d.verification.gaps!.join("; ")}</p>
              </li>
            ))}
          </ul>
        </Card>
      </Page>
    </>
  );
}
