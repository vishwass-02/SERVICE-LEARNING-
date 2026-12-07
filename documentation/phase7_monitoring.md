# Phase 7: Individual plant health monitoring

Turns a plant record (Phase 3) and its scans (Phases 5–6) into a monitoring tool: is this plant getting better or worse, what was done about it, and when to look again.

## What a farmer sees

| Screen | What it shows |
|---|---|
| **My plants** | One row per plant with its status badge (icon + words + colour), last result and damage %, last scan date, next check date (red when due), and a link to print the QR labels |
| **Plant page** | Status and change since last scan; *Damage over time* chart; first-vs-latest photos (with a damage-map toggle); *Add to record* (note or treatment); one timeline of scans and records; QR code; report; edit name; archive |
| **Home** | *Check again* card listing reminders due today or overdue, with a one-tap *Mark checked* button |
| **Health report** (`/plants/:id/report`) | Printable A4 page: status, trend, first vs latest, scan table, treatments table (date, type, product, dose), notes, AI disclaimer. *Print / save as PDF* uses the browser's print dialog; buttons are hidden in print |
| **QR labels** (`/plants/qr-sheet`) | A4 sheet of cut-out labels (3 per row in print), one per active plant. Each code opens `/p/<token>`, which resolves to that plant |

## Status rules (`backend/app/services/health.py`, mirrored in `frontend/src/lib/health.ts`)

Only *confident* scans count (uncertain scans are skipped).

| Status | Rule |
|---|---|
| `not_checked` | no confident scan yet |
| `healthy` | latest confident scan is a healthy class |
| `needs_attention` | latest is a disease, but there's no earlier scan of the **same** disease with a severity to compare |
| `improving` / `worsening` | severity changed by ≥ 5 points (`CHANGE_PTS`) versus the previous scan of the same disease |
| `stable` ("No clear change") | changed by less than 5 points |

The 5-point threshold is deliberately coarse. Severity comes from one leaf photo and the U-Net (Phase 6) has roughly ±2 point bias on synthetic data, so smaller changes are noise. The change is shown in whole points for the same reason.

## Records and reminders

`plant_health_logs` gained (migration `007_monitoring.sql`) `kind` (`note` | `treatment` | `scan`), `treatment_category` (cultural / biological / organic / chemical / other), `dose`, `applied_on`, `reassess_done_at`; `plants` gained `archived_at`.

- A treatment record needs a category and either a product or a note; `applied_on` can't be in the future (validated in the API schema).
- *Check again in 3 / 7 / 14 days* sets `reassess_on`. `GET /api/reminders?days_ahead=N` returns reminders that are overdue or due within N days and not yet checked, excluding archived plants. Home uses N=1.
- Choosing *Chemical* shows the treatment disclaimer. The app records what the farmer says they applied; it doesn't suggest chemical products or doses (those stay gated by the Phase 6 expert review).
- Archiving keeps all history but removes the plant from the list, the reminders and the QR sheet.

## API added

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/plants?include_archived=` | list now includes status, change_pts, last scan, next check |
| PATCH | `/api/plants/{id}` | rename, planted date, `archived: true/false` |
| GET | `/api/plants/{id}/summary` | status, trend points, first/latest photos (signed URLs), treatments, next check |
| POST | `/api/plants/{id}/logs` | note or treatment (`kind` required) |
| POST | `/api/plants/{id}/logs/{log_id}/checked` | mark a reminder done |
| GET | `/api/reminders?days_ahead=` | due/overdue reminders |

All of them go through `user_tx`, so row-level security applies; `test_monitoring.py` includes a cross-user privacy test.

## Trend chart

`frontend/src/components/SeverityTrend.tsx` is a hand-written SVG (no chart library) following the dataviz spec. It has a single series, so there's no legend (the title names it). It draws a 2px line, dots with a white ring, a 10% area wash, hairline grid and provisional band edges at 5% and 25% with Low / Moderate / High labels, and a value label on the latest point only. A crosshair tooltip appears on hover, touch or arrow keys (value first). A *Show as table* toggle gives every value as text. Fewer than 2 points shows "Scan this plant at least twice…".

## Verification

| Check | Result |
|---|---|
| Backend tests | 78 pass (18 new in `test_monitoring.py`: status rules, summary/trend, first-vs-latest, treatment validation, reminders incl. overdue/checked, archive, privacy, real scan in trend) |
| ML tests | 13 pass (unchanged) |
| `tests/e2e/fullstack_phase7_monitoring.py` (real API + synthetic models) | new plant → *Not checked yet*; 3 scans pinned to an 18 → 12 → 6% course → *Improving*, "−6 pts since last scan", 3 chart points, tooltip, table view; treatment stored as `treatment\|biological\|Trichoderma viride\|10 g/L\|+3 days`; overdue reminder on home → *Mark checked* clears it; report shows scans and treatment, print hides buttons, A4 PDF generated; QR sheet has one label per plant; archive hides plant. No console errors, no horizontal overflow at 375px |
| Same flow on the on-device demo mock | trend, record, next check and report all work offline |

The e2e test sets scan dates and severities directly in the database. The synthetic model gives the same severity for the same image, so this is the only way to exercise *Improving* deterministically. Everything else goes through the UI.

## Known limits

- Severity compares one leaf photo against another. The caveat ("compare like with like…") is shown beside the chart and the photos. Real-world validation needs the PlantSeg-trained model (Phase 6, pending Colab).
- Reminders are in-app only. Push notifications and SMS belong to Phase 8/10 (alerts) and need a notification service.
- Kannada and Hindi strings for Phase 7 are machine-drafted, like the earlier ones, and need native-speaker review.
