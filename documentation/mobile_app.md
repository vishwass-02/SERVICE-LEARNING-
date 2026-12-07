# Mobile app (Android)

The frontend now ships as a real Android app as well as the website. Both come from the same React code: Capacitor 8 packages it into an Android project (`frontend/android/`) and gives it native camera, location, speech and back-button handling. iOS is prepared for (same code, `capacitor://localhost` already allowed by the backend) but not generated yet; that needs a Mac with Xcode.

| | Website (PWA) | Android app |
|---|---|---|
| Where it runs | Any browser; installable from Chrome | Installed APK (later: Play Store) |
| App files | Downloaded, then kept by the service worker | Inside the APK: works offline from the first launch, no service worker |
| Camera | In-app camera (getUserMedia) or file picker | Phone's camera app (`@capacitor/camera`), photo picker for the gallery |
| Location | Browser permission | Android permission, **approximate only** (the app rounds to ~100 m anyway) |
| Listen (text-to-speech) | Browser voices | Android's text-to-speech (`@capacitor-community/text-to-speech`); works offline once a language's voice is downloaded |
| "Say where to go" | Browser speech recognition | Android speech recognizer (`@capacitor-community/speech-recognition`) |
| Back button | Browser back | Hardware back goes back; on Home it closes the app |
| On-device disease check | LiteRT.js, all runtime variants on the server | LiteRT.js, two runtime variants bundled (SIMD + compatibility) |
| Install prompt | Shown in Settings | Hidden (already an app) |

App id: `in.planthealth.app` (in `capacitor.config.ts` and `android/app/build.gradle`). **Change it before the first Play Store upload; it can never change afterwards.**

## Getting an APK

The Android SDK and Gradle downloads are blocked in the Claude workspace, so the APK is built in one of two places:

### A. GitHub Actions (no Android setup needed)

1. Push the project to a GitHub repository.
2. Optional: *Settings → Secrets and variables → Actions → Variables*:
   - `API_URL`: the deployed backend. If it's empty, the app runs in **demo mode** with simulated results.
   - `PUBLIC_WEB_URL`: the deployed website, used in printed QR labels.
3. Open *Actions → Android app → Run workflow*, or just push to `main`.
4. When it finishes (about 8–12 minutes), download the artifact `plant-health-android-N`. It contains `app-debug.apk`.
5. On the phone, allow *Install unknown apps* for your browser or file manager, then open the APK.

The workflow (`.github/workflows/android.yml`) checks translations and types, builds the app's web files, copies them into the Android project and runs Gradle. With the four keystore secrets set, it also builds a **signed release APK and a Play Store bundle (.aab)**.

### B. Android Studio on your computer

Needs Node 22+, JDK 21 and Android Studio (current version).

```bash
cd frontend
npm ci
VITE_API_URL=https://your-backend.example npm run app:build   # builds dist-app and syncs it into android/
npm run app:open                                               # opens Android Studio → press Run
```

To test against a backend on your laptop over plain `http://` from a phone, temporarily set `android.allowMixedContent: true` in `capacitor.config.ts`. Never ship that: a deployed backend must be `https://`.

## Backend settings for the app

The app's pages load from `https://localhost` (Android) or `capacitor://localhost` (iOS), so the backend must allow those origins. They're in the defaults (`app/config.py`, `.env.example`, `render.yaml` comment). If you set `CORS_ORIGINS` on Render, include them:

```
["https://your-website.vercel.app","https://localhost","capacitor://localhost"]
```

`test_cors_app.py` checks both pass the browser's preflight and that unknown origins don't.

**QR labels:** inside the app the page address is `https://localhost`, which another phone can't open. Labels therefore use `VITE_PUBLIC_WEB_URL`. If an app build doesn't set it, the plant page and QR sheet warn that the labels only work inside the app.

## Permissions (Android)

| Permission | Why | Asked when |
|---|---|---|
| Internet | API, weather | install (no prompt) |
| Approximate location | Weather and disease risk for the farm | first "Use my current location" |
| Microphone | "Say where to go" (added by the speech plugin) | first tap on that button |
| Camera | **Not requested.** The phone's camera app takes the photo | — |

## How it was checked here

Without an Android phone or SDK in the workspace, the native code paths were tested in Chrome with **Capacitor's real Android bridge** (`native-bridge.js`, the script the Android WebView injects). Behind it sat a fake Android side that records each plugin call and answers like the plugin (`tests/e2e/android_bridge_test.py`):

| Check | Result |
|---|---|
| App sees itself as native Android | `android / true` |
| Splash hidden, status bar forest green with light icons | ✓ |
| *Take photo* → `Camera.takePhoto({quality 90, 1600 px, correctOrientation, editable "no", saveToGallery false})` → photo → result screen | ✓ |
| *Choose from gallery* → `Camera.chooseFromGallery({Photo, single})` | ✓ |
| Back button: goes back inside the app; on Home calls `App.exitApp` | ✓ |
| Voice navigation in Kannada → `SpeechRecognition.start({language "kn-IN", maxResults 5, no popup})` → Weather | ✓ |
| Listen in Kannada → 24 `TextToSpeech.speak` calls, Kannada sentences in `kn-IN`, English disease details in `en-IN` | ✓ |
| Listen in Hindi with no Hindi voice installed → explanation, nothing spoken | ✓ |
| No install card; storage note correct for an app | ✓ |
| Website unchanged: backend tests (134), speech test, Phase 8 browser test | ✓ |

**Not yet checked:**

- the Gradle build itself (dependency downloads are blocked here; the GitHub workflow runs it);
- behaviour on a real phone: camera intents, permission prompts, Kannada TTS/recognition quality, model run time on a low-end device;
- the location path, which the demo never asks for. Test it with a build that has `API_URL` set.

## Play Store, later

1. Create an upload keystore once and keep it safe; losing it means you can't update the app:
   `keytool -genkeypair -v -keystore upload.jks -alias upload -keyalg RSA -keysize 2048 -validity 10000`
2. Add the GitHub secrets `ANDROID_KEYSTORE_BASE64` (`base64 -w0 upload.jks`), `ANDROID_KEYSTORE_PASSWORD`, `ANDROID_KEY_ALIAS`, `ANDROID_KEY_PASSWORD`.
3. Run the workflow and upload the `.aab` in the Play Console (developer account: one-time fee).
4. The Play listing needs a privacy policy: what's stored (photos, farm location rounded to ~100 m, phone number), where it's stored, and how to delete it (Settings → clear data; account deletion is SRS NFR-12).

**Opening plant QR codes in the app:** scanning a printed label currently opens the website. Opening the app instead needs Android App Links: an `assetlinks.json` file on the website's domain plus an intent filter. That's worth adding once the website has its final domain.
