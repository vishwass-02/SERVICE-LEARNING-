import { useEffect, useMemo, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { AlarmClock, Archive, Camera, CloudUpload, FileText, FlaskConical, NotebookPen, Pencil, Printer } from "lucide-react";
import QRCode from "qrcode";
import { useI18n } from "@/lib/i18n";
import { CROP_EMOJI, getCrop } from "@/lib/kb";
import { api } from "@/services/api";
import type { HealthLog, Scan } from "@/services/types";
import { useAsync } from "@/hooks/useAsync";
import { useOnSynced } from "@/hooks/useOnSynced";
import { Card, Notice, Page, PageHeader, Spinner, formatDate, formatDateTime } from "@/components/ui";
import ScanRow from "@/components/ScanRow";
import SeverityTrend from "@/components/SeverityTrend";
import { changeText, LogForm, PhotoCompare, PlantStatusBadge } from "@/components/Monitoring";
import { publicOrigin, qrOriginMissing } from "@/lib/native";

type Item = { at: string; scan?: Scan; log?: HealthLog };

export default function PlantDetail() {
  const { id = "" } = useParams();
  const { t, pick, lang } = useI18n();
  const nav = useNavigate();
  const summary = useAsync(() => api.getPlantSummary(id), [id]);
  const logs = useAsync(() => api.listLogs(id), [id]);
  const scans = useAsync(() => api.listScans().then((s) => s.filter((x) => x.plant_id === id)), [id]);
  const [qr, setQr] = useState<string | null>(null);
  const [editing, setEditing] = useState(false);
  const [label, setLabel] = useState("");
  const reload = () => { summary.reload(); logs.reload(); scans.reload(); };
  useOnSynced(reload);

  const p = summary.data?.plant;
  const qrUrl = p ? `${publicOrigin()}/p/${p.qr_token}` : "";
  useEffect(() => { if (qrUrl) QRCode.toDataURL(qrUrl, { margin: 1, width: 360, color: { dark: "#1F2421" } }).then(setQr); }, [qrUrl]);

  // One timeline: scans and written records, newest first. Scan-link log rows are represented by the scan itself.
  const items = useMemo<Item[]>(() => {
    const out: Item[] = (scans.data ?? []).map((s) => ({ at: s.captured_at, scan: s }));
    for (const l of logs.data ?? []) if (l.kind !== "scan" && !l.scan_id) out.push({ at: l.created_at, log: l });
    return out.sort((a, b) => b.at.localeCompare(a.at));
  }, [scans.data, logs.data]);

  if (summary.loading && !summary.data) return <><PageHeader title="" back="/plants" /><Spinner /></>;
  if (!p || !summary.data) return <><PageHeader title="" back="/plants" /><Page><Notice tone="danger">{t("plants.not_found")}</Notice></Page></>;
  const s = summary.data;

  const saveLabel = async () => {
    if (label.trim()) await api.updatePlant(p.id, { label: label.trim() });
    setEditing(false); summary.reload();
  };
  const archive = async () => {
    if (!window.confirm(t("plants.archive_confirm"))) return;
    await api.updatePlant(p.id, { archived: true });
    nav("/plants", { replace: true });
  };

  return (
    <>
      <PageHeader title={p.label} back="/plants"
        action={<Link to={`/plants/${p.id}/report`} className="btn-ghost min-w-touch px-3" aria-label={t("plants.report")}><FileText aria-hidden /></Link>} />
      <Page>
        <Card className="space-y-3">
          <div className="flex items-center gap-3">
            <span className="h-14 w-14 rounded-xl bg-forest-50 grid place-items-center text-3xl" aria-hidden>{CROP_EMOJI[p.crop_id]}</span>
            <div className="flex-1 min-w-0">
              {editing ? (
                <div className="flex gap-2">
                  <input className="input" defaultValue={p.label} onChange={(e) => setLabel(e.target.value)} maxLength={60} aria-label={t("plants.label")} autoFocus />
                  <button className="btn-primary px-3" onClick={saveLabel}>{t("common.save")}</button>
                </div>
              ) : (
                <>
                  <p className="font-semibold">{pick(getCrop(p.crop_id)?.names)}</p>
                  {p.planted_on && <p className="text-sm text-ink-faint">{t("plants.planted_on")}: {formatDate(p.planted_on, lang)}</p>}
                </>
              )}
            </div>
            {!editing && <button className="btn-ghost min-w-touch px-2" onClick={() => { setLabel(p.label); setEditing(true); }} aria-label={t("plants.edit")}><Pencil size={18} aria-hidden /></button>}
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <PlantStatusBadge status={s.status} size="lg" />
            {changeText(t, s.change_pts) && <span className="text-sm text-ink-soft">{changeText(t, s.change_pts)}</span>}
          </div>
          {s.next_check_on && (
            <p className="text-sm text-ink-soft flex items-center gap-1"><AlarmClock size={14} aria-hidden />{t("plants.next_check", { date: formatDate(s.next_check_on, lang) })}</p>
          )}
        </Card>

        <Link to={`/scan?plant=${p.id}`} className="btn-primary w-full text-lg h-14"><Camera aria-hidden />{t("plants.scan_this")}</Link>

        <Card className="space-y-2">
          <h2 className="font-semibold">{t("trend.title")}</h2>
          <SeverityTrend points={s.trend} />
        </Card>

        {s.first_scan && s.latest_scan && <PhotoCompare first={s.first_scan} latest={s.latest_scan} />}

        <LogForm plantId={p.id} onSaved={reload} />

        <section className="space-y-2">
          <h2 className="section-title">{t("plants.timeline")}</h2>
          {!items.length ? <p className="text-ink-soft text-sm card p-4">{t("plants.no_events")}</p> : (
            <ul className="space-y-2">
              {items.map((it) => it.scan ? (
                <li key={`s${it.scan.id}`} className="card"><ScanRow scan={it.scan} /></li>
              ) : (
                <li key={`l${it.log!.id}`}><LogItem log={it.log!} plantId={p.id} onChanged={reload} /></li>
              ))}
            </ul>
          )}
        </section>

        <Card className="text-center space-y-3">
          <h2 className="font-semibold">{t("plants.qr")}</h2>
          {qr && <img src={qr} alt={`QR: ${p.label}`} className="mx-auto w-48 h-48" />}
          <p className="text-sm text-ink-soft">{t("plants.qr_note")}</p>
          {qrOriginMissing() && <p className="text-sm text-warn">{t("qr.no_public_url")}</p>}
          <div className="flex justify-center gap-2 flex-wrap">
            <Link to="/plants/qr-sheet" className="btn-secondary"><Printer size={18} aria-hidden />{t("plants.qr_sheet")}</Link>
            <Link to={`/plants/${p.id}/report`} className="btn-secondary"><FileText size={18} aria-hidden />{t("plants.report")}</Link>
          </div>
        </Card>

        <button className="btn-ghost w-full text-ink-soft" onClick={archive}><Archive size={18} aria-hidden />{t("plants.archive")}</button>
      </Page>
    </>
  );
}

function LogItem({ log, plantId, onChanged }: { log: HealthLog; plantId: string; onChanged: () => void }) {
  const { t, lang } = useI18n();
  const treatment = log.kind === "treatment";
  return (
    <Card className="text-sm space-y-1">
      <p className="flex items-center gap-1.5 text-ink-faint">
        {treatment ? <FlaskConical size={14} aria-hidden /> : <NotebookPen size={14} aria-hidden />}
        {treatment ? t("log.kind_treatment") : t("log.kind_note")} · {formatDateTime(log.created_at, lang)}
        {log.pending && <span className="chip bg-info-bg text-info ml-auto" data-testid="log-pending"><CloudUpload size={12} aria-hidden />{t("offline.not_synced")}</span>}
      </p>
      {treatment && (
        <p>
          <span className="chip bg-forest-50 text-forest mr-1.5">{t(`log.cat.${log.treatment_category ?? "other"}` as const)}</span>
          <span className="font-semibold">{log.product}</span>{log.dose ? ` · ${log.dose}` : ""}
          {log.applied_on && <span className="text-ink-faint"> · {formatDate(log.applied_on, lang)}</span>}
        </p>
      )}
      {log.note && <p>{log.note}</p>}
      {log.reassess_on && (
        <div className="flex items-center justify-between gap-2 pt-1">
          <span className={log.reassess_done_at ? "chip bg-forest-50 text-forest" : "chip bg-info-bg text-info"}>
            <AlarmClock size={12} aria-hidden />{t("plants.reassess_on")}: {formatDate(log.reassess_on, lang)}
            {log.reassess_done_at && ` · ${t("log.checked")}`}
          </span>
          {!log.reassess_done_at && (
            <button className="text-sm font-semibold text-forest underline min-h-[40px]"
              onClick={async () => { await api.markChecked(plantId, log.id); onChanged(); }}>{t("log.mark_checked")}</button>
          )}
        </div>
      )}
    </Card>
  );
}
