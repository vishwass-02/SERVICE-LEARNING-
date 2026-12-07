import { useEffect, useState } from "react";
import { Smartphone } from "lucide-react";
import QRCode from "qrcode";
import { useI18n } from "@/lib/i18n";
import { isNative } from "@/lib/native";

/** Public HTTPS address of the hosted demo (set at build time). Works on any connection: Wi-Fi or mobile data. */
/** Computers (mouse/trackpad). Phones and tablets have a coarse pointer with no hover, so the card hides there. */
const PC_QUERY = "(hover: hover) and (pointer: fine)";
/** Where a phone should go: the build-time address, or, on a deployed website (Vercel etc.), this site itself. */
const hosted = window.location.protocol === "https:" && !["localhost", "127.0.0.1"].includes(window.location.hostname) && !import.meta.env.VITE_ARTIFACT;
const PUBLIC_URL = (import.meta.env.VITE_PUBLIC_URL as string | undefined)?.trim() || (hosted ? window.location.origin : "");

/** "Open on your phone" card, for computers only (mouse/trackpad devices; never inside the Android app).
 *  The QR points at the public address when there is one, so it works on any connection.
 *  When the app is served from this PC (plant-health-demo/serve.ps1) the same-Wi-Fi address is listed too. */
export default function PhoneLinkCard() {
  const { t } = useI18n();
  const [wide, setWide] = useState(() => window.matchMedia(PC_QUERY).matches);
  const [lan, setLan] = useState<string | null>(null);
  const [qr, setQr] = useState<string | null>(null);
  const url = PUBLIC_URL || lan;

  useEffect(() => {
    const mq = window.matchMedia(PC_QUERY);
    const on = () => setWide(mq.matches);
    mq.addEventListener("change", on);
    return () => mq.removeEventListener("change", on);
  }, []);

  useEffect(() => {
    if (!["localhost", "127.0.0.1"].includes(window.location.hostname)) return;
    let gone = false;
    fetch("/__lan", { cache: "no-store" })
      .then((r) => (r.headers.get("content-type")?.includes("json") ? r.json() : null))
      .then((d: { urls?: string[] | string } | null) => {
        const u = d && (Array.isArray(d.urls) ? d.urls[0] : d.urls);
        if (u && !gone) setLan(u);
      })
      .catch(() => undefined);
    return () => { gone = true; };
  }, []);

  useEffect(() => {
    if (!url) return;
    let gone = false;
    QRCode.toDataURL(url, { margin: 2, width: 480, errorCorrectionLevel: "M" }).then((q) => !gone && setQr(q)).catch(() => undefined);
    return () => { gone = true; };
  }, [url]);

  if (isNative() || !wide || !url || !qr) return null;
  return (
    <section className="card p-4 flex items-center gap-4" aria-labelledby="phone-link-title" data-testid="phone-link">
      <img src={qr} alt={t("phone.qr_alt", { url })} className="h-44 w-44 shrink-0 rounded-xl bg-white" style={{ imageRendering: "pixelated" }} />
      <div className="min-w-0 space-y-1.5">
        <h2 id="phone-link-title" className="flex items-center gap-1.5 text-lg font-extrabold text-ink"><Smartphone size={20} className="text-forest" aria-hidden />{t("phone.title")}</h2>
        <p className="text-sm text-ink-soft">{t(PUBLIC_URL ? "phone.body_any" : "phone.body")}</p>
        <p className="font-mono text-sm font-semibold text-forest break-all">{url}</p>
        {PUBLIC_URL.includes("claude.ai") ? <p className="text-xs text-ink-faint">{t("phone.signin")}</p> : PUBLIC_URL ? null : <p className="text-xs text-ink-faint">{t("phone.firewall")}</p>}
        {PUBLIC_URL && lan && <p className="text-xs text-ink-faint">{t("phone.lan_too", { url: lan })}</p>}
      </div>
    </section>
  );
}
