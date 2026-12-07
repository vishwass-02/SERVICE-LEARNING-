import { useEffect, useState } from "react";
import { Download, HardDrive, MonitorSmartphone, Share, Smartphone, Trash2 } from "lucide-react";
import { useI18n } from "@/lib/i18n";
import { api, IS_DEMO } from "@/services/api";
import { install, installedManifest, supported, uninstall, type OnDeviceManifest } from "@/lib/ondevice";
import { Card } from "./ui";
import { canPrompt, isInstalled, isIos, onInstallChange, promptInstall } from "@/lib/install";
import { isNative } from "@/lib/native";

const mb = (b: number) => `${(b / 1_048_576).toFixed(1)} MB`;

/** Settings: download the disease model to the phone for offline checks (FR-15). */
export function OnDeviceCard() {
  const { t } = useI18n();
  const [installed, setInstalled] = useState(installedManifest());
  const [remote, setRemote] = useState<OnDeviceManifest | null | undefined>(undefined);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  useEffect(() => {
    if (IS_DEMO || !navigator.onLine) { setRemote(null); return; }
    api.getOnDeviceManifest().then(setRemote).catch(() => setRemote(null));
  }, []);

  const get = async (m: OnDeviceManifest) => {
    setBusy(true); setErr(null);
    try { await install(m, await api.downloadOnDeviceModel(m)); setInstalled(installedManifest()); }
    catch (e) { console.warn("on-device model install failed", e); setErr(t("ondevice.failed")); }
    finally { setBusy(false); }
  };
  const outdated = installed && remote && remote.name !== installed.name;

  return (
    <Card className="space-y-2" data-testid="ondevice-card">
      <h2 className="flex items-center gap-2 font-semibold"><Smartphone size={20} className="text-forest" aria-hidden />{t("ondevice.title")}</h2>
      <p className="text-sm text-ink-soft">{t("ondevice.body")}</p>
      {IS_DEMO ? <p className="text-sm text-ink-faint">{t("ondevice.demo")}</p>
        : !supported() ? <p className="text-sm text-warn">{t("ondevice.unsupported")}</p>
        : installed ? (
          <>
            <p className="text-sm font-semibold text-forest" data-testid="ondevice-ready">{t("ondevice.ready", { name: installed.name })}</p>
            {installed.metadata.is_demo && <p className="text-xs text-warn">{t("ondevice.test_model")}</p>}
            <div className="flex flex-wrap gap-2">
              {outdated && <button className="btn-primary" disabled={busy} onClick={() => get(remote!)}><Download size={18} aria-hidden />{t("ondevice.update", { name: remote!.name })}</button>}
              <button className="btn-secondary" disabled={busy} onClick={async () => { await uninstall(); setInstalled(null); }}><Trash2 size={18} aria-hidden />{t("ondevice.remove")}</button>
            </div>
          </>
        ) : remote === undefined ? null : remote ? (
          <>
            {remote.metadata.is_demo && <p className="text-xs text-warn">{t("ondevice.test_model")}</p>}
            <button className="btn-primary w-full" disabled={busy} onClick={() => get(remote)}>
              <Download size={18} aria-hidden />{busy ? t("ondevice.downloading") : t("ondevice.download", { size: mb(remote.bytes) })}
            </button>
          </>
        ) : <p className="text-sm text-ink-faint">{navigator.onLine ? t("ondevice.none") : t("offline.needs_internet")}</p>}
      {err && <p className="text-sm text-danger" role="alert">{err}</p>}
    </Card>
  );
}

/** Settings: how much the app keeps on the phone, and whether the browser promised not to clear it. */
export function StorageCard() {
  const { t } = useI18n();
  const [info, setInfo] = useState<{ used: number; persisted: boolean } | null>(null);
  useEffect(() => {
    void (async () => {
      const est = await navigator.storage?.estimate?.().catch(() => undefined);
      const persisted = (await navigator.storage?.persisted?.().catch(() => false)) ?? false;
      if (est) setInfo({ used: est.usage ?? 0, persisted });
    })();
  }, []);
  if (!info) return null;
  return (
    <Card className="space-y-1">
      <h2 className="flex items-center gap-2 font-semibold"><HardDrive size={20} className="text-forest" aria-hidden />{t("storage.title")}</h2>
      <p className="text-sm text-ink-soft">{t("storage.used", { size: mb(info.used) })}</p>
      {/* the app's data belongs to the app (Android doesn't evict it like browser storage) */}
      <p className="text-xs text-ink-faint">{info.persisted || isNative() ? t("storage.persisted") : t("storage.not_persisted")}</p>
    </Card>
  );
}

/** Settings: install the app on the home screen (works offline, opens full-screen, keeps saved data safer). */
export function InstallCard() {
  const { t } = useI18n();
  const [, force] = useState(0);
  useEffect(() => onInstallChange(() => force((n) => n + 1)), []);
  if (isInstalled() || isNative()) return null;
  const ios = isIos();
  if (!ios && !canPrompt()) return null;
  return (
    <Card className="space-y-2">
      <h2 className="flex items-center gap-2 font-semibold"><MonitorSmartphone size={20} className="text-forest" aria-hidden />{t("install.title")}</h2>
      <p className="text-sm text-ink-soft">{t("install.body")}</p>
      {ios ? <p className="text-sm flex items-center gap-1.5"><Share size={16} aria-hidden />{t("install.ios")}</p>
        : <button className="btn-primary w-full" onClick={() => void promptInstall()}><Download size={18} aria-hidden />{t("install.button")}</button>}
    </Card>
  );
}
