import { NavLink, Outlet } from "react-router-dom";
import { BookOpen, Camera, Home, Menu, Sprout, WifiOff } from "lucide-react";
import clsx from "clsx";
import { useEffect, useState } from "react";
import { useI18n } from "@/lib/i18n";
import { useOnline } from "@/hooks/useOnline";
import { api, SYNCED_EVENT } from "@/services/api";
import { formatDateTime } from "./ui";

const PREFETCH_EVERY_MS = 10 * 60_000;
let lastPrefetch = 0;

/** Bottom navigation layout (SRS §6.1). Also syncs pending offline scans when the network returns. */
export default function AppShell() {
  const { t, lang } = useI18n();
  const online = useOnline();
  const [pending, setPending] = useState(0);
  const [updated, setUpdated] = useState<string | null>(null);

  useEffect(() => {
    if (!online) return;
    void api.syncPending().then(() => {
      if (Date.now() - lastPrefetch > PREFETCH_EVERY_MS) { lastPrefetch = Date.now(); void api.prefetch(); }
    });
  }, [online]);

  // keep the banner's counts current: on connectivity change, after a sync, and every 15 s while offline
  useEffect(() => {
    const refresh = () => { void api.pendingCount().then(setPending); void api.lastUpdated().then(setUpdated); };
    refresh();
    window.addEventListener(SYNCED_EVENT, refresh);
    const timer = online ? undefined : window.setInterval(refresh, 15_000);
    return () => { window.removeEventListener(SYNCED_EVENT, refresh); if (timer) window.clearInterval(timer); };
  }, [online]);

  const items = [
    { to: "/home", label: t("nav.home"), Icon: Home },
    { to: "/plants", label: t("nav.plants"), Icon: Sprout },
    { to: "/scan", label: t("nav.scan"), Icon: Camera, },
    { to: "/library", label: t("nav.library"), Icon: BookOpen },
    { to: "/settings", label: t("nav.more"), Icon: Menu },
  ];

  return (
    <div className="min-h-dvh flex flex-col">
      {!online && (
        <div className="bg-ink text-white text-sm px-4 py-2 pt-safe" role="status" data-testid="offline-banner">
          <p className="flex items-center gap-2 font-semibold"><WifiOff size={16} aria-hidden /> {t("common.offline_banner")}</p>
          <p className="text-xs text-white/80 pl-6">
            {updated && t("offline.saved_at", { time: formatDateTime(updated, lang) })}
            {pending > 0 && <>{updated ? " · " : ""}{t("offline.waiting", { n: String(pending) })}</>}
          </p>
        </div>
      )}
      <div className="flex-1"><Outlet /></div>
      <nav className="fixed bottom-0 inset-x-0 z-30 bg-paper/95 backdrop-blur border-t border-forest-100/70 pb-safe" aria-label="Main">
        <ul className="grid grid-cols-5 max-w-xl mx-auto">
          {items.map(({ to, label, Icon }) => (
            <li key={to}>
              <NavLink
                to={to}
                className={({ isActive }) => clsx(
                  "flex items-center justify-center h-[68px] text-[12px] font-medium leading-tight",
                  isActive ? "text-white" : "text-ink-soft",
                )}
              >
                {({ isActive }) => (
                  <span className={clsx("flex flex-col items-center justify-center gap-0.5 rounded-2xl px-2 py-1.5 w-[70px] transition-colors",
                    isActive ? "bg-forest text-white shadow-sm" : "text-ink-soft")}>
                    <Icon size={22} strokeWidth={isActive ? 2.4 : 1.9} aria-hidden />
                    <span className={clsx("text-center line-clamp-2 max-w-full", isActive && "font-semibold")}>{label}</span>
                  </span>
                )}
              </NavLink>
            </li>
          ))}
        </ul>
      </nav>
    </div>
  );
}
