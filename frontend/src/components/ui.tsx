import { Link, useNavigate } from "react-router-dom";
import { ArrowLeft, AlertTriangle, CheckCircle2, CircleHelp, Clock, ExternalLink, FlaskConical, Loader2 } from "lucide-react";
import clsx from "clsx";
import type { ReactNode } from "react";
import { useI18n } from "@/lib/i18n";
import { getDisease, getReference, type VerificationStatus } from "@/lib/kb";
import type { Scan } from "@/services/types";

export type HealthStatus = "healthy" | "attention" | "uncertain" | "pending";

/** A scan saved offline but already checked on the phone, presented like a finished scan. */
export function deviceView(s: Scan): Scan {
  if (s.status !== "pending_upload" || !s.device) return s;
  const d = s.device;
  return { ...s, status: d.status, top_disease_id: d.top_disease_id, top_confidence: d.top_confidence,
           predictions: d.predictions, model_version: d.model };
}

export function scanStatus(s: Scan): HealthStatus {
  if (s.status === "pending_upload" && s.device) return deviceView(s) === s ? "pending" : scanStatus(deviceView(s));
  if (s.status === "pending_upload") return "pending";
  if (s.status === "uncertain" || !s.top_disease_id) return "uncertain";
  return getDisease(s.top_disease_id)?.is_healthy ? "healthy" : "attention";
}

const STATUS_STYLE: Record<HealthStatus, { cls: string; Icon: typeof CheckCircle2 }> = {
  healthy:   { cls: "bg-ok-bg text-ok", Icon: CheckCircle2 },
  attention: { cls: "bg-warn-bg text-warn", Icon: AlertTriangle },
  uncertain: { cls: "bg-info-bg text-info", Icon: CircleHelp },
  pending:   { cls: "bg-gray-100 text-ink-soft", Icon: Clock },
};

/** Status uses icon + text + colour, never colour alone (NFR-9). */
export function StatusBadge({ status }: { status: HealthStatus }) {
  const { t } = useI18n();
  const { cls, Icon } = STATUS_STYLE[status];
  return (
    <span className={clsx("chip", cls)}>
      <Icon size={14} aria-hidden /> {t(`status.${status}` as const)}
    </span>
  );
}

export function PageHeader({ title, back = false, action }: { title: string; back?: boolean | string; action?: ReactNode }) {
  const nav = useNavigate();
  const { t } = useI18n();
  return (
    <header className="sticky top-0 z-20 bg-paper/95 backdrop-blur pt-safe">
      <div className="flex items-center gap-1 px-2 h-14">
        {back ? (
          <button
            className="btn-ghost px-2 min-w-touch"
            aria-label={t("common.back")}
            onClick={() => (typeof back === "string" ? nav(back) : nav(-1))}
          >
            <ArrowLeft size={22} />
          </button>
        ) : <span className="w-3" />}
        <h1 className="flex-1 text-lg font-bold truncate">{title}</h1>
        {action}
      </div>
    </header>
  );
}

export function Page({ children, className }: { children: ReactNode; className?: string }) {
  return <main className={clsx("px-4 pb-28 space-y-4 max-w-xl mx-auto w-full", className)}>{children}</main>;
}

export function Card({ children, className, to }: { children: ReactNode; className?: string; to?: string }) {
  if (to) return <Link to={to} className={clsx("card block p-4 active:bg-forest-50", className)}>{children}</Link>;
  return <section className={clsx("card p-4", className)}>{children}</section>;
}

export function EmptyState({ icon, text, action }: { icon: ReactNode; text: string; action?: ReactNode }) {
  return (
    <div className="card p-8 flex flex-col items-center text-center gap-3 text-ink-soft">
      <div className="text-forest/60">{icon}</div>
      <p>{text}</p>
      {action}
    </div>
  );
}

export function Spinner({ label }: { label?: string }) {
  return (
    <div className="flex items-center justify-center gap-2 py-10 text-ink-soft" role="status">
      <Loader2 className="animate-spin" size={20} aria-hidden /> {label}
    </div>
  );
}

export function Notice({ tone = "info", children, icon }: { tone?: "info" | "warn" | "danger" | "demo"; children: ReactNode; icon?: ReactNode }) {
  const cls = {
    info: "bg-info-bg text-info",
    warn: "bg-warn-bg text-warn",
    danger: "bg-danger-bg text-danger",
    demo: "bg-amber-100 text-amber-900 border border-amber-300",
  }[tone];
  return (
    <div className={clsx("rounded-xl px-3 py-2.5 text-sm flex gap-2 items-start", cls)} role={tone === "danger" ? "alert" : undefined}>
      {icon ?? (tone === "demo" ? <FlaskConical size={18} className="shrink-0 mt-0.5" aria-hidden /> : null)}
      <div>{children}</div>
    </div>
  );
}

export function DemoChip() {
  const { t } = useI18n();
  return <span className="chip bg-amber-100 text-amber-900 border border-amber-300"><FlaskConical size={12} aria-hidden />{t("common.demo")}</span>;
}

export function ConfidenceBar({ value }: { value: number }) {
  const pct = Math.round(value * 100);
  return (
    <div className="flex items-center gap-3">
      <div className="flex-1 h-2.5 rounded-full bg-forest-50 overflow-hidden" role="progressbar" aria-valuenow={pct} aria-valuemin={0} aria-valuemax={100}>
        <div className="h-full bg-forest rounded-full" style={{ width: `${pct}%` }} />
      </div>
      <span className="font-bold tabular-nums w-11 text-right">{pct}%</span>
    </div>
  );
}

export function VerificationChip({ status }: { status: VerificationStatus }) {
  const { t } = useI18n();
  const cls = status === "partially_cited" ? "bg-warn-bg text-warn" : "bg-forest-50 text-forest";
  return <span className={clsx("chip", cls)}>{t(`library.verified.${status}` as const)}</span>;
}

export function SourceList({ ids }: { ids: string[] }) {
  const { t } = useI18n();
  const refs = [...new Set(ids)].map(getReference).filter(Boolean);
  if (!refs.length) return null;
  return (
    <div>
      <h3 className="section-title mb-2">{t("common.sources")}</h3>
      <ul className="space-y-1.5 text-sm">
        {refs.map((r) => (
          <li key={r!.id}>
            <a href={r!.url} target="_blank" rel="noreferrer" className="inline-flex items-start gap-1 text-forest underline underline-offset-2">
              <span>{r!.publisher} — {r!.title}</span><ExternalLink size={14} className="shrink-0 mt-1" aria-hidden />
            </a>
          </li>
        ))}
      </ul>
    </div>
  );
}

export function BulletList({ items }: { items: string[] }) {
  return (
    <ul className="space-y-1.5">
      {items.map((s) => (
        <li key={s} className="flex gap-2"><span className="mt-2 h-1.5 w-1.5 rounded-full bg-leaf shrink-0" aria-hidden /><span>{s}</span></li>
      ))}
    </ul>
  );
}

export function formatDate(iso: string, lang: string) {
  const locale = lang === "kn" ? "kn-IN" : lang === "hi" ? "hi-IN" : "en-IN";
  return new Date(iso).toLocaleDateString(locale, { day: "numeric", month: "short", year: "numeric" });
}
export function formatDateTime(iso: string, lang: string) {
  const locale = lang === "kn" ? "kn-IN" : lang === "hi" ? "hi-IN" : "en-IN";
  return new Date(iso).toLocaleString(locale, { day: "numeric", month: "short", hour: "numeric", minute: "2-digit" });
}
