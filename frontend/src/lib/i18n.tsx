import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import en from "@/translations/en.json";

export type Lang = "en" | "kn" | "hi";
export const LANGUAGES: { code: Lang; label: string; english: string }[] = [
  { code: "kn", label: "ಕನ್ನಡ", english: "Kannada" },
  { code: "hi", label: "हिन्दी", english: "Hindi" },
  { code: "en", label: "English", english: "English" },
];

type Dict = Record<string, string>;
export type TKey = keyof typeof en;

// Kannada/Hindi load on demand so English users don't download them.
const loaders: Record<Exclude<Lang, "en">, () => Promise<{ default: Dict }>> = {
  kn: () => import("@/translations/kn.json"),
  hi: () => import("@/translations/hi.json"),
};

const STORAGE_KEY = "ph.lang";

function initialLang(): Lang | null {
  try {
    const v = localStorage.getItem(STORAGE_KEY);
    if (v === "en" || v === "kn" || v === "hi") return v;
  } catch { /* storage blocked */ }
  return null;
}

interface I18nValue {
  lang: Lang;
  hasChosen: boolean;
  setLang: (l: Lang) => void;
  t: (key: TKey, vars?: Record<string, string>) => string;
  /** Pick a localised value from a KB `names` object, falling back to English. */
  pick: (names: Partial<Record<Lang, string | null>> | undefined) => string;
}

const I18nCtx = createContext<I18nValue | null>(null);

export function I18nProvider({ children }: { children: ReactNode }) {
  const stored = initialLang();
  const [lang, setLangState] = useState<Lang>(stored ?? "en");
  const [hasChosen, setHasChosen] = useState(stored !== null);
  const [dict, setDict] = useState<Dict>(en as Dict);

  useEffect(() => {
    document.documentElement.lang = lang;
    if (lang === "en") { setDict(en as Dict); return; }
    let cancelled = false;
    loaders[lang]().then((m) => { if (!cancelled) setDict(m.default); });
    return () => { cancelled = true; };
  }, [lang]);

  const setLang = useCallback((l: Lang) => {
    setLangState(l);
    setHasChosen(true);
    try { localStorage.setItem(STORAGE_KEY, l); } catch { /* ignore */ }
  }, []);

  const t = useCallback<I18nValue["t"]>((key, vars) => {
    let s = dict[key] ?? (en as Dict)[key] ?? key;
    if (vars) for (const [k, v] of Object.entries(vars)) s = s.replace(`{${k}}`, v);
    return s;
  }, [dict]);

  const pick = useCallback<I18nValue["pick"]>((names) => {
    if (!names) return "";
    return names[lang] || names.en || "";
  }, [lang]);

  const value = useMemo(() => ({ lang, hasChosen, setLang, t, pick }), [lang, hasChosen, setLang, t, pick]);
  return <I18nCtx.Provider value={value}>{children}</I18nCtx.Provider>;
}

export function useI18n() {
  const v = useContext(I18nCtx);
  if (!v) throw new Error("useI18n outside I18nProvider");
  return v;
}
