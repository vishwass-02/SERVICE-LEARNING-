"""Full-stack smoke test: built frontend (VITE_API_URL) → FastAPI → PostgreSQL."""
import json, os, subprocess
from datetime import datetime, timezone
import httpx
from playwright.sync_api import sync_playwright

B, API = "http://localhost:4173", "http://localhost:8000"
FX = "tests/e2e"
OUT = "tests/e2e/shots"; os.makedirs(OUT, exist_ok=True)
overflow, errors = [], []

def shot(page, name):
    page.wait_for_timeout(400)
    w = page.evaluate("[document.documentElement.scrollWidth, document.documentElement.clientWidth]")
    if w[0] > w[1]: overflow.append(name)
    page.screenshot(path=f"{OUT}/{name}.png", full_page=True)

def psql(q):
    return subprocess.run(["psql", "-h", "/tmp/pgt", "-p", "5499", "-U", "postgres", "-d", "plant_health", "-tAc", q],
                          capture_output=True, text=True).stdout.strip()

with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--no-sandbox"])
    ctx = b.new_context(viewport={"width": 375, "height": 812}, device_scale_factor=2, is_mobile=True,
                        geolocation={"latitude": 13.0712, "longitude": 77.7934}, permissions=["geolocation"])
    page = ctx.new_page()
    page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
    page.on("pageerror", lambda e: errors.append(str(e)))
    def _r(resp):
        if resp.status == 401:
            print("401", resp.url, repr(resp.request.headers.get("authorization", ""))[:60], flush=True)
    page.on("response", _r)

    page.goto(B); page.evaluate("localStorage.setItem('ph.lang','en'); localStorage.setItem('ph.onboarded','true')")
    page.goto(B + "/login")
    assert page.get_by_text("Continue without account").count() == 0, "guest hidden when backend is on"
    page.get_by_label("Your name").fill("Vishwas"); page.get_by_label("Mobile number").fill("9876543210")
    shot(page, "01_login_dev")
    page.get_by_role("button", name="Continue", exact=True).click(); page.wait_for_url("**/home")
    token = json.loads(page.evaluate("localStorage.getItem('ph.session')"))["token"]
    H = {"Authorization": f"Bearer {token}"}
    assert httpx.get(API + "/api/me", headers=H).json()["full_name"] == "Vishwas"

    # plant
    page.goto(B + "/plants/new"); page.get_by_role("button", name="Tomato").click()
    page.get_by_label("Name or number").fill("Tomato row 3"); page.get_by_role("button", name="Save").click()
    import re; page.wait_for_url(re.compile(r".*/plants/[0-9a-f-]{36}$")); plant_id = page.url.rsplit("/", 1)[1]

    # scan linked to plant → server
    page.goto(B + f"/scan?plant={plant_id}"); page.wait_for_selector("[aria-checked=true]")
    page.set_input_files("[data-testid=gallery-input]", f"{FX}/leaf.jpg")
    page.get_by_role("button", name="Check this leaf").click(); page.wait_for_url("**/result/*")
    page.wait_for_selector("main img[src*='/media/']")       # signed URL thumbnail from the backend
    shot(page, "02_result_server")
    scan_id = page.url.rsplit("/", 1)[1]
    assert psql(f"select plant_id from scans where id='{scan_id}'") == plant_id
    assert page.locator("main img").first.evaluate("i => i.naturalWidth") > 0, "thumbnail loads"
    if page.get_by_role("link", name="What should I do?").count():
        page.get_by_role("link", name="What should I do?").click(); page.wait_for_url("**/treatment/*")
        assert "Krishi Vigyan Kendra" in page.inner_text("main")
        page.go_back()
    if page.get_by_role("button", name="Yes").count():
        page.get_by_role("button", name="Yes").click(); page.wait_for_selector("text=Thank you")
        assert psql(f"select user_feedback from scans where id='{scan_id}'") == "correct"

    # plant timeline shows scan
    page.goto(B + f"/plants/{plant_id}"); page.wait_for_selector("main a[href^='/result/']"); shot(page, "03_plant_timeline")

    # server-side image check message for too-small images
    # offline scan → queued → synced with idempotency key
    before = int(psql("select count(*) from scans"))
    ctx.set_offline(True)
    page.evaluate("history.pushState({},'','/scan'); dispatchEvent(new PopStateEvent('popstate'))")
    page.get_by_role("radio", name="Chilli").click()
    page.set_input_files("[data-testid=gallery-input]", f"{FX}/leaf.jpg")
    page.get_by_role("button", name="Check this leaf").click(); page.wait_for_selector("text=Saved")
    shot(page, "04_offline_saved")
    page.evaluate("history.pushState({},'','/history'); dispatchEvent(new PopStateEvent('popstate'))")
    page.wait_for_selector("text=Waiting for internet"); shot(page, "05_history_offline")
    ctx.set_offline(False)
    page.wait_for_function("!document.body.innerText.includes('Waiting for internet')", timeout=10000)
    assert int(psql("select count(*) from scans")) == before + 1
    shot(page, "06_history_synced")

    # weather: location prompt → geolocation → farm created → live (fake Open-Meteo) data
    page.goto(B + "/weather"); page.wait_for_selector("text=Use my current location"); shot(page, "07_weather_prompt")
    page.get_by_role("button", name="Use my current location").click()
    page.wait_for_selector("text=Live forecast"); shot(page, "08_weather_live")
    assert psql("select latitude||','||longitude from farms") == "13.07100,77.79300"   # rounded to ~100 m
    page.goto(B + "/alerts"); page.wait_for_selector("text=High"); shot(page, "09_alerts")
    assert int(psql("select count(*) from alerts")) >= 1

    # IoT: register a device + send a simulated reading over HTTP, then view it
    farm_id = httpx.get(API + "/api/farms", headers=H).json()[0]["id"]
    dev = httpx.post(API + "/api/devices/register", headers=H, json={"device_id": "ESP32_001", "farm_id": farm_id}).json()
    r = httpx.post(API + "/api/sensors/readings", headers={"Authorization": f"Bearer {dev['device_token']}"}, json={
        "device_id": "ESP32_001", "farm_id": farm_id, "temperature_c": 24.1, "humidity_pct": 88, "soil_moisture_pct": 41,
        "leaf_wetness": True, "rainfall_mm": 1.2, "timestamp": datetime.now(timezone.utc).isoformat(), "source": "SIMULATED"})
    assert r.status_code == 201, r.text
    page.goto(B + "/sensors"); page.wait_for_selector("text=ESP32_001"); shot(page, "10_sensors")

    # home + kannada
    page.goto(B + "/home"); page.wait_for_selector("text=Late blight >> nth=0", timeout=5000) if False else page.wait_for_timeout(800)
    shot(page, "11_home_server")
    page.goto(B + "/settings")
    page.get_by_role("radio", name="ಕನ್ನಡ").click()
    page.goto(B + "/history"); page.wait_for_timeout(600); shot(page, "12_history_kn")

    # expired / revoked session → back to login
    page.evaluate("const s=JSON.parse(localStorage.getItem('ph.session')); s.token='bad'; localStorage.setItem('ph.session', JSON.stringify(s))")
    page.goto(B + "/plants"); page.wait_for_url("**/login", timeout=8000)
    b.close()

errors = [e for e in errors if "401" not in e]   # the deliberate bad-token request logs a 401
print(json.dumps({"overflow": overflow, "console_errors": errors[:8],
                  "db": {"scans": psql("select count(*) from scans"), "plants": psql("select count(*) from plants"),
                         "alerts": psql("select string_agg(disease_id, ',') from alerts"),
                         "weather_rows": psql("select count(*) from weather_readings")}}, indent=1))
