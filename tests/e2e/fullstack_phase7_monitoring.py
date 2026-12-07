"""Phase 7 full-stack: one plant scanned repeatedly -> trend + status, treatment log with reminder,
home reminder + mark checked, printable report (PDF), QR label sheet; then the same flow on the demo mock."""
import json, os, random, subprocess
from playwright.sync_api import sync_playwright

FIX = "backend/tests/fixtures/images"
OUT = "tests/e2e/shots"; os.makedirs(OUT, exist_ok=True)
errors, overflow, out = [], [], {}

def psql(q):
    r = subprocess.run(["psql", "-h", "/tmp/pgt", "-p", "5499", "-U", "postgres", "-d", "plant_health", "-tAc", q],
                          capture_output=True, text=True)
    if r.returncode or "ERROR" in r.stderr: raise RuntimeError(f"psql failed: {r.stderr}")
    return r.stdout.strip()

def shot(page, name, full=True):
    page.wait_for_timeout(400)
    w = page.evaluate("[document.documentElement.scrollWidth, document.documentElement.clientWidth]")
    if w[0] > w[1]: overflow.append(name)
    page.screenshot(path=f"{OUT}/{name}.png", full_page=full)

def login(page, base, phone):
    page.goto(base); page.evaluate("localStorage.setItem('ph.lang','en'); localStorage.setItem('ph.onboarded','true')")
    page.goto(base + "/login")
    page.get_by_label("Your name").fill("Vishwas"); page.get_by_label("Mobile number").fill(phone)
    page.get_by_role("button", name="Continue", exact=True).click(); page.wait_for_url("**/home")

def new_plant(page, base, label):
    page.goto(base + "/plants/new"); page.get_by_role("button", name="Tomato").click()
    page.get_by_label("Name or number").fill(label); page.get_by_role("button", name="Save").click()
    page.wait_for_url(lambda u: "/plants/" in u and not u.endswith("/new")); return page.url.rsplit("/", 1)[1]

def scan(page, base, pid, img):
    page.goto(f"{base}/scan?plant={pid}")
    page.wait_for_selector("[role=radio][aria-checked=true]")          # crop fixed from the plant record
    page.set_input_files("[data-testid=gallery-input]", f"{FIX}/{img}")
    page.wait_for_selector("text=Retake")
    page.get_by_role("button", name="Check this leaf").click(); page.wait_for_url("**/result/*")
    return page.url.rsplit("/", 1)[1]

def treatment(page, product, dose):
    page.get_by_role("tab", name="Treatment applied").click()
    page.get_by_role("button", name="Biological").click()
    page.get_by_label("What was applied / done").fill(product)
    page.get_by_label("Dose (as on label)").fill(dose)
    page.get_by_role("button", name="in 3 days").click()
    page.get_by_role("button", name="Save").click(); page.wait_for_timeout(600)

with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--no-sandbox"])
    ctx = b.new_context(viewport={"width": 375, "height": 812}, device_scale_factor=2, is_mobile=True)
    page = ctx.new_page()
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)

    # ================= real backend =================
    B = "http://localhost:4173"
    login(page, B, f"98765{random.randint(10000, 99999)}")      # fresh account each run
    pid = new_plant(page, B, "Tomato row 7")
    page.wait_for_selector("text=Not checked yet"); out["new_plant_status"] = "Not checked yet"
    page.wait_for_selector("text=Scan this plant at least twice")

    sids = [scan(page, B, pid, "tomato_early_blight.jpg") for _ in range(3)]
    # Pin the three scans to a realistic 3-week course (dates + severities) so the status rule is exercised deterministically.
    for sid, days, sev in zip(sids, (21, 12, 2), (18.4, 12.1, 6.3)):
        psql(f"update scans set captured_at=now()-interval '{days} days', severity_pct={sev}, severity_band=case when {sev}<5 then 'low' when {sev}<25 then 'moderate' else 'high' end, "
             f"top_disease_id='tomato_early_blight', top_confidence=0.91, status='completed' where id='{sid}'")
    out["scan_rows"] = psql(f"select count(*) from scans where plant_id='{pid}'")

    page.goto(f"{B}/plants/{pid}"); page.wait_for_selector("text=Damage over time")
    main = page.inner_text("main")
    out["status_improving"] = "Improving" in main
    out["change_text"] = "−6 pts since last scan" in main
    out["chart_drawn"] = page.locator("svg[aria-label='Visible leaf damage by scan date'] circle").count()
    out["compare_shown"] = "First vs latest" in main
    svg = page.locator("svg[aria-label='Visible leaf damage by scan date']")
    bb = svg.bounding_box(); page.mouse.move(bb["x"] + bb["width"] * 0.5, bb["y"] + bb["height"] * 0.5)
    page.wait_for_timeout(200); out["tooltip"] = page.locator("[role=status]").first.inner_text().replace("\n", " | ")
    shot(page, "p7_01_plant_detail")
    page.get_by_role("button", name="Show as table").click(); out["table_rows"] = page.locator("main table tbody tr").count()
    page.get_by_role("button", name="Show as chart").click()

    # treatment log with reminder
    treatment(page, "Trichoderma viride", "10 g/L")
    out["log_db"] = psql(f"select kind||'|'||treatment_category||'|'||treatment_applied||'|'||dose||'|'||(reassess_on-current_date) from plant_health_logs where plant_id='{pid}' and kind='treatment'")
    page.wait_for_selector("text=Trichoderma viride"); shot(page, "p7_02_after_treatment")

    # make that reminder due today and check the home card
    psql(f"update plant_health_logs set reassess_on=current_date-1 where plant_id='{pid}' and kind='treatment'")
    page.goto(B + "/home"); page.wait_for_selector("text=1 day overdue")
    shot(page, "p7_03_home_reminder", full=False)
    page.get_by_role("button", name="Mark checked").click(); page.wait_for_timeout(800)
    out["reminder_cleared"] = page.get_by_text("overdue").count() == 0
    out["reassess_done_db"] = psql(f"select reassess_done_at is not null from plant_health_logs where plant_id='{pid}' and kind='treatment'")

    page.goto(B + "/plants"); page.wait_for_selector("text=Tomato row 7"); shot(page, "p7_04_plants_list", full=False)
    out["list_status"] = "Improving" in page.inner_text("main")

    # report: screen + print PDF
    page.goto(f"{B}/plants/{pid}/report"); page.wait_for_selector("text=Plant health report")
    rep = page.inner_text("body")
    out["report_has_treatment"] = "Trichoderma viride" in rep and "10 g/L" in rep
    out["report_scan_rows"] = page.locator("table").first.locator("tbody tr").count()
    shot(page, "p7_05_report")
    page.emulate_media(media="print")
    out["print_hides_buttons"] = not page.get_by_role("button", name="Print / save as PDF").is_visible()
    page.emulate_media(media="screen")
    page.pdf(path=f"{OUT}/p7_report.pdf", format="A4", print_background=True)
    out["pdf_bytes"] = os.path.getsize(f"{OUT}/p7_report.pdf")

    # second plant + QR sheet
    new_plant(page, B, "Tomato row 8")
    page.goto(B + "/plants/qr-sheet"); page.wait_for_selector("img[alt='QR: Tomato row 8']")
    out["qr_labels"] = page.locator(".qr-label").count(); shot(page, "p7_06_qr_sheet")
    page.pdf(path=f"{OUT}/p7_qr_sheet.pdf", format="A4", print_background=True)

    # archive leaves list + reminders
    page.goto(f"{B}/plants/{pid}"); page.on("dialog", lambda d: d.accept())
    page.get_by_role("button", name="Archive plant").click(); page.wait_for_url("**/plants")
    page.wait_for_timeout(500); out["archived_hidden"] = "Tomato row 7" not in page.inner_text("main")
    out["archived_db"] = psql(f"select archived_at is not null from plants where id='{pid}'")

    # Kannada check of the plant page labels
    page.evaluate("localStorage.setItem('ph.lang','kn')")
    page.goto(B + "/plants"); page.wait_for_timeout(500); shot(page, "p7_07_plants_kn", full=False)
    page.evaluate("localStorage.setItem('ph.lang','en')")

    # ================= demo mock (no backend) =================
    page2 = ctx.new_page()
    page2.on("pageerror", lambda e: errors.append("mock: " + str(e)))
    M = "http://localhost:4174"
    login(page2, M, f"98765{random.randint(10000, 99999)}")
    mid = new_plant(page2, M, "Demo tomato")
    for _ in range(2): scan(page2, M, mid, "tomato_early_blight.jpg")
    page2.goto(f"{M}/plants/{mid}"); page2.wait_for_selector("text=Damage over time")
    out["mock_status"] = page2.locator("main .chip").first.inner_text()
    treatment(page2, "Neem oil", "5 ml/L")
    out["mock_log_shown"] = page2.get_by_text("Neem oil").count() > 0
    out["mock_next_check"] = "Next check" in page2.inner_text("main")    # +3 days: shown on the plant, not yet due on home
    page2.goto(f"{M}/plants/{mid}/report"); page2.wait_for_selector("text=Neem oil")
    out["mock_report_ok"] = True
    shot(page2, "p7_08_mock_detail")
    b.close()

out["errors"] = [e for e in errors if "favicon" not in e][:8]
out["overflow"] = overflow
print(json.dumps(out, indent=1))
