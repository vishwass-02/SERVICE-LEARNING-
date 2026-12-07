import { useState, type FormEvent } from "react";
import { useNavigate } from "react-router-dom";
import { Loader2 } from "lucide-react";
import { useI18n } from "@/lib/i18n";
import { useSession } from "@/lib/session";
import { AUTH_MODE, sendOtp, verify } from "@/lib/auth";
import { ApiError } from "@/services/types";
import { Notice } from "@/components/ui";

export default function Login() {
  const { t } = useI18n();
  const { signIn } = useSession();
  const nav = useNavigate();
  const [name, setName] = useState("");
  const [phone, setPhone] = useState("");
  const [code, setCode] = useState("");
  const [step, setStep] = useState<"phone" | "code">("phone");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  const digits = () => phone.replace(/\D/g, "").replace(/^91(?=\d{10}$)/, "");

  const finish = (token?: string) => {
    signIn({ name: name.trim(), phone: digits(), isGuest: false, token });
    nav("/home", { replace: true });
  };

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    const d = digits();
    if (!/^[6-9]\d{9}$/.test(d)) { setErr(t("auth.phone_invalid")); return; }
    if (AUTH_MODE === "none") { finish(); return; }
    setBusy(true); setErr(null);
    try {
      if (AUTH_MODE === "supabase" && step === "phone") { await sendOtp(d); setStep("code"); return; }
      const s = await verify(d, AUTH_MODE === "supabase" ? code.trim() : null, name.trim());
      finish(s.token);
    } catch (e) {
      setErr(e instanceof ApiError && e.code === "NETWORK" ? t("common.offline_banner")
        : e instanceof ApiError && e.code === "OTP_INVALID" ? t("auth.code_invalid") : t("auth.failed"));
    } finally {
      setBusy(false);
    }
  };

  const guest = () => { signIn({ name: "", phone: "", isGuest: true }); nav("/home", { replace: true }); };

  return (
    <div className="min-h-dvh flex flex-col justify-center px-5 py-10 max-w-md mx-auto pt-safe">
      <img src={`${import.meta.env.BASE_URL}icons/icon.svg`} alt="" className="h-14 w-14 rounded-2xl mb-6" />
      <h1 className="text-2xl font-bold mb-6">{t("auth.title")}</h1>
      <form onSubmit={submit} className="space-y-4" noValidate>
        {step === "phone" ? (
          <>
            <label className="block space-y-1.5">
              <span className="label">{t("auth.name")}</span>
              <input className="input" value={name} onChange={(e) => setName(e.target.value)} autoComplete="name" />
            </label>
            <label className="block space-y-1.5">
              <span className="label">{t("auth.phone")}</span>
              <div className="flex gap-2">
                <span className="input w-16 grid place-items-center text-ink-soft shrink-0" aria-hidden>+91</span>
                <input className="input" inputMode="numeric" autoComplete="tel-national" maxLength={14}
                  value={phone} onChange={(e) => { setPhone(e.target.value); setErr(null); }}
                  aria-invalid={!!err} aria-describedby={err ? "login-err" : undefined} />
              </div>
            </label>
          </>
        ) : (
          <label className="block space-y-1.5">
            <span className="label">{t("auth.code")}</span>
            <input className="input text-center text-2xl tracking-[0.5em]" inputMode="numeric" autoComplete="one-time-code"
              maxLength={6} value={code} onChange={(e) => setCode(e.target.value.replace(/\D/g, ""))} autoFocus />
            <span className="text-sm text-ink-soft">{t("auth.otp_sent", { phone: "+91 " + digits() })}</span>
          </label>
        )}
        {err && <p id="login-err" className="text-sm text-danger" role="alert">{err}</p>}
        <button className="btn-primary w-full text-lg" type="submit" disabled={busy || (step === "code" && code.length < 6)}>
          {busy && <Loader2 className="animate-spin" size={20} aria-hidden />}
          {step === "code" ? t("auth.verify") : t("auth.continue")}
        </button>
        {step === "code" && <button type="button" className="btn-ghost w-full" onClick={() => { setStep("phone"); setCode(""); }}>{t("common.back")}</button>}
      </form>
      {AUTH_MODE === "none" && (
        <>
          <button className="btn-ghost w-full mt-3" onClick={guest}>{t("auth.guest")}</button>
          <div className="mt-6"><Notice tone="demo">{t("auth.demo_note")}</Notice></div>
        </>
      )}
      {AUTH_MODE === "dev" && <div className="mt-6"><Notice tone="demo">{t("auth.dev_note")}</Notice></div>}
    </div>
  );
}
