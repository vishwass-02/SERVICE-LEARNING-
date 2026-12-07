import { useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { ChevronRight, Search } from "lucide-react";
import clsx from "clsx";
import { useI18n } from "@/lib/i18n";
import { CROP_EMOJI, crops, diseases, getCrop, type CropId } from "@/lib/kb";
import { Page, PageHeader, VerificationChip } from "@/components/ui";

export default function Library() {
  const { t, pick } = useI18n();
  const [params, setParams] = useSearchParams();
  const crop = (params.get("crop") as CropId | null) ?? null;
  const [q, setQ] = useState("");

  const list = useMemo(() => {
    const needle = q.trim().toLowerCase();
    return diseases.filter((d) => !d.is_healthy && (!crop || d.crop_id === crop) && (!needle ||
      [pick(d.names), d.names.en, d.pathogen?.scientific_name, pick(getCrop(d.crop_id)?.names), ...(d.symptoms ?? [])]
        .some((s) => s?.toLowerCase().includes(needle))));
  }, [q, crop, pick]);

  const setCrop = (c: CropId | null) => setParams(c ? { crop: c } : {}, { replace: true });

  return (
    <>
      <PageHeader title={t("library.title")} />
      <Page>
        <label className="relative block">
          <Search size={18} className="absolute left-3 top-1/2 -translate-y-1/2 text-ink-faint" aria-hidden />
          <input className="input pl-10" type="search" placeholder={t("library.search")} value={q} onChange={(e) => setQ(e.target.value)} aria-label={t("library.search")} />
        </label>
        <div className="flex gap-2 overflow-x-auto -mx-4 px-4 pb-1" role="tablist">
          <button role="tab" aria-selected={!crop} onClick={() => setCrop(null)} className={clsx("chip min-h-[40px] px-4 border shrink-0", !crop ? "bg-forest text-white border-forest" : "bg-white border-forest-100")}>{t("library.all")}</button>
          {crops.map((c) => (
            <button role="tab" key={c.id} aria-selected={crop === c.id} onClick={() => setCrop(c.id)}
              className={clsx("chip min-h-[40px] px-4 border shrink-0", crop === c.id ? "bg-forest text-white border-forest" : "bg-white border-forest-100")}>
              <span aria-hidden>{CROP_EMOJI[c.id]}</span>{pick(c.names)}
            </button>
          ))}
        </div>
        <ul className="card divide-y divide-forest-50">
          {list.map((d) => (
            <li key={d.id}>
              <Link to={`/library/${d.id}`} className="flex items-center gap-3 p-4 active:bg-forest-50">
                <span className="text-2xl" aria-hidden>{CROP_EMOJI[d.crop_id]}</span>
                <span className="flex-1 min-w-0">
                  <span className="block font-semibold">{pick(d.names)}</span>
                  <span className="block text-sm text-ink-faint italic truncate">{d.pathogen?.scientific_name}</span>
                  <span className="mt-1 inline-block"><VerificationChip status={d.verification.status} /></span>
                </span>
                <ChevronRight className="text-ink-faint" aria-hidden />
              </Link>
            </li>
          ))}
          {!list.length && <li className="p-6 text-center text-ink-soft">—</li>}
        </ul>
      </Page>
    </>
  );
}
