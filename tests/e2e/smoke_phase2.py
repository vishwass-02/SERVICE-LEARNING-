import json, sys
from playwright.sync_api import sync_playwright

BASE = "http://localhost:4173"
OUT = "tests/e2e/shots"
import os; os.makedirs(OUT, exist_ok=True)
issues, overflow = [], []

def check(page, name):
    page.wait_for_timeout(350)
    w = page.evaluate("[document.documentElement.scrollWidth, document.documentElement.clientWidth]")
    if w[0] > w[1]: overflow.append((name, w))
    small = page.evaluate("""() => [...document.querySelectorAll('button, a.btn, a.btn-primary, a.btn-secondary, nav a')]
      .filter(e => e.offsetParent).map(e => { const r = e.getBoundingClientRect(); return [e.innerText.trim().slice(0,20), Math.round(r.width), Math.round(r.height)] })
      .filter(([, w, h]) => h < 40 || w < 40)""")
    if small: issues.append((name, "small-targets", small[:5]))
    page.screenshot(path=f"{OUT}/{name}.png", full_page=True)

with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--no-sandbox"])
    ctx = b.new_context(viewport={"width": 375, "height": 812}, device_scale_factor=2, is_mobile=True, has_touch=True)
    page = ctx.new_page()
    errors = []
    page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
    page.on("pageerror", lambda e: errors.append(str(e)))

    page.goto(BASE); page.wait_for_url("**/onboarding")
    check(page, "01_language")
    page.get_by_role("radio", name="English").click()
    page.get_by_role("button", name="Continue").click(); check(page, "02_onboard1")
    page.get_by_role("button", name="Next").click(); page.get_by_role("button", name="Next").click()
    page.get_by_role("button", name="Get started").click(); page.wait_for_url("**/login")
    page.get_by_role("button", name="Continue", exact=True).click()
    assert page.get_by_text("Enter a 10-digit").is_visible(), "phone validation"
    page.get_by_label("Your name").fill("Vishwas"); page.get_by_label("Mobile number").fill("9876543210")
    check(page, "03_login")
    page.get_by_role("button", name="Continue", exact=True).click(); page.wait_for_url("**/home")
    check(page, "04_home_empty")

    # Register a plant
    page.goto(BASE + "/plants/new")
    page.get_by_role("button", name="Tomato").click()
    page.get_by_label("Name or number").fill("Tomato row 3")
    page.get_by_role("button", name="Save").click(); page.wait_for_url("**/plants/*")
    page.wait_for_selector("img[alt^='QR']"); check(page, "05_plant_detail")
    plant_url = page.url

    # Quality rejection: dark image
    page.goto(BASE + "/scan")
    page.get_by_role("radio", name="Tomato").click()
    page.set_input_files("[data-testid=gallery-input]", "tests/e2e/dark.jpg")
    page.wait_for_selector("text=Too dark"); check(page, "06_scan_dark")
    page.get_by_role("button", name="Retake").click()
    page.set_input_files("[data-testid=gallery-input]", "tests/e2e/blurry.jpg")
    page.wait_for_selector("text=blurry")
    page.get_by_role("button", name="Retake").click()

    # Good image, linked to plant
    page.set_input_files("[data-testid=gallery-input]", "tests/e2e/leaf.jpg")
    page.wait_for_selector("text=Check this leaf")
    page.get_by_label("Link to a plant (optional)").select_option(label="Tomato row 3")
    check(page, "07_scan_ready")
    page.get_by_role("button", name="Check this leaf").click()
    page.wait_for_url("**/result/*"); page.wait_for_selector("text=Demo result")
    check(page, "08_result")
    body = page.inner_text("main")
    result_kind = "uncertain" if "Not sure" in body else "healthy" if "Looks healthy" in body else "disease"
    if result_kind == "disease":
        page.get_by_role("link", name="What should I do?").click(); page.wait_for_url("**/treatment/*")
        check(page, "09_treatment")
        assert "consult your local Krishi Vigyan Kendra" in page.inner_text("main"), "chemical must be hidden"

    # Every crop once, to exercise uncertain + disease paths
    kinds = {}
    for crop in ["Potato", "Rice (Paddy)", "Maize", "Chilli"]:
        page.goto(BASE + "/scan"); page.get_by_role("radio", name=crop).click()
        page.set_input_files("[data-testid=gallery-input]", "tests/e2e/leaf.jpg")
        page.get_by_role("button", name="Check this leaf").click(); page.wait_for_url("**/result/*")
        page.wait_for_selector("text=Demo result"); t = page.inner_text("main")
        kinds[crop] = "uncertain" if "Not sure" in t else "healthy" if "Looks healthy" in t else "disease"
        if kinds[crop] == "uncertain": check(page, "10_result_uncertain")

    # Offline scan -> pending -> sync
    ctx.set_offline(True)
    page.goto(BASE + "/scan") if False else page.evaluate("history.pushState({},'', '/scan'); dispatchEvent(new PopStateEvent('popstate'))")
    page.wait_for_selector("text=You are offline")
    page.get_by_role("radio", name="Tomato").click()
    page.set_input_files("[data-testid=gallery-input]", "tests/e2e/leaf.jpg")
    page.get_by_role("button", name="Check this leaf").click(); page.wait_for_url("**/result/*")
    page.wait_for_selector("text=Saved"); check(page, "11_offline_saved")
    page.evaluate("history.pushState({},'', '/history'); dispatchEvent(new PopStateEvent('popstate'))")
    page.wait_for_selector("text=Waiting for internet"); check(page, "12_history_pending")
    ctx.set_offline(False)
    page.wait_for_function("!document.body.innerText.includes('Waiting for internet')", timeout=8000)
    check(page, "13_history_synced")

    for path, name in [("/home", "14_home"), ("/library", "15_library"), ("/library/rice_blast", "16_disease"),
                       ("/weather", "17_weather"), ("/alerts", "18_alerts"), ("/sensors", "19_sensors"),
                       ("/settings", "20_settings"), ("/admin", "21_admin"), ("/nope", "22_404"), ("/plants", "23_plants")]:
        page.goto(BASE + path); page.wait_for_load_state("networkidle"); check(page, name)

    # Library search + crop filter
    page.goto(BASE + "/library?crop=chilli"); n = page.locator("main ul li").count()
    page.get_by_label("Search diseases").fill("whitefly")
    # QR resolver
    page.goto(plant_url); token_url = page.evaluate("document.querySelector(\"img[alt^='QR']\") && 1")

    # Kannada
    page.goto(BASE + "/settings"); page.get_by_role("radio", name="ಕನ್ನಡ").click()
    page.goto(BASE + "/home"); page.wait_for_selector("text=ಗಿಡವನ್ನು ಸ್ಕ್ಯಾನ್ ಮಾಡಿ"); check(page, "24_home_kn")
    page.goto(BASE + "/scan"); check(page, "25_scan_kn")
    page.get_by_role("radio", name="हिन्दी").count()

    manifest = page.evaluate("fetch('/manifest.json').then(r => r.json())")
    sw = page.evaluate("navigator.serviceWorker.getRegistration().then(r => !!r)")
    b.close()

print(json.dumps({"first_result": result_kind, "per_crop": kinds, "chilli_list": n, "overflow": overflow,
                  "small_targets": issues, "console_errors": errors[:10], "manifest_icons": len(manifest["icons"]), "sw_registered": sw}, indent=1, ensure_ascii=False))
