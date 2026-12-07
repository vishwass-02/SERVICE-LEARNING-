/**
 * Native (Android/iOS app) features via Capacitor. Every function here is used only when `isNative()` is true;
 * the website keeps using the browser APIs. Plugins are imported lazily so the website's bundle doesn't carry them.
 *
 * Why native versions are needed inside the app:
 *  - camera: the system camera app is more reliable than getUserMedia in a WebView and handles rotation
 *  - location: permission prompts go through Android, not the WebView
 *  - speech: Android's WebView has no Web Speech API, so Listen and voice navigation use the phone's own
 *    text-to-speech and speech recognition (which also work offline when the language pack is downloaded)
 */
import { Capacitor } from "@capacitor/core";
import { currentTheme, THEMES } from "./theme";

export const isNative = () => Capacitor.isNativePlatform();
export const nativePlatform = () => Capacitor.getPlatform();   // "android" | "ios" | "web"

/** Address printed into QR labels. In the app the page origin is https://localhost, which no other phone can
 *  open, so labels use the public website (VITE_PUBLIC_WEB_URL) when set. */
export function publicOrigin(): string {
  const configured = (import.meta.env.VITE_PUBLIC_WEB_URL as string | undefined)?.replace(/\/$/, "");
  return configured || window.location.origin;
}
export const qrOriginMissing = () => isNative() && !import.meta.env.VITE_PUBLIC_WEB_URL;

const cancelled = (e: unknown) => /cancel/i.test(String((e as { message?: string })?.message ?? e));

async function toBlob(webPath?: string): Promise<Blob | null> {
  if (!webPath) return null;
  return (await fetch(webPath)).blob();
}

/** Rear camera via the system camera. null = the farmer cancelled. */
export async function nativeTakePhoto(): Promise<Blob | null> {
  const { Camera } = await import("@capacitor/camera");
  try {
    const r = await Camera.takePhoto({ quality: 90, targetWidth: 1600, targetHeight: 1600, correctOrientation: true,
                                       editable: "no", saveToGallery: false });
    return await toBlob(r.webPath);
  } catch (e) { if (cancelled(e)) return null; throw e; }
}

export async function nativePickPhoto(): Promise<Blob | null> {
  const { Camera, MediaTypeSelection } = await import("@capacitor/camera");
  try {
    const r = await Camera.chooseFromGallery({ mediaType: MediaTypeSelection.Photo, allowMultipleSelection: false });
    return await toBlob(r.results[0]?.webPath);
  } catch (e) { if (cancelled(e)) return null; throw e; }
}

export async function nativeLocation(): Promise<{ lat: number; lon: number }> {
  const { Geolocation } = await import("@capacitor/geolocation");
  const p = await Geolocation.getCurrentPosition({ enableHighAccuracy: false, timeout: 15000, maximumAge: 600000 });
  return { lat: p.coords.latitude, lon: p.coords.longitude };
}

// ------------------------------------------------------------------ speech
export async function nativeTtsSupports(bcp47: string): Promise<boolean> {
  const { TextToSpeech } = await import("@capacitor-community/text-to-speech");
  try { return (await TextToSpeech.isLanguageSupported({ lang: bcp47 })).supported; } catch { return false; }
}

let speakRun = 0;
/** Speaks the parts in order, each in its own language; a later call or nativeStop() cuts it short. */
export async function nativeSpeak(parts: { text: string; lang: string }[], onEnd: () => void) {
  const { TextToSpeech } = await import("@capacitor-community/text-to-speech");
  const run = ++speakRun;
  try {
    for (const p of parts) {
      if (run !== speakRun) return;
      await TextToSpeech.speak({ text: p.text, lang: p.lang, rate: 0.95 });
    }
  } catch { /* stopped or engine error */ } finally { if (run === speakRun) onEnd(); }
}
export async function nativeStop() {
  speakRun++;
  const { TextToSpeech } = await import("@capacitor-community/text-to-speech");
  await TextToSpeech.stop().catch(() => undefined);
}

/** One spoken phrase → up to 5 transcripts. Throws "unavailable" / "denied" so the UI can explain. */
export async function nativeListen(bcp47: string): Promise<string[]> {
  const { SpeechRecognition } = await import("@capacitor-community/speech-recognition");
  if (!(await SpeechRecognition.available()).available) throw new Error("unavailable");
  const perm = await SpeechRecognition.requestPermissions();
  if (perm.speechRecognition !== "granted") throw new Error("denied");
  const r = await SpeechRecognition.start({ language: bcp47, maxResults: 5, partialResults: false, popup: false });
  return r.matches ?? [];
}

// ------------------------------------------------------------------ app shell
/** Android back button, status bar colour, splash screen. Returns a cleanup function. */
export async function initNativeShell(opts: { back: () => void; atRoot: () => boolean }): Promise<() => void> {
  const [{ App }, { StatusBar, Style }, { SplashScreen }] = await Promise.all([
    import("@capacitor/app"), import("@capacitor/status-bar"), import("@capacitor/splash-screen"),
  ]);
  const h = await App.addListener("backButton", ({ canGoBack }) => {
    if (opts.atRoot() || !canGoBack) void App.exitApp();
    else opts.back();
  });
  await StatusBar.setStyle({ style: Style.Dark }).catch(() => undefined);
  const paint = () => {
    const c = THEMES.find((x) => x.id === currentTheme())!.statusBar;
    if (nativePlatform() === "android") void StatusBar.setBackgroundColor({ color: c }).catch(() => undefined);
  };
  paint();
  window.addEventListener("ph:theme", paint);
  await SplashScreen.hide().catch(() => undefined);
  return () => { void h.remove(); window.removeEventListener("ph:theme", paint); };
}
