/**
 * Make new versions of the website take effect right away.
 *
 * The service worker (vite-plugin-pwa, registerType "autoUpdate") installs a new version in the background and takes
 * control, but the open page keeps running the old code until it is reloaded, so a phone that had the site open could
 * show an old result after a fix was deployed. Here we: check for a new version whenever the app is opened or comes
 * back to the foreground, and reload once when the new version takes over (not in the middle of taking a photo).
 */
export function keepAppUpToDate() {
  const sw = navigator.serviceWorker;
  if (!sw || import.meta.env.DEV) return;
  const hadController = !!sw.controller;          // first install: nothing old to replace, no reload needed
  let reloading = false;

  const reloadWhenSafe = () => {
    if (reloading) return;
    if (window.location.pathname.startsWith("/scan")) { setTimeout(reloadWhenSafe, 2000); return; }   // don't lose a photo
    reloading = true;
    window.location.reload();
  };
  sw.addEventListener("controllerchange", () => { if (hadController) reloadWhenSafe(); });

  const check = () => { void sw.getRegistration().then((r) => r?.update()).catch(() => undefined); };
  window.addEventListener("load", check);
  document.addEventListener("visibilitychange", () => { if (document.visibilityState === "visible") check(); });
  setInterval(check, 30 * 60 * 1000);
}
