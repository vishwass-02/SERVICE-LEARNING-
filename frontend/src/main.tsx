import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import App from "./App";
import { I18nProvider } from "./lib/i18n";
import { SessionProvider } from "./lib/session";
// Fonts ship with the app so Kannada and Hindi render offline (Phase 9); only the scripts we use.
import "@fontsource/inter/latin-400.css";
import "@fontsource/inter/latin-500.css";
import "@fontsource/inter/latin-600.css";
import "@fontsource/inter/latin-700.css";
import "@fontsource/noto-sans-kannada/kannada-400.css";
import "@fontsource/noto-sans-kannada/kannada-600.css";
import "@fontsource/noto-sans-devanagari/devanagari-400.css";
import "@fontsource/noto-sans-devanagari/devanagari-600.css";
import "./index.css";
import { applyTheme } from "./lib/theme";
applyTheme();   // before first paint, so the app never flashes the wrong colours
import "./lib/install";   // capture the install prompt as early as possible
import { keepAppUpToDate } from "./lib/swUpdate";
// Website build only (the claude.ai demo and the Android app have no service worker).
if (!import.meta.env.VITE_ARTIFACT && !import.meta.env.VITE_NATIVE) keepAppUpToDate();

// Ask the browser not to clear saved scans and records when the phone is low on space.
void navigator.storage?.persist?.().catch(() => undefined);

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <I18nProvider>
      <SessionProvider>
        <App />
      </SessionProvider>
    </I18nProvider>
  </StrictMode>,
);
