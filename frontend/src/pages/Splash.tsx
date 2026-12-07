import { useEffect } from "react";
import { useNavigate } from "react-router-dom";
import { useI18n } from "@/lib/i18n";
import { useSession } from "@/lib/session";

export default function Splash() {
  const nav = useNavigate();
  const { t, hasChosen } = useI18n();
  const { user, onboarded } = useSession();

  useEffect(() => {
    const next = !hasChosen || !onboarded ? "/onboarding" : !user ? "/login" : "/home";
    // Short pause only on first launch; returning users go straight in.
    const id = setTimeout(() => nav(next, { replace: true }), onboarded ? 0 : 700);
    return () => clearTimeout(id);
  }, [hasChosen, onboarded, user, nav]);

  return (
    <div className="min-h-dvh grid place-items-center bg-forest text-white">
      <div className="text-center space-y-3">
        <img src={`${import.meta.env.BASE_URL}icons/icon.svg`} alt="" className="h-24 w-24 mx-auto rounded-3xl" />
        <h1 className="text-2xl font-bold">{t("app.name")}</h1>
        <p className="text-forest-100">{t("app.tagline")}</p>
      </div>
    </div>
  );
}
