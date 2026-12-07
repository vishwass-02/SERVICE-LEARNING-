"""Records a phone-size walkthrough of the full website (real backend on :8000, website on :4173)."""
import os, random, shutil, glob
from playwright.sync_api import sync_playwright

B = "http://localhost:4173"
FIX = "backend/tests/fixtures/images"
VID = "/tmp/walk_video"; shutil.rmtree(VID, ignore_errors=True)
W, H = 390, 844


def pause(p, s=1.4): p.wait_for_timeout(int(s * 1000))


def glide(p, px=600, steps=6):
    for _ in range(steps):
        p.mouse.wheel(0, px / steps); p.wait_for_timeout(120)
    pause(p, 1.0)


with sync_playwright() as pw:
    b = pw.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--no-sandbox"])
    ctx = b.new_context(viewport={"width": W, "height": H}, device_scale_factor=2, is_mobile=True, has_touch=True,
                        record_video_dir=VID, record_video_size={"width": W, "height": H},
                        geolocation={"latitude": 13.0712, "longitude": 77.7915}, permissions=["geolocation"])
    p = ctx.new_page()

    # first launch: language, sign in
    p.goto(B); pause(p, 1.5)
    if p.get_by_text("English").count():
        p.get_by_text("English").first.click(); pause(p, 0.8)
        p.get_by_role("button", name="Continue").click(); pause(p, 1)
    for _ in range(5):
        nxt = p.get_by_role("button", name="Next").or_(p.get_by_role("button", name="Get started"))
        if not nxt.count(): break
        nxt.first.click(); pause(p, 1.1)
    p.wait_for_selector("text=Your name"); pause(p, 0.6)
    p.get_by_label("Your name").press_sequentially("Vishwas", delay=60)
    p.get_by_label("Mobile number").press_sequentially(f"98765{random.randint(10000, 99999)}", delay=50); pause(p, 0.6)
    p.get_by_role("button", name="Continue", exact=True).click(); p.wait_for_url("**/home"); pause(p, 2)

    # weather: share location → forecast + spray windows
    p.locator("a[href='/weather']").first.click(); p.wait_for_url("**/weather"); pause(p, 1)
    p.get_by_role("button", name="Use my current location").click(); p.wait_for_selector("text=Good times to spray"); pause(p, 2)
    glide(p, 700); glide(p, 600)

    # add a plant
    p.goto(B + "/plants/new"); pause(p, 1)
    p.get_by_role("button", name="Tomato").click(); pause(p, 0.5)
    p.get_by_label("Name or number").press_sequentially("Tomato row 1", delay=60); pause(p, 0.5)
    p.get_by_role("button", name="Save").click(); p.wait_for_url(lambda u: "/plants/" in u and not u.endswith("/new")); pause(p, 1.8)
    pid = p.url.rsplit("/", 1)[1]

    # scan the plant (photo from the gallery) → server result with damage %
    p.get_by_role("link", name="Scan this plant").click(); p.wait_for_url("**/scan*")
    p.wait_for_selector("[role=radio][aria-checked=true]"); pause(p, 1.2)
    p.set_input_files("[data-testid=gallery-input]", f"{FIX}/tomato_early_blight.jpg"); p.wait_for_selector("text=Retake"); pause(p, 1.5)
    p.get_by_role("button", name="Check this leaf").click(); p.wait_for_url("**/result/*"); pause(p, 2.5)
    glide(p, 600); glide(p, 700); glide(p, 700)

    # disease risk from the weather models
    p.goto(B + "/alerts"); p.wait_for_selector("text=Next 7 days"); pause(p, 2.2)
    glide(p, 600); glide(p, 600)
    p.locator("summary").first.click(); pause(p, 1.8)

    # plant record: log a treatment with a reminder
    p.goto(f"{B}/plants/{pid}"); p.wait_for_selector("text=Add to record"); pause(p, 1.2)
    glide(p, 650)
    p.get_by_role("tab", name="Treatment applied").click(); pause(p, 0.6)
    p.get_by_role("button", name="Biological").click(); pause(p, 0.4)
    p.get_by_label("What was applied / done").press_sequentially("Trichoderma viride", delay=45)
    p.get_by_label("Dose (as on label)").press_sequentially("10 g/L", delay=45); pause(p, 0.4)
    p.get_by_role("button", name="in 3 days").click(); pause(p, 0.4)
    p.get_by_role("button", name="Save").click(); pause(p, 1.5)
    glide(p, 700)

    # Kannada
    p.goto(B + "/settings"); pause(p, 1.2)
    p.get_by_role("radio", name="ಕನ್ನಡ").click(); pause(p, 1.5)
    p.goto(B + "/home"); pause(p, 2.2)
    p.goto(B + "/alerts"); p.wait_for_timeout(1200); pause(p, 1.8)
    p.goto(B + "/settings"); pause(p, 0.8)
    p.get_by_role("radio", name="English").click(); pause(p, 1)

    # offline disease model
    p.get_by_role("button", name="Download").click(); p.wait_for_selector("[data-testid=ondevice-ready]", timeout=60_000); pause(p, 2)
    p.goto(B + "/home")
    p.wait_for_function("document.querySelector(\"a[href='/weather']\")?.innerText.includes('°C')", timeout=15_000); pause(p, 2.5)

    vpath = p.video.path()
    ctx.close(); b.close()

os.makedirs("/tmp/walk_out", exist_ok=True)
shutil.copy(vpath, "/tmp/walk_out/walkthrough.webm")
print("video:", vpath)
