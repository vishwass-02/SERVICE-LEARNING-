import { useRef } from "react";
import { Link, useParams } from "react-router-dom";
import { useI18n } from "@/lib/i18n";
import { CROP_EMOJI, getCrop, getDisease, KB_LAST_REVIEWED } from "@/lib/kb";
import { BulletList, Card, Notice, Page, PageHeader, SourceList, VerificationChip, formatDate } from "@/components/ui";
import { ListenButton } from "@/components/Voice";

export default function DiseaseDetail() {
  const { id = "" } = useParams();
  const { t, pick, lang } = useI18n();
  const readRef = useRef<HTMLDivElement>(null);
  const d = getDisease(id);
  if (!d) return <><PageHeader title={t("library.title")} back /><Page><Notice tone="danger">{t("library.not_found")}</Notice></Page></>;

  const blocks: [string, string[] | undefined][] = [
    [t("library.symptoms"), d.symptoms],
    [t("library.conditions"), d.favourable_conditions],
    [t("library.spread"), d.spread],
    [t("library.lookalikes"), d.lookalikes],
  ];

  return (
    <>
      <PageHeader title={pick(d.names)} back />
      <Page>
        <ListenButton target={readRef} />
        <div ref={readRef} className="space-y-4">
          {lang !== "en" && <Notice tone="info">{t("kb.english_only")}</Notice>}
        <div className="space-y-1">
          <p className="text-sm text-ink-faint">{CROP_EMOJI[d.crop_id]} {pick(getCrop(d.crop_id)?.names)}</p>
          <h1 className="text-2xl font-bold">{pick(d.names)}</h1>
          <p className="text-ink-soft"><span className="label">{t("library.pathogen")}: </span><i>{d.pathogen?.scientific_name}</i> · {d.pathogen?.type}</p>
          {d.pathogen?.vector && <p className="text-sm text-ink-soft">{t("library.vector")}: {d.pathogen.vector}</p>}
          <div className="pt-1"><VerificationChip status={d.verification.status} /></div>
        </div>

        {blocks.filter(([, v]) => v?.length).map(([title, items]) => (
          <Card key={title} className="space-y-2"><h2 className="font-semibold text-forest">{title}</h2><BulletList items={items!} /></Card>
        ))}

        <Link to={`/treatment/${d.id}`} className="btn-primary w-full text-lg">{t("result.view_treatment")}</Link>

        <Card className="space-y-2">
          <SourceList ids={d.verification.sources} />
          <p className="text-xs text-ink-faint">{t("common.last_reviewed")}: {formatDate(KB_LAST_REVIEWED, lang)}</p>
        </Card>
        </div>
      </Page>
    </>
  );
}
