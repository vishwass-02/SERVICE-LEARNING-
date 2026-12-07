"""Phase 8 full-stack: location → weather (7-day + spray windows) → disease risk with outlook and alerts →
spray logged on a plant resets TOM-CAST → home tile; dry-weather account; Kannada; demo mode.
Needs: fake Open-Meteo on :8099 (tests/e2e/fake_open_meteo.py), backend :8000, preview :4173 (API) and :4174 (demo)."""
import json, os, random
from playwright.sync_api import sync_playwright

OUT = "tests/e2e/shots"; os.makedirs(OUT, exist_ok=True)
errors, overflow, out = [], [], {}


def scenario(name):
    open("/tmp/ometeo_scenario", "w").write(name)


def shot(page, name, full=True):
    page.wait_for_timeout(400)
    w = page.evaluate("[document.documentElement.scrollWidth, document.documentElement.clientWidth]")
    if w[0] > w[1]: overflow.append(name)
    page.screenshot(path=f"{OUT}/{name}.png", full_page=full)


def login(page, base, lang="en"):
    page.goto(base); page.evaluate(f"localStorage.setItem('ph.lang','{lang}'); localStorage.setItem('ph.onboarded','true')")
    page.goto(base + "/login")
    page.get_by_label("Your name").fill("Vishwas"); page.get_by_label("Mobile number").fill(f"98765{random.randint(10000, 99999)}")
    page.get_by_role("button", name="Continue", exact=True).click(); page.wait_for_url("**/home")


def new_plant(page, base, crop, label):
    page.goto(base + "/plants/new"); page.get_by_role("button", name=crop).click()
    page.get_by_label("Name or number").fill(label); page.get_by_role("button", name="Save").click()
    page.wait_for_url(lambda u: "/plants/" in u and not u.endswith("/new")); return page.url.rsplit("/", 1)[1]


with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--no-sandbox"])
    mk = lambda: b.new_context(viewport={"width": 375, "height": 812}, device_scale_factor=2, is_mobile=True,
                               geolocation={"latitude": 13.0712, "longitude": 77.7915}, permissions=["geolocation"])
    ctx = mk(); page = ctx.new_page()
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on("console", lambda m: errors.append(m.text) if m.type == "error" and "400" not in m.text else None)

    B = "http://localhost:4173"
    scenario("showery_spell")
    login(page, B)
    tomato = new_plant(page, B, "Tomato", "Tomato row 1")
    new_plant(page, B, "Rice (Paddy)", "Paddy plot")

    # location → weather
    page.goto(B + "/weather"); page.get_by_role("button", name="Use my current location").click()
    page.wait_for_selector("text=Good times to spray")
    main = page.inner_text("main")
    out["weather_days"] = page.locator("main ul.card > li").count()
    out["spray_windows"] = page.locator("main .chip.tabular-nums").count()
    shot(page, "p8_01_weather")

    # risk page
    page.goto(B + "/alerts"); page.wait_for_selector("text=Next 7 days")
    main = page.inner_text("main")
    out["risk_cards"] = page.locator("main li .card, main ul.space-y-3 > li").count()
    out["crop_filter"] = page.get_by_role("tab").count()
    out["has_high"] = "High risk" in main
    out["vector_note"] = "Spread by whiteflies" in main
    out["alerts_listed"] = page.get_by_role("button", name="Got it").count()
    out["outlook_cells"] = page.locator("ol[aria-label='Next 7 days']").first.locator("li").count()
    out["tomcast_sentence"] = "Leaf-wetness score" in main
    out["blast_sentence"] = "nights cool" in main
    shot(page, "p8_02_risk")
    page.locator("ul.space-y-3 > li", has_text="Early blight").first.locator("summary").click(); page.wait_for_timeout(200)
    out["how_has_sources"] = page.locator("details[open] a[href^='http']").count()
    shot(page, "p8_03_risk_how", full=False)

    # home tile with unread count, then mark one read
    page.goto(B + "/home"); page.wait_for_timeout(800)
    out["farms"] = page.evaluate("fetch('http://localhost:8000/api/farms',{headers:{Authorization:'Bearer '+JSON.parse(localStorage.getItem('ph.session')||'{}').token}}).then(r=>r.json()).then(f=>f.length).catch(()=>-1)")
    out["home_tile"] = page.locator("a[href='/alerts']").inner_text().replace("\n", " | ")
    shot(page, "p8_04_home", full=False)
    page.goto(B + "/alerts"); page.wait_for_selector("text=Next 7 days")
    n0 = page.get_by_role("button", name="Got it").count()
    page.get_by_role("button", name="Got it").first.click(); page.wait_for_timeout(700)
    out["got_it_reduces"] = page.get_by_role("button", name="Got it").count() == n0 - 1

    # crop filter → rice only
    page.get_by_role("tab", name="Rice (Paddy)").click(); page.wait_for_timeout(200)
    main = page.inner_text("main")
    out["filter_rice_only"] = "Blast" in main and "Early blight" not in main

    # log a biological spray on the tomato yesterday → TOM-CAST restarts
    page.goto(f"{B}/plants/{tomato}"); page.wait_for_selector("text=Add to record")
    page.get_by_role("tab", name="Treatment applied").click()
    page.get_by_role("button", name="Biological").click()
    page.get_by_label("What was applied / done").fill("Trichoderma viride")
    from datetime import date, timedelta
    page.get_by_label("Applied on").fill((date.today() - timedelta(days=1)).isoformat())
    page.get_by_role("button", name="Save").click(); page.wait_for_timeout(800)
    page.goto(B + "/alerts"); page.wait_for_selector("text=Next 7 days")
    page.get_by_role("tab", name="Tomato").click(); page.wait_for_timeout(200)
    card = page.locator("ul.space-y-3 > li", has_text="Early blight").first
    out["after_spray"] = card.inner_text().replace("\n", " | ")[:220]
    out["reset_shown"] = "Counting from the day after your spray" in card.inner_text()
    shot(page, "p8_05_after_spray")

    # Kannada
    page.evaluate("localStorage.setItem('ph.lang','kn')"); page.reload(); page.wait_for_timeout(1200)
    shot(page, "p8_06_risk_kn", full=False)
    page.evaluate("localStorage.setItem('ph.lang','en')")

    # dry-weather account: nothing favourable, plenty of spray time
    scenario("dry")
    ctx2 = mk(); p2 = ctx2.new_page(); p2.on("pageerror", lambda e: errors.append("dry: " + str(e)))
    login(p2, B); new_plant(p2, B, "Potato", "Potato A")
    p2.goto(B + "/weather"); p2.get_by_role("button", name="Use my current location").click(); p2.wait_for_selector("text=Good times to spray")
    out["dry_spray_windows"] = p2.locator("main .chip.tabular-nums").count()
    p2.goto(B + "/alerts"); p2.wait_for_selector("text=Next 7 days")
    m2 = p2.inner_text("main")
    out["dry_all_low"] = "High risk" not in m2 and "Rising risk" not in m2 and p2.get_by_role("button", name="Got it").count() == 0
    p2.goto(B + "/home"); p2.wait_for_timeout(800)
    out["dry_home_tile"] = p2.locator("a[href='/alerts']").inner_text().replace("\n", " | ")
    scenario("showery_spell")

    # demo mode
    p3 = mk().new_page(); p3.on("pageerror", lambda e: errors.append("demo: " + str(e)))
    M = "http://localhost:4174"
    login(p3, M); new_plant(p3, M, "Tomato", "Demo tomato")
    p3.goto(M + "/alerts"); p3.wait_for_selector("text=Next 7 days")
    m3 = p3.inner_text("main")
    out["demo_risk_cards"] = p3.locator("ul.space-y-3 > li").count()
    out["demo_levels"] = [lv for lv in ("High risk", "Rising risk", "Low risk") if lv in m3]
    out["demo_alerts"] = p3.get_by_role("button", name="Got it").count()
    shot(p3, "p8_07_demo_risk")
    p3.goto(M + "/weather"); p3.wait_for_selector("text=Good times to spray")
    out["demo_spray_windows"] = p3.locator("main .chip.tabular-nums").count()
    b.close()

out["errors"] = [e for e in errors if "favicon" not in e][:8]
out["overflow"] = overflow
print(json.dumps(out, indent=1, ensure_ascii=False))
