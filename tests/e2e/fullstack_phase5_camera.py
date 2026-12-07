"""Phase 5 full-stack: in-app camera (fake device fed a known leaf) → backend → TFLite model → result.

Setup (from repo root):
  1. Backend running with MODELS_DIR set and the fixture model registered:
       python -m app.inference.register_model tests/fixtures/synth-smoke --activate --force-failing   (in backend/)
  2. Frontend built with VITE_API_URL=http://localhost:8000 and served on :4173 (vite preview --outDir dist-api)
  3. Fake camera video:  ffmpeg -loop 1 -i frame.png -t 3 -r 10 -pix_fmt yuv420p /tmp/e2e5/leaf.y4m
     (frame.png = backend/tests/fixtures/images/tomato_early_blight.jpg centred on a 1280x720 background)
"""
import json, os, subprocess
from playwright.sync_api import sync_playwright

B = "http://localhost:4173"
FIX = "backend/tests/fixtures/images"
OUT = "tests/e2e/shots"; os.makedirs(OUT, exist_ok=True)
errors, overflow = [], []

def psql(q):
    return subprocess.run(["psql", "-h", "/tmp/pgt", "-p", "5499", "-U", "postgres", "-d", "plant_health", "-tAc", q],
                          capture_output=True, text=True).stdout.strip()

def shot(page, name):
    page.wait_for_timeout(300)
    w = page.evaluate("[document.documentElement.scrollWidth, document.documentElement.clientWidth]")
    if w[0] > w[1]: overflow.append(name)
    page.screenshot(path=f"{OUT}/{name}.png")

def login(page, phone):
    page.goto(B); page.evaluate("localStorage.setItem('ph.lang','en'); localStorage.setItem('ph.onboarded','true')")
    page.goto(B + "/login")
    page.get_by_label("Your name").fill("Vishwas"); page.get_by_label("Mobile number").fill(phone)
    page.get_by_role("button", name="Continue", exact=True).click(); page.wait_for_url("**/home")

with sync_playwright() as p:
    # --- A: camera available (Chrome's fake camera plays our leaf video)
    b = p.chromium.launch(executable_path="/usr/bin/google-chrome", args=[
        "--no-sandbox", "--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream",
        "--use-file-for-fake-video-capture=/tmp/e2e5/leaf.y4m"])
    ctx = b.new_context(viewport={"width": 375, "height": 812}, device_scale_factor=2, is_mobile=True, permissions=["camera"])
    page = ctx.new_page()
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
    login(page, "9876543210")

    page.goto(B + "/scan"); page.get_by_role("radio", name="Tomato").click()
    page.get_by_role("button", name="Take photo").click()
    page.wait_for_selector("[role=dialog]")
    page.wait_for_function("document.querySelector('[data-testid=camera-video]')?.videoWidth > 0", timeout=10000)
    shot(page, "01_camera")
    vw = page.evaluate("document.querySelector('[data-testid=camera-video]').videoWidth")
    page.get_by_test_id("shutter").click()
    page.wait_for_selector("text=Check this leaf"); shot(page, "02_captured")
    page.get_by_role("button", name="Check this leaf").click(); page.wait_for_url("**/result/*")
    page.wait_for_selector("text=Model: synth-smoke"); shot(page, "03_result_camera")
    cam_result = page.inner_text("main")
    scan_id = page.url.rsplit("/", 1)[1]
    db_top = psql(f"select coalesce(top_disease_id,'(uncertain)')||' '||top_confidence||' '||(predictions->0->>'disease_id') from scans where id='{scan_id}'")

    # gallery path with another known image
    page.goto(B + "/scan"); page.get_by_role("radio", name="Rice (Paddy)").click()
    page.set_input_files("[data-testid=gallery-input]", f"{FIX}/rice_blast.jpg")
    page.get_by_role("button", name="Check this leaf").click(); page.wait_for_url("**/result/*")
    page.wait_for_selector("text=Model: synth-smoke"); shot(page, "04_result_gallery")
    gallery_result = page.inner_text("main")

    # admin page shows the active model
    uid = json.loads(page.evaluate("localStorage.getItem('ph.session')"))
    psql("update users set is_admin=true where phone='+919876543210'")
    page.goto(B + "/admin"); page.wait_for_selector("text=synth-smoke"); shot(page, "05_admin")
    admin_text = page.inner_text("main")
    b.close()

    # --- B: camera permission denied → falls back to the phone camera app
    b2 = p.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--no-sandbox", "--use-fake-device-for-media-stream", "--deny-permission-prompts"])
    ctx2 = b2.new_context(viewport={"width": 375, "height": 812}, is_mobile=True)
    page2 = ctx2.new_page()
    login(page2, "9876543211")
    page2.goto(B + "/scan"); page2.get_by_role("radio", name="Tomato").click()
    page2.get_by_role("button", name="Take photo").click()
    page2.wait_for_selector("text=Use phone camera instead", timeout=10000); shot(page2, "06_camera_denied")
    denied_text = page2.inner_text("main")
    b2.close()

print(json.dumps({
    "camera_frame_width": vw,
    "camera_top_prediction_is_early_blight": db_top.split()[-1] == "tomato_early_blight",
    "camera_result_named_or_not_sure": ("Early blight" in cam_result) or ("Not sure" in cam_result),
    "camera_result_demo_notice": "Demo result" in cam_result,
    "db_scan": db_top,
    "gallery_result_mentions_blast": "Blast" in gallery_result,
    "admin_shows_threshold": "0.8" in admin_text,
    "denied_note": "Camera permission is off." in denied_text,
    "overflow": overflow, "errors": errors[:5]}, indent=1))
