import { useMemo, useRef, useState, type KeyboardEvent, type PointerEvent } from "react";
import { useI18n } from "@/lib/i18n";
import { getDisease } from "@/lib/kb";
import type { TrendPoint } from "@/services/types";
import { formatDate } from "./ui";
import { themeColor } from "@/lib/theme";

/**
 * Severity over time for one plant (single series → no legend; the title names it).
 * Marks: 2px line, ≥8px dots with a 2px surface ring, 10% area wash, hairline grid, value label on the latest point only.
 * Hover/touch/keyboard: crosshair snaps to the nearest scan; tooltip shows value first. A table view carries every value.
 */
const W = 340, H = 180, PAD = { l: 34, r: 58, t: 14, b: 26 };
const GRID = "#E5E2DC", MUTED = "#7A7F7A";

export default function SeverityTrend({ points, interactive = true }: { points: TrendPoint[]; interactive?: boolean }) {
  const { t, pick, lang } = useI18n();
  const [active, setActive] = useState<number | null>(null);
  const INK = themeColor("--brand");   // the series wears the theme's main colour
  const [table, setTable] = useState(false);
  const svgRef = useRef<SVGSVGElement>(null);
  const data = useMemo(() => points.filter((p) => p.severity_pct != null)
    .map((p) => ({ ...p, x: new Date(p.captured_at).getTime(), y: p.severity_pct as number })), [points]);

  if (data.length < 2) return <p className="text-sm text-ink-soft">{t("trend.need_two")}</p>;

  const x0 = data[0].x, x1 = data[data.length - 1].x === x0 ? x0 + 86_400_000 : data[data.length - 1].x;
  const yMax = Math.max(30, Math.ceil((Math.max(...data.map((d) => d.y)) + 5) / 10) * 10);
  const sx = (x: number) => PAD.l + ((x - x0) / (x1 - x0)) * (W - PAD.l - PAD.r);
  const sy = (y: number) => H - PAD.b - (y / yMax) * (H - PAD.t - PAD.b);
  const path = data.map((d, i) => `${i ? "L" : "M"}${sx(d.x).toFixed(1)},${sy(d.y).toFixed(1)}`).join(" ");
  const area = `${path} L${sx(data[data.length - 1].x).toFixed(1)},${sy(0)} L${sx(data[0].x).toFixed(1)},${sy(0)} Z`;
  const ticks = Array.from({ length: yMax / 10 + 1 }, (_, i) => i * 10).filter((v) => yMax <= 50 || v % 20 === 0);
  const short = (iso: string) => new Date(iso).toLocaleDateString(lang === "kn" ? "kn-IN" : lang === "hi" ? "hi-IN" : "en-IN", { day: "numeric", month: "short" });
  const last = data[data.length - 1];

  const nearest = (clientX: number) => {
    const r = svgRef.current!.getBoundingClientRect();
    const px = ((clientX - r.left) / r.width) * W;
    let best = 0;
    data.forEach((d, i) => { if (Math.abs(sx(d.x) - px) < Math.abs(sx(data[best].x) - px)) best = i; });
    return best;
  };
  const onMove = (e: PointerEvent) => interactive && setActive(nearest(e.clientX));
  const onKey = (e: KeyboardEvent) => {
    if (e.key === "ArrowRight") setActive((a) => Math.min((a ?? -1) + 1, data.length - 1));
    else if (e.key === "ArrowLeft") setActive((a) => Math.max((a ?? data.length) - 1, 0));
    else if (e.key === "Escape") setActive(null);
  };
  const a = active != null ? data[active] : null;

  return (
    <div className="space-y-2">
      {table ? (
        <table className="w-full text-sm">
          <thead><tr className="text-left text-ink-faint"><th className="py-1 font-medium">{t("trend.date")}</th><th className="font-medium">{t("trend.result")}</th><th className="text-right font-medium">{t("trend.damage")}</th></tr></thead>
          <tbody>
            {points.map((p) => (
              <tr key={p.scan_id} className="border-t border-forest-50">
                <td className="py-1.5">{formatDate(p.captured_at, lang)}</td>
                <td>{p.disease_id ? pick(getDisease(p.disease_id)?.names) : t("status.uncertain")}</td>
                <td className="text-right tabular-nums">{p.severity_pct == null ? "—" : `${p.severity_pct < 1 ? "<1" : Math.round(p.severity_pct)}%`}</td>
              </tr>
            ))}
          </tbody>
        </table>
      ) : (
        <div className="relative">
          <svg ref={svgRef} viewBox={`0 0 ${W} ${H}`} className="w-full h-auto touch-none select-none" role="img" aria-label={t("trend.chart_label")}
            tabIndex={interactive ? 0 : -1} onPointerMove={onMove} onPointerDown={onMove} onPointerLeave={() => setActive(null)} onKeyDown={onKey}>
            {ticks.map((v) => (
              <g key={v}>
                <line x1={PAD.l} x2={W - PAD.r} y1={sy(v)} y2={sy(v)} stroke={GRID} strokeWidth={1} />
                <text x={PAD.l - 6} y={sy(v) + 3.5} textAnchor="end" fontSize="10" fill={MUTED}>{v}%</text>
              </g>
            ))}
            {/* provisional band edges (5%, 25%) as hairlines; band names sit in the middle of each band */}
            {[5, 25].map((v) => <line key={`e${v}`} x1={PAD.l} x2={W - PAD.r} y1={sy(v)} y2={sy(v)} stroke="#C9D6CD" strokeWidth={1} />)}
            {([[2.5, "low"], [15, "moderate"], [(25 + yMax) / 2, "high"]] as const).map(([v, b]) => (
              <text key={b} x={W - PAD.r + 4} y={sy(v) + 3.5} fontSize="9" fill={MUTED}>{t(`severity.${b}` as const)}</text>
            ))}
            <path d={area} fill={INK} opacity={0.1} />
            <path d={path} fill="none" stroke={INK} strokeWidth={2} strokeLinejoin="round" strokeLinecap="round" />
            {a && <line x1={sx(a.x)} x2={sx(a.x)} y1={PAD.t} y2={H - PAD.b} stroke={MUTED} strokeWidth={1} />}
            {data.map((d, i) => (
              <circle key={d.scan_id} cx={sx(d.x)} cy={sy(d.y)} r={active === i ? 5.5 : 4.5} fill={INK} stroke="#fff" strokeWidth={2} />
            ))}
            <text x={sx(last.x)} y={sy(last.y) - 10} textAnchor="end" fontSize="11" fontWeight="600" fill="#18251C">
              {last.y < 1 ? "<1" : Math.round(last.y)}%
            </text>
            <text x={sx(data[0].x)} y={H - 8} fontSize="10" fill={MUTED}>{short(data[0].captured_at)}</text>
            <text x={sx(last.x)} y={H - 8} fontSize="10" fill={MUTED} textAnchor="end">{short(last.captured_at)}</text>
          </svg>
          {a && (
            <div className="pointer-events-none absolute top-0 rounded-lg bg-white border border-forest-100 shadow px-2.5 py-1.5 text-xs"
              style={{ left: `${Math.min(Math.max((sx(a.x) / W) * 100, 18), 72)}%`, transform: "translateX(-50%)" }} role="status">
              <p className="text-sm font-bold tabular-nums">{a.y < 1 ? "<1" : a.y.toFixed(a.y < 10 ? 1 : 0)}%</p>
              <p className="text-ink-soft">{formatDate(a.captured_at, lang)}</p>
              {a.disease_id && <p className="text-ink-soft">{pick(getDisease(a.disease_id)?.names)}</p>}
            </div>
          )}
        </div>
      )}
      <div className="flex items-center justify-between gap-2">
        <p className="text-xs text-ink-faint">{t("trend.caveat")}</p>
        <button className="text-xs font-semibold text-forest underline shrink-0 min-h-[32px]" onClick={() => setTable(!table)}>
          {table ? t("trend.show_chart") : t("trend.show_table")}
        </button>
      </div>
    </div>
  );
}
