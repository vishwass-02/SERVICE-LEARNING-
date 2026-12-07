import type { CapacitorConfig } from "@capacitor/cli";

/**
 * Android (and later iOS) app wrapping the same React code. Build with `npm run app:build` (see docs/mobile_app.md).
 * appId is the permanent Play Store identifier: change it before the first release, never after.
 */
const config: CapacitorConfig = {
  appId: "in.planthealth.app",
  appName: "Plant Health",
  webDir: "dist-app",
  android: {
    // https://localhost origin: needed for secure-context APIs (crypto.subtle, Cache Storage) and matched by the
    // backend's CORS_ORIGINS.
    allowMixedContent: false,
  },
  server: { androidScheme: "https" },
  plugins: {
    SplashScreen: { launchAutoHide: false, backgroundColor: "#14532D", showSpinner: false },
    StatusBar: { backgroundColor: "#14532D", style: "DARK" },
  },
};

export default config;
