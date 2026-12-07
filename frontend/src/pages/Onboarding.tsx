import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { Camera, CloudSun, SearchCheck, Check } from "lucide-react";
import clsx from "clsx";
import { LANGUAGES, useI18n } from "@/lib/i18n";
import { useSession } from "@/lib/session";

/** Step 0 = language (FR-1), steps 1–3 = three short intro cards. */
export default function Onboarding() {
  const { t, lang, setLang } = useI18n();
  const { finishOnboarding, user } = useSession();
  const nav = useNavigate();
  const [step, setStep] = useState(0);

  const slides = [
    { Icon: Camera, title: t("onboard.p1_title"), body: t("onboard.p1_body") },
    { Icon: SearchCheck, title: t("onboard.p2_title"), body: t("onboard.p2_body") },
    { Icon: CloudSun, title: t("onboard.p3_title"), body: t("onboard.p3_body") },
  ];

  const done = () => { finishOnboarding(); nav(user ? "/home" : "/login", { replace: true }); };

  return (
    <div className="min-h-dvh flex flex-col px-5 pt-safe pb-safe max-w-md mx-auto">
      {step === 0 ? (
        <div className="flex-1 flex flex-col justify-center gap-6 py-10">
          <img src={`${import.meta.env.BASE_URL}icons/icon.svg`} alt="" className="h-16 w-16 rounded-2xl" />
          <h1 className="text-2xl font-bold">{t("onboard.choose_language")}</h1>
          <div className="space-y-3" role="radiogroup" aria-label={t("onboard.choose_language")}>
            {LANGUAGES.map((l) => (
              <button
                key={l.code}
                role="radio"
                aria-checked={lang === l.code}
                onClick={() => setLang(l.code)}
                className={clsx(
                  "w-full card min-h-[64px] px-5 flex items-center justify-between text-left",
                  lang === l.code && "border-2 border-forest bg-forest-50",
                )}
              >
                <span>
                  <span className="block text-xl font-semibold">{l.label}</span>
                  {l.label !== l.english && <span className="text-sm text-ink-faint">{l.english}</span>}
                </span>
                {lang === l.code && <Check className="text-forest" aria-hidden />}
              </button>
            ))}
          </div>
        </div>
      ) : (
        <div className="flex-1 flex flex-col justify-center items-center text-center gap-5 py-10">
          {(() => { const S = slides[step - 1]; return (
            <>
              <div className="h-28 w-28 rounded-full bg-forest-50 grid place-items-center text-forest"><S.Icon size={52} aria-hidden /></div>
              <h1 className="text-2xl font-bold">{S.title}</h1>
              <p className="text-lg text-ink-soft max-w-xs">{S.body}</p>
            </>
          ); })()}
          <div className="flex gap-2" aria-hidden>
            {slides.map((_, i) => <span key={i} className={clsx("h-2 rounded-full", i === step - 1 ? "w-6 bg-forest" : "w-2 bg-forest-100")} />)}
          </div>
        </div>
      )}
      <div className="py-6 space-y-2">
        <button className="btn-primary w-full text-lg" onClick={() => (step < 3 ? setStep(step + 1) : done())}>
          {step === 0 ? t("common.continue") : step < 3 ? t("onboard.next") : t("onboard.get_started")}
        </button>
        {step > 0 && step < 3 && <button className="btn-ghost w-full" onClick={done}>{t("onboard.get_started")}</button>}
      </div>
    </div>
  );
}
