import { useEffect, useRef, useState, type RefObject } from "react";
import { useNavigate } from "react-router-dom";
import { Mic, Square, Volume2 } from "lucide-react";
import clsx from "clsx";
import { useI18n } from "@/lib/i18n";
import { BCP47, recognitionSupported, recognizer, sentences, speak, stopSpeaking, ttsSupported, voiceFor } from "@/lib/speech";
import { isNative, nativeListen, nativeSpeak, nativeStop, nativeTtsSupports } from "@/lib/native";
import { matchCommand } from "@/lib/voiceCommands";
import { useOnline } from "@/hooks/useOnline";

/** Visible text of `el` without buttons, inputs, icons or anything marked data-noread (laid out off-screen so
 *  innerText keeps line breaks between blocks, which the speech engine uses as pauses). */
function readableText(el: HTMLElement | null): string {
  if (!el) return "";
  const c = el.cloneNode(true) as HTMLElement;
  c.querySelectorAll("button, input, textarea, select, svg, img, [data-noread], [aria-hidden=true], .sr-only, details:not([open]) > :not(summary)").forEach((n) => n.remove());
  Object.assign(c.style, { position: "absolute", left: "-10000px", top: "0", width: `${el.clientWidth || 360}px` });
  document.body.appendChild(c);
  const text = c.innerText;
  c.remove();
  return text.replace(/\n{2,}/g, "\n").trim();
}

/** Reads aloud exactly what's on screen in `target`, in the app's language. */
export function ListenButton({ target, className }: { target: RefObject<HTMLElement>; className?: string }) {
  const { t, lang } = useI18n();
  const [state, setState] = useState<"idle" | "speaking" | "novoice">("idle");
  const stop = () => { if (isNative()) void nativeStop(); else stopSpeaking(); };
  useEffect(() => () => stop(), []);   // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { stop(); setState("idle"); }, [lang]);   // eslint-disable-line react-hooks/exhaustive-deps
  if (!isNative() && !ttsSupported()) return null;

  const toggle = async () => {
    if (state === "speaking") { stop(); setState("idle"); return; }
    if (isNative()) {                         // the phone's own text-to-speech (Android WebView has none)
      if (!(await nativeTtsSupports(BCP47[lang]))) { setState("novoice"); return; }
      const enOk = lang === "en" || (await nativeTtsSupports(BCP47.en));
      const parts = sentences(readableText(target.current))
        .filter((p) => p.lang === lang || (p.lang === "en" && enOk)).map((p) => ({ text: p.text, lang: BCP47[p.lang] }));
      setState("speaking");
      void nativeSpeak(parts, () => setState("idle"));
      return;
    }
    const v = await voiceFor(lang);
    if (!v) { setState("novoice"); return; }
    const text = readableText(target.current);
    const en = lang === "en" ? v : await voiceFor("en");
    setState("speaking");
    speak(text, { [lang]: v, ...(en ? { en } : {}) }, () => setState("idle"));
  };
  return (
    <div className={clsx("space-y-1", className)}>
      <button type="button" onClick={toggle} className="btn-secondary min-h-[44px] px-4" aria-pressed={state === "speaking"} data-testid="listen">
        {state === "speaking" ? <Square size={18} aria-hidden /> : <Volume2 size={18} aria-hidden />}
        {state === "speaking" ? t("voice.stop") : t("voice.listen")}
      </button>
      {state === "novoice" && <p className="text-xs text-warn" role="status">{t("voice.no_voice")}</p>}
    </div>
  );
}

/** "Say where to go": Scan, My plants, Weather, Disease risk, History, Library. Needs internet in Chrome. */
export function VoiceNavButton({ variant = "default" }: { variant?: "default" | "hero" }) {
  const { t, lang } = useI18n();
  const nav = useNavigate();
  const online = useOnline();
  const [state, setState] = useState<"idle" | "listening" | "missed" | "error">("idle");
  const [heard, setHeard] = useState("");
  const rec = useRef<ReturnType<typeof recognizer>>(null);
  useEffect(() => () => rec.current?.abort(), []);
  if (!(isNative() || recognitionSupported()) || !online) return null;

  const handle = (alts: string[]) => {
    setHeard(alts[0] ?? "");
    const dest = matchCommand(alts);
    if (dest) { setState("idle"); nav(dest); } else setState("missed");
  };
  const start = () => {
    if (isNative()) {                         // Android's speech recognizer
      setState("listening"); setHeard("");
      nativeListen(BCP47[lang]).then(handle).catch(() => setState("error"));
      return;
    }
    const r = recognizer();
    if (!r) return;
    rec.current = r;
    r.lang = BCP47[lang]; r.interimResults = false; r.maxAlternatives = 5;
    r.onresult = (e) => {
      const alts = Array.from(e.results[0] ?? []).map((a) => a.transcript);
      setHeard(alts[0] ?? "");
      const dest = matchCommand(alts);
      if (dest) { setState("idle"); nav(dest); } else setState("missed");
    };
    r.onerror = (e) => setState(e.error === "no-speech" ? "missed" : "error");
    r.onend = () => setState((s) => (s === "listening" ? "missed" : s));
    setState("listening"); setHeard("");
    r.start();
  };
  const hero = variant === "hero";
  return (
    <div className="space-y-1">
      <button type="button" onClick={state === "listening" ? () => rec.current?.abort() : start} data-testid="voice-nav"
        aria-label={hero && state !== "listening" ? t("voice.say_where") : undefined}
        className={hero
          ? clsx("pill-btn w-full border-2 border-white/90 text-white", state === "listening" && "bg-white/15")
          : clsx("btn-secondary w-full min-h-[48px]", state === "listening" && "ring-2 ring-forest")}>
        <Mic size={hero ? 24 : 20} aria-hidden className={state === "listening" ? "animate-pulse" : ""} />
        {state === "listening" ? t("voice.listening") : hero ? t("home.use_voice") : t("voice.say_where")}
      </button>
      {state === "missed" && <p className={clsx("text-sm", hero ? "text-white/85" : "text-ink-soft")} role="status">{heard ? t("voice.heard", { text: heard }) + " " : ""}{t("voice.try")}</p>}
      {state === "error" && <p className={clsx("text-sm", hero ? "text-white/85" : "text-warn")} role="status">{t("voice.error")}</p>}
    </div>
  );
}
