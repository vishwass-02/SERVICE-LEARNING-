import { useState, useRef } from "react";
import { Link, useParams } from "react-router-dom";
import { BookOpen, Camera, CheckCircle2, CircleHelp, Clock, ThumbsDown, ThumbsUp } from "lucide-react";
import { useI18n } from "@/lib/i18n";
import { CROP_EMOJI, getCrop, getDisease } from "@/lib/kb";
import { api } from "@/services/api";
import { useAsync } from "@/hooks/useAsync";
import { useOnSynced } from "@/hooks/useOnSynced";
import SeverityCard from "@/components/SeverityCard";
import { BulletList, Card, ConfidenceBar, deviceView, Notice, Page, PageHeader, scanStatus, Spinner, StatusBadge, formatDateTime } from "@/components/ui";
import { ListenButton } from "@/components/Voice";

export default function Result() {
  const { id = "" } = useParams();
  const { t, pick, lang } = useI18n();
  const readRef = useRef<HTMLDivElement>(null);
  const { data: stored, loading, reload } = useAsync(() => api.getScan(id), [id]);
  const scan = stored ? deviceView(stored) : stored;      // offline + phone model → show the phone's answer
  const onDevice = !!stored?.device && stored.status === "pending_upload";
  useOnSynced(reload);   // a "Saved offline" result turns into the real one once uploaded
  const [feedback, setFeedback] = useState<"correct" | "wrong" | null>(null);

  if (loading) return <><PageHeader title={t("result.title")} back="/home" /><Spinner /></>;
  if (!scan) return <><PageHeader title={t("result.title")} back="/home" /><Page><Notice tone="danger">{t("notfound.title")}</Notice></Page></>;

  const status = scanStatus(scan);
  const noLeaf = scan.reject_reason === "no_leaf";
  const disease = scan.top_disease_id ? getDisease(scan.top_disease_id) : undefined;
  const crop = getCrop(scan.crop_id);
  const given = feedback ?? scan.feedback;

  const sendFeedback = async (fb: "correct" | "wrong") => { setFeedback(fb); await api.setFeedback(scan.id, fb); };

  return (
    <>
      <PageHeader title={t("result.title")} back="/home" />
      <Page>
        <ListenButton target={readRef} />
        <div ref={readRef} className="space-y-4">
        {scan.is_demo && status !== "pending" && <Notice tone="demo"><strong>{t("result.demo_warning")}</strong></Notice>}

        <Card className="flex gap-3 items-center">
          <img src={scan.thumb ?? undefined} alt="" className="h-20 w-20 rounded-xl object-cover bg-forest-50" />
          <div className="min-w-0">
            <p className="text-sm text-ink-faint">{CROP_EMOJI[scan.crop_id]} {pick(crop?.names)}</p>
            <p className="text-sm text-ink-faint">{formatDateTime(scan.captured_at, lang)}</p>
            <div className="mt-1"><StatusBadge status={status} /></div>
          </div>
        </Card>

        {onDevice && (
          <Notice tone="info" data-testid="device-notice">
            <span className="font-semibold">{t("ondevice.checked_on_phone")}</span> {t("ondevice.recheck_note")}
          </Notice>
        )}
        {status === "pending" && (
          <Card className="text-center space-y-2 py-8">
            <Clock size={40} className="mx-auto text-ink-faint" aria-hidden />
            <h2 className="text-xl font-bold">{t("result.saved_offline_title")}</h2>
            <p className="text-ink-soft">{t("result.saved_offline_body")}</p>
          </Card>
        )}

        {status === "uncertain" && (
          <Card className="space-y-3">
            <div className="flex items-center gap-2 text-info"><CircleHelp size={28} aria-hidden /><h2 className="text-xl font-bold">{t(noLeaf ? "result.no_leaf_title" : "result.uncertain_title")}</h2></div>
            <p>{t(noLeaf ? "result.no_leaf_body" : "result.uncertain_body")}</p>
            <p className="text-ink-soft">{t(noLeaf ? "result.no_leaf_tips" : "result.uncertain_tips")}</p>
            <div className="grid gap-2 pt-1">
              <Link to={`/scan?crop=${scan.crop_id}`} className="btn-primary"><Camera size={20} aria-hidden />{t("result.scan_again")}</Link>
              <Link to={`/library?crop=${scan.crop_id}`} className="btn-secondary"><BookOpen size={20} aria-hidden />{t("result.open_library")}</Link>
            </div>
          </Card>
        )}

        {status === "healthy" && (
          <Card className="space-y-2">
            <div className="flex items-center gap-2 text-forest"><CheckCircle2 size={28} aria-hidden /><h2 className="text-xl font-bold">{t("result.healthy_title")}</h2></div>
            <p className="text-ink-soft">{t("result.healthy_body")}</p>
            {scan.top_confidence != null && <><p className="label pt-2">{t("result.confidence")}</p><ConfidenceBar value={scan.top_confidence} /></>}
          </Card>
        )}

        {status === "attention" && disease && (
          <>
            <Card className="space-y-3">
              <p className="section-title">{t("result.suspected")}</p>
              <div>
                <h2 className="text-2xl font-bold leading-tight">{pick(disease.names)}</h2>
                <p className="text-ink-soft italic">{disease.pathogen?.scientific_name}</p>
              </div>
              <div className="space-y-1">
                <p className="label">{t("result.confidence")}</p>
                <ConfidenceBar value={scan.top_confidence ?? 0} />
                <p className="text-xs text-ink-faint">{t("result.confidence_note")}</p>
              </div>
            </Card>

            <SeverityCard scan={scan} />

            <Card className="space-y-2">
              <h3 className="font-semibold">{t("result.check_symptoms")}</h3>
              <BulletList items={disease.symptoms ?? []} />
            </Card>

            <Link to={`/treatment/${disease.id}`} className="btn-primary w-full text-lg h-14">{t("result.view_treatment")}</Link>

            {scan.predictions.length > 1 && (
              <Card className="space-y-2">
                <h3 className="section-title">{t("result.other_possibilities")}</h3>
                {scan.predictions.slice(1).map((p) => (
                  <Link key={p.disease_id} to={`/library/${p.disease_id}`} className="flex justify-between py-2 border-b border-forest-50 last:border-0">
                    <span>{pick(getDisease(p.disease_id)?.names)}</span>
                    <span className="tabular-nums text-ink-faint">{Math.round(p.p * 100)}%</span>
                  </Link>
                ))}
              </Card>
            )}
          </>
        )}

        {(status === "attention" || status === "healthy") && !onDevice && (
          <Card className="space-y-3" data-noread>
            <p className="font-semibold">{t("result.was_correct")}</p>
            {given ? <p className="text-forest">{t("result.thanks")}</p> : (
              <div className="grid grid-cols-2 gap-2">
                <button className="btn-secondary" onClick={() => sendFeedback("correct")}><ThumbsUp size={18} aria-hidden />{t("result.correct")}</button>
                <button className="btn-secondary" onClick={() => sendFeedback("wrong")}><ThumbsDown size={18} aria-hidden />{t("result.wrong")}</button>
              </div>
            )}
          </Card>
        )}

        {status !== "uncertain" && (
          <Link to={`/scan?crop=${scan.crop_id}`} className="btn-ghost w-full"><Camera size={20} aria-hidden />{t("result.scan_again")}</Link>
        )}
        {scan.model_version && <p className="text-xs text-ink-faint text-center">{t("result.model", { name: scan.model_version })}</p>}
        </div>
      </Page>
    </>
  );
}
