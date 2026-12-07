"""Mobile app: exercise the native code paths in Chrome with Capacitor's real Android bridge (native-bridge.js,
the script the Android WebView injects) and a fake Android side that records every plugin call and answers like
the real plugins. Checks that the app calls the right plugins with the right arguments and handles their answers.
Needs: the app build served at :4175 (npx vite preview --outDir dist-app --port 4175)."""
import base64, json, os, random
from playwright.sync_api import sync_playwright

ROOT = os.path.dirname(os.path.abspath(__file__)) + "/../.."
BRIDGE = open(f"{ROOT}/frontend/node_modules/@capacitor/android/capacitor/src/main/assets/native-bridge.js").read()
LEAF = "data:image/jpeg;base64," + base64.b64encode(open(f"{ROOT}/backend/tests/fixtures/images/tomato_early_blight.jpg", "rb").read()).decode()
A = "http://localhost:4175"
OUT = f"{ROOT}/tests/e2e/shots"

FAKE_ANDROID = """
window.__calls = []; window.__listeners = {};
const answer = (call, data, ok = true) => setTimeout(() => window.Capacitor.fromNative(
  { callbackId: call.callbackId, pluginId: call.pluginId, methodName: call.methodName, success: ok, data, error: ok ? undefined : { message: data } }), 15);
window.androidBridge = { postMessage(json) {
  const c = JSON.parse(json);
  if (c.pluginId === 'Console') return;
  window.__calls.push({ plugin: c.pluginId, method: c.methodName, options: c.options });
  const k = c.pluginId + '.' + c.methodName;
  switch (k) {
    case 'Camera.takePhoto': return answer(c, { type: 0, webPath: window.__leaf, saved: false });
    case 'Camera.chooseFromGallery': return answer(c, { results: [{ type: 0, webPath: window.__leaf, saved: false }] });
    case 'Geolocation.getCurrentPosition': return answer(c, { coords: { latitude: 13.0712, longitude: 77.7915, accuracy: 900 }, timestamp: Date.now() });
    case 'TextToSpeech.isLanguageSupported': return answer(c, { supported: ['kn-IN', 'en-IN'].includes(c.options.lang) });
    case 'TextToSpeech.speak': return answer(c, undefined);
    case 'SpeechRecognition.available': return answer(c, { available: true });
    case 'SpeechRecognition.requestPermissions': return answer(c, { speechRecognition: 'granted' });
    case 'SpeechRecognition.start': return answer(c, { matches: window.__heard });
    case 'App.addListener': window.__listeners[c.options.eventName] = c.callbackId; return;   // kept open, like native
    default: return answer(c, {});
  }
} };
"""
HEADERS = {
    "Camera": ["takePhoto", "chooseFromGallery", "getPhoto", "checkPermissions", "requestPermissions"],
    "Geolocation": ["getCurrentPosition", "checkPermissions", "requestPermissions"],
    "TextToSpeech": ["speak", "stop", "isLanguageSupported", "getSupportedLanguages"],
    "SpeechRecognition": ["available", "start", "stop", "requestPermissions", "checkPermissions"],
    "App": ["exitApp", "getInfo", "addListener", "removeListener", "removeAllListeners"],
    "StatusBar": ["setStyle", "setBackgroundColor", "show", "hide"],
    "SplashScreen": ["show", "hide"],
}
PLUGIN_HEADERS = "window.Capacitor.PluginHeaders = " + json.dumps(
    [{"name": n, "methods": [{"name": m, "rtype": "callback" if m == "addListener" else "promise"} for m in ms]} for n, ms in HEADERS.items()]) + ";"

out, errors = {}, []
with sync_playwright() as pw:
    b = pw.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--no-sandbox"])
    ctx = b.new_context(viewport={"width": 393, "height": 851}, device_scale_factor=2, is_mobile=True)
    ctx.add_init_script(f"window.__leaf = {json.dumps(LEAF)}; window.__heard = ['ಹವಾಮಾನ'];" + FAKE_ANDROID + BRIDGE + PLUGIN_HEADERS)
    page = ctx.new_page()
    page.on("pageerror", lambda e: errors.append(str(e)))
    calls = lambda: page.evaluate("window.__calls")
    has = lambda plugin, method: [c for c in calls() if c["plugin"] == plugin and c["method"] == method]

    page.goto(A); page.wait_for_timeout(800)
    out["platform"] = page.evaluate("window.Capacitor.getPlatform() + '/' + window.Capacitor.isNativePlatform()")
    page.evaluate("localStorage.setItem('ph.lang','en'); localStorage.setItem('ph.onboarded','true')"); page.reload(); page.wait_for_timeout(800)
    out["splash_hidden"] = bool(has("SplashScreen", "hide"))
    out["status_bar"] = [c["options"] for c in calls() if c["plugin"] == "StatusBar"]
    out["back_listener"] = "backButton" in page.evaluate("Object.keys(window.__listeners)")

    page.goto(A + "/login") if "/login" not in page.url else None
    page.wait_for_timeout(500)
    if page.get_by_label("Your name").count():
        page.get_by_label("Your name").fill("Vishwas"); page.get_by_label("Mobile number").fill(f"98765{random.randint(10000, 99999)}")
        page.get_by_role("button", name="Continue", exact=True).click(); page.wait_for_url("**/home")
    out["install_card_hidden"] = None

    # camera → photo → result
    page.get_by_text("Scan a plant").click(); page.wait_for_url("**/scan")
    page.get_by_role("radio", name="Tomato").click()
    page.get_by_role("button", name="Take photo").click()
    page.wait_for_selector("text=Retake", timeout=10_000)
    tp = has("Camera", "takePhoto")
    out["camera_call"] = tp[0]["options"] if tp else None
    page.get_by_role("button", name="Check this leaf").click(); page.wait_for_url("**/result/*")
    out["camera_to_result"] = True
    page.screenshot(path=f"{OUT}/app_01_result.png")

    # gallery
    page.goto(A + "/scan") if False else page.get_by_role("link", name="Scan another").first.click() if page.get_by_role("link", name="Scan another").count() else page.evaluate("history.pushState({}, '', '/scan'); dispatchEvent(new PopStateEvent('popstate'))")
    page.wait_for_url("**/scan*"); page.wait_for_timeout(300)
    if page.get_by_role("radio", name="Tomato").count(): page.get_by_role("radio", name="Tomato").click()
    page.get_by_role("button", name="Choose from gallery").click(); page.wait_for_selector("text=Retake", timeout=10_000)
    g = has("Camera", "chooseFromGallery")
    out["gallery_call"] = g[0]["options"] if g else None

    # Android back button: goes back inside the app, exits from Home
    n_before = page.evaluate("history.length")
    page.evaluate("""window.Capacitor.fromNative({ callbackId: window.__listeners.backButton, pluginId: 'App', methodName: 'addListener',
                     success: true, data: { canGoBack: true } })"""); page.wait_for_timeout(400)
    out["back_navigates"] = not page.url.endswith("/scan") or page.url != A + "/scan"
    page.evaluate("history.pushState({}, '', '/home'); dispatchEvent(new PopStateEvent('popstate'))"); page.wait_for_timeout(400)
    page.evaluate("""window.Capacitor.fromNative({ callbackId: window.__listeners.backButton, pluginId: 'App', methodName: 'addListener',
                     success: true, data: { canGoBack: true } })"""); page.wait_for_timeout(300)
    out["back_exits_from_home"] = bool(has("App", "exitApp"))

    # voice navigation (Kannada) through Android speech recognition
    page.evaluate("localStorage.setItem('ph.lang','kn')"); page.reload(); page.wait_for_timeout(1000)
    page.click("[data-testid=voice-nav]"); page.wait_for_url("**/weather", timeout=5000)
    st = has("SpeechRecognition", "start")
    out["voice_nav"] = {"to_weather": page.url.endswith("/weather"), "options": st[0]["options"] if st else None}

    # location through the Geolocation plugin (demo weather still asks once for consent in some flows)
    loc_btn = page.get_by_role("button", name="ನನ್ನ ಸ್ಥಳ ಬಳಸಿ")
    out["weather_page"] = page.inner_text("main")[:60].replace("\n", " | ")

    # Listen through Android text-to-speech: Kannada sentences in kn-IN, English KB text in en-IN
    page.evaluate("history.pushState({}, '', '/library/tomato_early_blight'); dispatchEvent(new PopStateEvent('popstate'))")
    page.wait_for_selector("[data-testid=listen]"); page.click("[data-testid=listen]"); page.wait_for_timeout(1500)
    sp = has("TextToSpeech", "speak")
    out["tts"] = {"utterances": len(sp), "langs": sorted({c["options"]["lang"] for c in sp}),
                  "kn_text_in_kn": all(c["options"]["lang"] == "kn-IN" for c in sp if any("ಀ" <= ch <= "೿" for ch in c["options"]["text"])),
                  "first": sp[0]["options"] if sp else None}
    # Hindi voice not installed on this fake phone → explanation, nothing spoken
    page.evaluate("localStorage.setItem('ph.lang','hi'); window.__calls = []"); page.reload(); page.wait_for_timeout(800)
    page.wait_for_selector("[data-testid=listen]"); page.click("[data-testid=listen]"); page.wait_for_timeout(600)
    out["tts_hi_missing"] = {"spoken": len(has("TextToSpeech", "speak")), "message": page.get_by_role("status").first.inner_text()[:60]}
    page.screenshot(path=f"{OUT}/app_02_listen_hi.png")

    # Settings: no "Install the app" card inside the app
    page.evaluate("localStorage.setItem('ph.lang','en')"); page.reload(); page.wait_for_timeout(600)
    page.evaluate("history.pushState({}, '', '/settings'); dispatchEvent(new PopStateEvent('popstate'))"); page.wait_for_timeout(600)
    out["install_card_hidden"] = page.get_by_text("Install the app").count() == 0 and page.get_by_role("button", name="Install").count() == 0

    # Weather location via the plugin (fresh account: location not set yet in demo? demo has its own weather)
    b.close()

out["errors"] = errors[:5]
print(json.dumps(out, indent=1, ensure_ascii=False))
