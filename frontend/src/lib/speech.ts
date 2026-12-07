/** Text-to-speech and speech recognition wrappers (Phase 9). Both depend on what the phone/browser provides:
 *  Kannada and Hindi voices exist on most Android phones with Google's speech services, but not everywhere,
 *  so callers check `voiceFor(lang)` and explain when it's missing instead of reading Kannada with an English voice. */
import type { Lang } from "./i18n";

export const BCP47: Record<Lang, string> = { en: "en-IN", kn: "kn-IN", hi: "hi-IN" };

export const ttsSupported = () => typeof window !== "undefined" && "speechSynthesis" in window;

export function voices(): Promise<SpeechSynthesisVoice[]> {
  if (!ttsSupported()) return Promise.resolve([]);
  const now = speechSynthesis.getVoices();
  if (now.length) return Promise.resolve(now);
  return new Promise((res) => {   // Chrome loads the list asynchronously
    const done = () => res(speechSynthesis.getVoices());
    speechSynthesis.addEventListener("voiceschanged", done, { once: true });
    setTimeout(done, 1500);
  });
}

export async function voiceFor(lang: Lang): Promise<SpeechSynthesisVoice | null> {
  const all = await voices();
  const want = BCP47[lang].toLowerCase(), base = want.slice(0, 2);
  return all.find((v) => v.lang.toLowerCase().replace("_", "-") === want)
    ?? all.find((v) => v.lang.toLowerCase().startsWith(base)) ?? null;
}

/** Which language a sentence is written in, by script: the knowledge base's disease details are still English-only,
 *  so a Kannada page mixes Kannada UI text with English content. */
export function scriptLang(s: string): Lang | null {
  if (/[\u0C80-\u0CFF]/.test(s)) return "kn";
  if (/[\u0900-\u097F]/.test(s)) return "hi";
  if (/[A-Za-z]{2,}/.test(s)) return "en";
  return null;   // digits / symbols only: skip
}

/** Each sentence is read by the voice for its own script (Kannada voice for Kannada, English voice for English).
 *  Sentences in a script the phone has no voice for are skipped rather than mispronounced. */
/** Sentences with the language each is written in (some engines stop after ~15 s of one long utterance). */
export function sentences(text: string): { text: string; lang: Lang }[] {
  return text.split(/(?<=[.!?।])\s+|\n+/).map((s) => s.trim())
    .flatMap((s) => { const l = s && scriptLang(s); return l ? [{ text: s, lang: l }] : []; });
}

export function speak(text: string, voiceByLang: Partial<Record<Lang, SpeechSynthesisVoice>>, onEnd: () => void) {
  speechSynthesis.cancel();
  const parts = sentences(text).map(({ text: s, lang: l }) => ({ s, v: voiceByLang[l] })).filter((x) => x.v);
  if (!parts.length) { onEnd(); return; }
  parts.forEach(({ s: p, v }, i) => {
    const voice = v!;
    const u = new SpeechSynthesisUtterance(p);
    u.voice = voice; u.lang = voice.lang; u.rate = 0.95;
    if (i === parts.length - 1) { u.onend = onEnd; u.onerror = onEnd; }
    speechSynthesis.speak(u);
  });
}

export const stopSpeaking = () => { if (ttsSupported()) speechSynthesis.cancel(); };

type Recognition = { lang: string; interimResults: boolean; maxAlternatives: number; start(): void; abort(): void;
  onresult: ((e: { results: ArrayLike<ArrayLike<{ transcript: string }>> }) => void) | null;
  onerror: ((e: { error: string }) => void) | null; onend: (() => void) | null };

export function recognizer(): Recognition | null {
  const W = window as unknown as { SpeechRecognition?: new () => Recognition; webkitSpeechRecognition?: new () => Recognition };
  const C = W.SpeechRecognition ?? W.webkitSpeechRecognition;
  return C ? new C() : null;
}
export const recognitionSupported = () =>
  typeof window !== "undefined" && ("SpeechRecognition" in window || "webkitSpeechRecognition" in window);
