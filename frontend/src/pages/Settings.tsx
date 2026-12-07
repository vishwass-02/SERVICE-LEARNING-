import { Link, useNavigate } from "react-router-dom";
import { ChevronRight, CloudSun, Cpu, History, Languages, LogOut, Palette, ShieldCheck, Trash2, User } from "lucide-react";
import clsx from "clsx";
import { useState, type ReactNode } from "react";
import { LANGUAGES, useI18n } from "@/lib/i18n";
import { useSession } from "@/lib/session";
import { api } from "@/services/api";
import { Card, Page, PageHeader } from "@/components/ui";
import { InstallCard, OnDeviceCard, StorageCard } from "@/components/OfflineCards";
import { currentTheme, setTheme, THEMES, type ThemeId } from "@/lib/theme";

function Row({ to, icon, label }: { to: string; icon: ReactNode; label: string }) {
  return (
    <Link to={to} className="flex items-center gap-3 px-4 min-h-[56px] active:bg-forest-50">
      <span className="text-forest">{icon}</span><span className="flex-1">{label}</span><ChevronRight size={18} className="text-ink-faint" aria-hidden />
    </Link>
  );
}

export default function Settings() {
  const { t, lang, setLang } = useI18n();
  const { user, signOut } = useSession();
  const nav = useNavigate();

  const clear = async () => {
    if (!window.confirm(t("settings.clear_confirm"))) return;
    await api.clearAll();
    nav("/home");
  };

  return (
    <>
      <PageHeader title={t("settings.title")} />
      <Page>
        <Card className="space-y-3">
          <h2 className="flex items-center gap-2 font-semibold"><Languages size={20} className="text-forest" aria-hidden />{t("settings.language")}</h2>
          <div className="grid grid-cols-3 gap-2" role="radiogroup" aria-label={t("settings.language")}>
            {LANGUAGES.map((l) => (
              <button key={l.code} role="radio" aria-checked={lang === l.code} onClick={() => setLang(l.code)}
                className={clsx("min-h-touch rounded-xl border font-semibold", lang === l.code ? "bg-forest text-white border-forest" : "bg-white border-forest-100")}>
                {l.label}
              </button>
            ))}
          </div>
        </Card>

        <ThemeCard />

        <InstallCard />
        <OnDeviceCard />
        <StorageCard />

        <div className="card divide-y divide-forest-50 overflow-hidden">
          <Row to="/history" icon={<History size={20} aria-hidden />} label={t("settings.history")} />
          <Row to="/weather" icon={<CloudSun size={20} aria-hidden />} label={t("settings.weather_alerts")} />
          <Row to="/sensors" icon={<Cpu size={20} aria-hidden />} label={t("settings.sensors")} />
          <Row to="/admin" icon={<ShieldCheck size={20} aria-hidden />} label={t("settings.admin")} />
        </div>

        <Card className="space-y-1">
          <h2 className="flex items-center gap-2 font-semibold"><User size={20} className="text-forest" aria-hidden />{t("settings.profile")}</h2>
          <p className="text-ink-soft">{user?.isGuest ? t("auth.guest") : `${user?.name || "—"} · +91 ${user?.phone}`}</p>
        </Card>

        <div className="space-y-2">
          <button className="btn-secondary w-full" onClick={() => { signOut(); nav("/", { replace: true }); }}><LogOut size={18} aria-hidden />{t("auth.sign_out")}</button>
          <button className="btn w-full text-danger border border-danger-bg bg-white" onClick={clear}><Trash2 size={18} aria-hidden />{t("settings.clear")}</button>
        </div>

        <p className="text-center text-xs text-ink-faint">{t("app.name")} · {t("settings.version")} 0.9.0 (Phase 9)</p>
      </Page>
    </>
  );
}

/** Colour theme picker: each swatch shows the theme's main colour on its background colour. */
function ThemeCard() {
  const { t } = useI18n();
  const [cur, setCur] = useState<ThemeId>(currentTheme());
  return (
    <Card className="space-y-3">
      <h2 className="flex items-center gap-2 font-semibold"><Palette size={20} className="text-forest" aria-hidden />{t("settings.theme")}</h2>
      <div className="grid grid-cols-2 gap-2" role="radiogroup" aria-label={t("settings.theme")}>
        {THEMES.map((th) => (
          <button key={th.id} role="radio" aria-checked={cur === th.id} onClick={() => { setTheme(th.id); setCur(th.id); }}
            className={clsx("flex items-center gap-2.5 rounded-xl border-2 p-2 text-left text-sm font-semibold min-h-touch",
              cur === th.id ? "border-forest" : "border-transparent bg-white/70")}>
            <span className="relative h-8 w-8 shrink-0 rounded-lg overflow-hidden ring-1 ring-black/10" style={{ background: th.swatch[1] }} aria-hidden>
              <span className="absolute inset-y-0 left-0 w-1/2" style={{ background: th.swatch[0] }} />
            </span>
            {t(`theme.${th.id}` as const)}
          </button>
        ))}
      </div>
    </Card>
  );
}
