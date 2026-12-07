"""Phase 9 full-stack offline test (NFR-7, FR-14/15) in real Chrome with a service worker.

Online: sign in, add a plant with a due reminder, download the on-device model.
Offline + app restart: shell, history, library and plant open; 25 scans get an on-phone answer; a note and a
'mark checked' are queued; Kannada renders from bundled fonts.
Back online: everything syncs; server results are compared with the phone's answers on the same images.
Needs: backend :8000 with the synth-smoke classifier active, preview :4173 (API build)."""
import json, os, random, subprocess, glob, time
from datetime import date, timedelta
from playwright.sync_api import sync_playwright

OUT = "tests/e2e/shots"; os.makedirs(OUT, exist_ok=True)
FIX = "backend/tests/fixtures/images"
B = "http://localhost:4173"
errors, overflow, out = [], [], {}


def psql(q):
    r = subprocess.run(["psql", "-h", "/tmp/pgt", "-p", "5499", "-U", "postgres", "-d", "plant_health", "-tAc", q],
                       capture_output=True, text=True)
    if r.returncode or "ERROR" in r.stderr: raise RuntimeError(r.stderr)
    return r.stdout.strip()


def shot(page, name, full=True):
    page.wait_for_timeout(400)
    w = page.evaluate("[document.documentElement.scrollWidth, document.documentElement.clientWidth]")
    if w[0] > w[1]: overflow.append(name)
    page.screenshot(path=f"{OUT}/{name}.png", full_page=full)


IDB_ALL = """([db, store]) => new Promise((res, rej) => {
  const r = indexedDB.open(db); r.onerror = () => rej(r.error);
  r.onsuccess = () => { const d = r.result; if (!d.objectStoreNames.contains(store)) return res([]);
    const tx = d.transaction(store); const s = tx.objectStore(store); const ks = s.getAllKeys(); const vs = s.getAll();
    tx.oncomplete = () => res(ks.result.map((k, i) => [k, vs.result[i]])); };
})"""

# test images: 5 real fixtures + 20 synthetic leaves spread over all classes (crop = filename prefix)
synth = sorted(glob.glob("/tmp/synthpar/**/*.jpg", recursive=True))
CROPS = ("tomato", "potato", "rice", "maize", "chilli")
synth = [p for p in synth if "_copy" not in p and os.path.basename(p).split("_")[0] in CROPS]   # skip 'unsupported' u*.jpg
random.Random(9).shuffle(synth)
by_cls = {}
for p in synth:
    by_cls.setdefault("_".join(os.path.basename(p).split("_")[:-1]), p)
IMAGES = [(f"{FIX}/{f}", f.split("_")[0]) for f in sorted(os.listdir(FIX)) if f.endswith(".jpg")]
IMAGES += [(p, os.path.basename(p).split("_")[0]) for p in list(by_cls.values())[:20]]

with sync_playwright() as pw:
    b = pw.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--no-sandbox"])
    ctx = b.new_context(viewport={"width": 375, "height": 812}, device_scale_factor=2, is_mobile=True,
                        geolocation={"latitude": 13.0712, "longitude": 77.7915}, permissions=["geolocation"])
    page = ctx.new_page()
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on("console", lambda m: errors.append(m.text) if m.type == "error" and "Failed to load resource" not in m.text else None)

    # ---------- online setup ----------
    page.goto(B); page.evaluate("localStorage.setItem('ph.lang','en'); localStorage.setItem('ph.onboarded','true')")
    page.goto(B + "/login")
    page.get_by_label("Your name").fill("Vishwas"); page.get_by_label("Mobile number").fill(f"98765{random.randint(10000, 99999)}")
    page.get_by_role("button", name="Continue", exact=True).click(); page.wait_for_url("**/home")
    page.goto(B + "/plants/new"); page.get_by_role("button", name="Tomato").click()
    page.get_by_label("Name or number").fill("Tomato row 9"); page.get_by_role("button", name="Save").click()
    page.wait_for_url(lambda u: "/plants/" in u and not u.endswith("/new")); pid = page.url.rsplit("/", 1)[1]
    page.get_by_role("button", name="in 3 days").click()
    page.locator("textarea").fill("Yellowing on two lower leaves"); page.get_by_role("button", name="Save").click()
    page.wait_for_selector("text=Yellowing on two lower leaves")
    psql(f"update plant_health_logs set reassess_on=current_date-1 where plant_id='{pid}'")   # make it due

    page.goto(B + "/weather"); page.get_by_role("button", name="Use my current location").click()
    page.wait_for_selector("text=Good times to spray")
    page.goto(B + "/alerts"); page.wait_for_selector("text=Next 7 days")
    page.goto(B + "/settings"); page.wait_for_selector("text=Offline disease check")
    page.get_by_role("button", name="Download").click()
    page.wait_for_selector("[data-testid=ondevice-ready]", timeout=60_000)
    out["model_ready"] = page.inner_text("[data-testid=ondevice-ready]")
    shot(page, "p9_01_settings_model")

    # visit screens online once (and let the background refresh run), make sure the service worker controls the page
    for path in ("/home", "/history", "/library", f"/plants/{pid}"): page.goto(B + path); page.wait_for_timeout(500)
    page.evaluate("navigator.serviceWorker.ready.then(() => true)")
    page.reload(); page.wait_for_timeout(800)
    out["sw_controls"] = page.evaluate("!!navigator.serviceWorker.controller")
    out["persist_requested"] = page.evaluate("navigator.storage.persisted()")

    # ---------- offline, after an app restart ----------
    ctx.set_offline(True)
    page.goto(B + "/home"); page.wait_for_selector("[data-testid=offline-banner]")
    out["offline_home"] = True
    out["banner"] = page.inner_text("[data-testid=offline-banner]").replace("\n", " | ")
    out["home_reminder_offline"] = page.get_by_text("Tomato row 9").count() > 0
    out["home_weather_tile_offline"] = "°C" in page.locator("a[href='/weather']").inner_text()
    page.goto(B + "/alerts"); page.wait_for_selector("text=Next 7 days", timeout=10_000)
    out["risk_page_offline"] = page.locator("ul.space-y-3 > li").count()
    page.goto(B + "/weather"); page.wait_for_selector("text=Good times to spray", timeout=10_000)
    out["weather_page_offline"] = True
    page.goto(B + "/home"); page.wait_for_selector("[data-testid=offline-banner]")
    page.get_by_role("button", name="Mark checked").first.click(); page.wait_for_timeout(500)
    out["reminder_hidden_after_check"] = page.get_by_role("button", name="Mark checked").count() == 0
    shot(page, "p9_02_offline_home", full=False)

    t0 = time.time()
    first_result_shot = False
    for k, (path, crop) in enumerate(IMAGES):
        page.goto(f"{B}/scan?crop={crop}")
        try:
            page.wait_for_selector("[role=radio][aria-checked=true]", timeout=10_000)
        except Exception:
            page.screenshot(path=f"{OUT}/p9_fail.png"); raise RuntimeError(f"scan {k} {path} {crop}: " + page.inner_text("body")[:300])
        page.set_input_files("[data-testid=gallery-input]", path)
        page.wait_for_selector("text=Retake")
        page.get_by_role("button", name="Check this leaf").click(); page.wait_for_url("**/result/*")
        page.wait_for_selector("text=Checked on this phone", timeout=30_000)
        if not first_result_shot:
            shot(page, "p9_03_offline_result"); first_result_shot = True
    out["offline_scans"] = len(IMAGES)
    out["offline_scan_s_avg"] = round((time.time() - t0) / len(IMAGES), 2)
    pending = page.evaluate(IDB_ALL, ["ph-http-pending", "items"])
    device = {v["scan"]["id"]: v["scan"]["device"] for _, v in pending}
    out["device_answers"] = sum(1 for d in device.values() if d)
    out["device_ms_median"] = sorted(d["ms"] for d in device.values() if d)[len(device) // 2]

    page.goto(B + "/history"); page.wait_for_timeout(600)
    out["history_on_phone_chips"] = page.get_by_text("On phone").count()
    shot(page, "p9_04_offline_history", full=False)
    page.goto(B + "/library"); page.wait_for_timeout(500)
    page.get_by_text("Early blight").first.click(); page.wait_for_timeout(500)
    out["library_offline"] = "Symptoms" in page.inner_text("main") or "symptom" in page.inner_text("main").lower()
    page.goto(f"{B}/plants/{pid}"); page.wait_for_selector("text=Add to record")
    page.locator("textarea").fill("Removed two leaves (offline)"); page.get_by_role("button", name="Save").click()
    page.wait_for_selector("[data-testid=log-pending]")
    out["offline_note_pending"] = page.locator("[data-testid=log-pending]").count()
    shot(page, "p9_05_offline_plant")
    page.goto(B + "/home"); page.wait_for_selector("[data-testid=offline-banner]")
    out["banner_waiting"] = page.inner_text("[data-testid=offline-banner]").replace("\n", " | ")

    page.evaluate("localStorage.setItem('ph.lang','kn')"); page.reload(); page.wait_for_timeout(1200)
    out["kn_font_loaded_offline"] = page.evaluate("document.fonts.load('16px \"Noto Sans Kannada\"', 'ಕ').then(f => f.length > 0)")
    shot(page, "p9_06_offline_kn", full=False)
    page.evaluate("localStorage.setItem('ph.lang','en')")

    # ---------- back online: sync and compare ----------
    ctx.set_offline(False)
    page.goto(B + "/home")
    for _ in range(60):
        if not page.evaluate(IDB_ALL, ["ph-http-pending", "items"]) and not page.evaluate(IDB_ALL, ["ph-http-outbox", "ops"]): break
        page.wait_for_timeout(1000)
    out["synced_all"] = not page.evaluate(IDB_ALL, ["ph-http-pending", "items"]) and not page.evaluate(IDB_ALL, ["ph-http-outbox", "ops"])
    mapping = dict(page.evaluate(IDB_ALL, ["ph-http-map", "ids"]))
    token = json.loads(page.evaluate("localStorage.getItem('ph.session')"))["token"]
    server = page.evaluate("""async ([ids, token]) => Promise.all(ids.map(id => fetch('http://localhost:8000/api/scans/' + id,
        { headers: { Authorization: 'Bearer ' + token } }).then(r => r.json())))""", [[mapping[k] for k in device], token])
    rows = []
    for (lid, d), s in zip(device.items(), server):
        sp = {p["disease_id"]: p["p"] for p in s["predictions"]}
        dp = {p["disease_id"]: p["p"] for p in d["predictions"]}
        rows.append({"top_device": d["predictions"][0]["disease_id"], "top_server": s["predictions"][0]["disease_id"],
                     "status_device": d["status"], "status_server": s["status"],
                     "max_abs_dp": max(abs(dp[k] - sp.get(k, 0)) for k in dp)})
    out["parity_n"] = len(rows)
    out["parity_top1_agree"] = sum(r["top_device"] == r["top_server"] for r in rows)
    out["parity_status_agree"] = sum(r["status_device"] == r["status_server"] for r in rows)
    out["parity_max_abs_dp"] = round(max(r["max_abs_dp"] for r in rows), 4)
    out["parity_mean_abs_dp"] = round(sum(r["max_abs_dp"] for r in rows) / len(rows), 5)
    json.dump(rows, open(f"{OUT}/p9_parity.json", "w"), indent=1)

    out["note_on_server"] = psql(f"select count(*)||'|'||bool_and(client_id is not null) from plant_health_logs where plant_id='{pid}' and note like 'Removed two leaves%'")
    out["reminder_checked_on_server"] = psql(f"select reassess_done_at is not null from plant_health_logs where plant_id='{pid}' and note like 'Yellowing%'")
    page.goto(f"{B}/plants/{pid}"); page.wait_for_selector("text=Removed two leaves")
    out["pending_chip_gone"] = page.locator("[data-testid=log-pending]").count() == 0
    out["banner_gone"] = page.locator("[data-testid=offline-banner]").count() == 0
    b.close()

out["errors"] = [e for e in errors if "favicon" not in e and not e.startswith(("INFO: [", "WARNING: [")) and "Created TensorFlow Lite" not in e][:8]   # LiteRT logs its start-up at console.error level
out["overflow"] = overflow
print(json.dumps(out, indent=1, ensure_ascii=False))
