"""Phase 9: Listen (text-to-speech) and voice navigation, on the demo build (:4174).
Headless Chrome has no voices or microphone, so the Web Speech APIs are replaced with recording stand-ins:
we check what the app would say, in which language, and that a spoken command navigates."""
import json, random
from playwright.sync_api import sync_playwright

M = "http://localhost:4174"
OUT = "tests/e2e/shots"
out, errors = {}, []

FAKE = """
window.__spoken = [];
window.__voices = [{ name: 'Kannada', lang: 'kn-IN' }, { name: 'Hindi', lang: 'hi_IN' }, { name: 'English India', lang: 'en-IN' }];
class FakeUtterance { constructor(text) { this.text = text; this.lang = ''; this.voice = null; this.rate = 1; this.onend = null; this.onerror = null; } }
window.SpeechSynthesisUtterance = FakeUtterance;
Object.defineProperty(window, 'speechSynthesis', { value: {
  getVoices: () => window.__voices,
  speak: (u) => { window.__spoken.push({ text: u.text, lang: u.lang, voice: u.voice && u.voice.name }); setTimeout(() => u.onend && u.onend(), 5); },
  cancel: () => {}, addEventListener: () => {},
}, configurable: true });
window.__heard = 'ಹವಾಮಾನ ಹೇಗಿದೆ';
window.webkitSpeechRecognition = class { start() { window.__recLang = this.lang;
  setTimeout(() => this.onresult && this.onresult({ results: [[{ transcript: window.__heard }]] }), 30); }
  abort() {} };
window.SpeechRecognition = window.webkitSpeechRecognition;   // newer Chrome exposes the unprefixed name
"""

with sync_playwright() as pw:
    b = pw.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--no-sandbox"])
    ctx = b.new_context(viewport={"width": 375, "height": 812}, device_scale_factor=2, is_mobile=True)
    ctx.add_init_script(FAKE)
    page = ctx.new_page()
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto(M); page.evaluate("localStorage.setItem('ph.lang','kn'); localStorage.setItem('ph.onboarded','true')")
    page.goto(M + "/login")
    page.locator("input").nth(0).fill("Vishwas"); page.locator("input[type=tel], input[inputmode=numeric]").first.fill(f"98765{random.randint(10000, 99999)}")
    page.locator("form button[type=submit], form button").last.click(); page.wait_for_url("**/home")

    # voice navigation in Kannada
    page.wait_for_selector("[data-testid=voice-nav]")
    shot = page.screenshot(path=f"{OUT}/p9_07_home_voice_kn.png")
    page.click("[data-testid=voice-nav]"); page.wait_for_url("**/weather", timeout=5000)
    out["voice_nav_kn_to_weather"] = page.url.endswith("/weather")
    out["recognition_lang"] = page.evaluate("window.__recLang")
    page.goto(M + "/home"); page.evaluate("window.__heard = 'ಬಾಳೆಹಣ್ಣು'")       # 'banana': not a command
    page.click("[data-testid=voice-nav]"); page.wait_for_timeout(300)
    out["voice_nav_miss_message"] = page.get_by_role("status").first.inner_text()[:80]

    # Listen on a disease page, in Kannada with a Kannada voice
    page.goto(M + "/library/tomato_early_blight"); page.wait_for_selector("[data-testid=listen]")
    page.click("[data-testid=listen]"); page.wait_for_timeout(300)
    spoken = page.evaluate("window.__spoken")
    out["listen_kn_utterances"] = len(spoken)
    kn_script = lambda t: any("\u0c80" <= ch <= "\u0cff" for ch in t)
    out["listen_kn_voice_for_kannada"] = all(s["voice"] == "Kannada" and s["lang"] == "kn-IN" for s in spoken if kn_script(s["text"]))
    out["listen_en_voice_for_english"] = all(s["voice"] == "English India" for s in spoken if not kn_script(s["text"]))
    out["listen_mixed"] = {s["voice"] for s in spoken} == {"Kannada", "English India"}
    text = " ".join(s["text"] for s in spoken)
    out["listen_reads_kannada_ui"] = any("ಀ" <= ch <= "೿" for ch in text)
    out["listen_skips_buttons"] = "ಕೇಳಿ" not in text            # the Listen button's own label isn't read
    out["listen_sample"] = text[:120]

    # Hindi voice registered as hi_IN (underscore) is still found
    page.evaluate("localStorage.setItem('ph.lang','hi'); window.__spoken = []"); page.reload(); page.wait_for_selector("[data-testid=listen]")
    page.click("[data-testid=listen]"); page.wait_for_timeout(300)
    out["listen_hi_voice"] = "Hindi" in {s["voice"] for s in page.evaluate("window.__spoken")}

    # no Kannada voice on the phone → explain, don't read Kannada with an English voice
    page.evaluate("localStorage.setItem('ph.lang','kn')"); page.reload()
    page.evaluate("window.__voices = [{ name: 'English India', lang: 'en-IN' }]; window.__spoken = []")
    page.wait_for_selector("[data-testid=listen]"); page.click("[data-testid=listen]"); page.wait_for_timeout(300)
    out["no_voice_spoken"] = len(page.evaluate("window.__spoken"))
    out["no_voice_message"] = page.get_by_role("status").first.inner_text()[:90]
    page.screenshot(path=f"{OUT}/p9_08_listen_no_voice_kn.png")
    b.close()

out["errors"] = errors[:5]
print(json.dumps(out, indent=1, ensure_ascii=False))
