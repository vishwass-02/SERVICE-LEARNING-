import { useParams } from "react-router-dom";
import { Leaf, Bug, Sprout, ShieldCheck, FlaskConical, PhoneCall, Info } from "lucide-react";
import { useRef, type ReactNode } from "react";
import { useI18n } from "@/lib/i18n";
import { getDisease, getTreatment, KB_LAST_REVIEWED, type SourcedItem } from "@/lib/kb";
import { BulletList, Card, Notice, Page, PageHeader, SourceList, VerificationChip, formatDate } from "@/components/ui";
import { ListenButton } from "@/components/Voice";

function Section({ icon, title, children }: { icon: ReactNode; title: string; children: ReactNode }) {
  return (
    <Card className="space-y-2">
      <h2 className="flex items-center gap-2 font-semibold text-forest">{icon}{title}</h2>
      {children}
    </Card>
  );
}

function Sourced({ items }: { items: SourcedItem[] }) {
  const { t } = useI18n();
  return (
    <ul className="space-y-3">
      {items.map((i) => (
        <li key={(i.agent ?? i.active_ingredient ?? i.input) + i.source}>
          <p className="font-medium">{i.agent ?? i.active_ingredient ?? i.input}</p>
          {i.dose_as_published && <p className="text-sm text-ink-soft">{t("treat.dose")}: {i.dose_as_published}</p>}
        </li>
      ))}
    </ul>
  );
}

/** SRS FR-16/17: cultural → biological → prevention shown; chemical hidden until expert approval. */
export default function Treatment() {
  const { diseaseId = "" } = useParams();
  const { t, pick, lang } = useI18n();
  const readRef = useRef<HTMLDivElement>(null);
  const disease = getDisease(diseaseId);
  const tr = getTreatment(diseaseId);

  if (!disease || !tr) return <><PageHeader title={t("treat.title")} back /><Page><Notice tone="danger">{t("library.not_found")}</Notice></Page></>;

  const sourceIds = [
    ...disease.verification.sources,
    ...tr.biological.map((b) => b.source),
    ...(tr.organic ?? []).map((b) => b.source),
    ...tr.chemical.map((b) => b.source),
  ];

  return (
    <>
      <PageHeader title={t("treat.title")} back />
      <Page>
        <ListenButton target={readRef} />
        <div ref={readRef} className="space-y-4">
          {lang !== "en" && <Notice tone="info">{t("kb.english_only")}</Notice>}
        <div>
          <h1 className="text-2xl font-bold">{pick(disease.names)}</h1>
          <p className="text-ink-soft italic">{disease.pathogen?.scientific_name}</p>
          <div className="mt-2 flex flex-wrap gap-2"><VerificationChip status={disease.verification.status} /></div>
        </div>

        {tr.notes && <Notice tone="info" icon={<Info size={18} className="shrink-0 mt-0.5" aria-hidden />}>{tr.notes}</Notice>}

        {tr.cultural.length > 0 && <Section icon={<Leaf size={20} aria-hidden />} title={t("treat.cultural")}><BulletList items={tr.cultural} /></Section>}
        {tr.biological.length > 0 && <Section icon={<Bug size={20} aria-hidden />} title={t("treat.biological")}><Sourced items={tr.biological} /></Section>}
        {!!tr.organic?.length && <Section icon={<Sprout size={20} aria-hidden />} title={t("treat.organic")}><Sourced items={tr.organic} /></Section>}
        {tr.preventive.length > 0 && <Section icon={<ShieldCheck size={20} aria-hidden />} title={t("treat.preventive")}><BulletList items={tr.preventive} /></Section>}

        <Section icon={<FlaskConical size={20} aria-hidden />} title={t("treat.chemical")}>
          {tr.chemicalVisible && tr.chemical.length ? <Sourced items={tr.chemical} /> : <p className="text-ink-soft">{t("treat.chemical_hidden")}</p>}
        </Section>

        {tr.seek_expert_if.length > 0 && (
          <Card className="space-y-2 bg-warn-bg border-amber-200">
            <h2 className="flex items-center gap-2 font-semibold text-warn"><PhoneCall size={20} aria-hidden />{t("treat.seek_expert")}</h2>
            <BulletList items={tr.seek_expert_if} />
          </Card>
        )}

        <Card className="space-y-3">
          <SourceList ids={sourceIds} />
          <p className="text-xs text-ink-faint">{t("common.last_reviewed")}: {formatDate(KB_LAST_REVIEWED, lang)}</p>
          <p className="text-xs text-ink-faint">{t("treat.disclaimer")}</p>
        </Card>
        </div>
      </Page>
    </>
  );
}
