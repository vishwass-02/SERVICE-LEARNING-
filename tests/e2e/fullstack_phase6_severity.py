"""Phase 6 full-stack: classifier + severity U-Net behind the API; result shows damage %, band and damage map."""
import json, os, subprocess
from playwright.sync_api import sync_playwright

FIX = "backend/tests/fixtures/images"
OUT = "tests/e2e/shots"; os.makedirs(OUT, exist_ok=True)
errors, overflow, out = [], [], {}

def psql(q):
    return subprocess.run(["psql", "-h", "/tmp/pgt", "-p", "5499", "-U", "postgres", "-d", "plant_health", "-tAc", q],
                          capture_output=True, text=True).stdout.strip()

def shot(page, name, full=True):
    page.wait_for_timeout(300)
    w = page.evaluate("[document.documentElement.scrollWidth, document.documentElement.clientWidth]")
    if w[0] > w[1]: overflow.append(name)
    page.screenshot(path=f"{OUT}/{name}.png", full_page=full)

def login(page, base, phone):
    page.goto(base); page.evaluate("localStorage.setItem('ph.lang','en'); localStorage.setItem('ph.onboarded','true')")
    page.goto(base + "/login")
    page.get_by_label("Your name").fill("Vishwas"); page.get_by_label("Mobile number").fill(phone)
    page.get_by_role("button", name="Continue", exact=True).click(); page.wait_for_url("**/home")

with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--no-sandbox"])
    ctx = b.new_context(viewport={"width": 375, "height": 812}, device_scale_factor=2, is_mobile=True)
    page = ctx.new_page()
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)

    # ---- real backend
    B = "http://localhost:4173"
    login(page, B, "9876543210")
    page.goto(B + "/scan"); page.get_by_role("radio", name="Rice (Paddy)").click()
    page.set_input_files("[data-testid=gallery-input]", f"{FIX}/rice_blast.jpg")
    page.get_by_role("button", name="Check this leaf").click(); page.wait_for_url("**/result/*")
    page.wait_for_selector("text=Visible leaf damage")
    sid = page.url.rsplit("/", 1)[1]
    out["db"] = psql(f"select top_disease_id||' | '||coalesce(severity_pct::text,'null')||' | '||coalesce(severity_band,'-')||' | '||coalesce(overlay_path,'-') from scans where id='{sid}'")
    text = page.inner_text("main")
    out["card_has_pct"] = "%" in text.split("Visible leaf damage")[1][:20]
    out["provisional_shown"] = "Provisional scale" in text
    if page.get_by_role("tab", name="Damage map").count():
        img = page.locator("img[alt='Damage map']")
        img.scroll_into_view_if_needed(); page.wait_for_timeout(300)
        out["overlay_loaded"] = img.evaluate("i => i.complete && i.naturalWidth") == 512
        shot(page, "01_result_severity")
        page.get_by_role("tab", name="Photo").click(); page.wait_for_timeout(200)
        out["photo_tab_switches"] = "_t.jpg" in img.get_attribute("src")
    else:
        shot(page, "01_result_severity")
    page.goto(B + "/history"); page.wait_for_selector("text=% damage"); shot(page, "02_history", full=False)
    psql("update users set is_admin=true where phone='+919876543210'")
    page.goto(B + "/admin"); page.wait_for_selector("text=synth-unet"); shot(page, "03_admin", full=False)
    out["admin_shows_severity_model"] = "Severity model" in page.inner_text("main")

    # ---- demo mode (no backend)
    page2 = ctx.new_page()
    login(page2, "http://localhost:4174", "9876500001")
    page2.goto("http://localhost:4174/scan"); page2.get_by_role("radio", name="Rice (Paddy)").click()
    page2.set_input_files("[data-testid=gallery-input]", f"{FIX}/rice_blast.jpg")
    page2.get_by_role("button", name="Check this leaf").click(); page2.wait_for_url("**/result/*")
    page2.wait_for_timeout(1500)
    t2 = page2.inner_text("main")
    out["demo_mode_named_disease_shows_severity"] = ("Possible disease" not in t2) or ("Visible leaf damage" in t2)
    shot(page2, "04_demo_mode")
    b.close()

print(json.dumps({**out, "overflow": overflow, "errors": errors[:5]}, indent=1))
