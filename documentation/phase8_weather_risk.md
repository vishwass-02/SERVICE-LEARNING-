# Phase 8: Weather forecasting and disease-risk alerts

Replaces the Phase 3 placeholder (daily averages over 3 days) with published, hourly disease-forecasting models, a 7-day risk outlook, forecast alerts, spray-timing advice and a scheduled job.

**What a risk level means:** the weather has favoured, or is forecast to favour, infection. It does not say a plant is diseased. The app says this at the top of the risk screen.

## Models (`backend/app/risk_engine/models.py`)

| Disease(s) | Model | Rule | Status |
|---|---|---|---|
| Potato late blight | **JHULSACAST** (ICAR-CPRI, Punjab calibration) | 7-day moving sum: ≥ 90 h with RH > 85% **and** ≥ 115 h at 7.2–26.6 °C → late blight expected within ~10 days. *Rising* = both sums ≥ ⅔ of threshold (our addition) | Published model; calibrated for north-Indian plains, not Karnataka |
| Tomato late blight | JHULSACAST | as above (same pathogen) | Provisional: calibrated on potato |
| Tomato early blight | **TOM-CAST** | Daily severity value 0–4 from leaf-wetness hours × mean temperature while wet (UC IPM table, after FAST, Madden et al. 1978). Accumulates since the last recorded spray (max 14 days). ≥ 15 → high (spray threshold), ≥ 10 → rising | Published model |
| Potato early blight | TOM-CAST | as above, threshold 15 (as used for potato in a 2023 China study) | Provisional for potato |
| Rice blast | **CRRI night rule** | Night (18:00–06:00) favourable if its minimum is 15–24 °C with ≥ 6 h at RH ≥ 90%. 7 nights: ≥ 5 → high, ≥ 3 → rising | Provisional: thresholds read from CRRI (1971) + UAS Bangalore (2022) findings, not a calibrated model |
| All other diseases with `rule_hints` | Favourable-hours rule | Day favourable if ≥ 8 h with temperature in the KB range and RH ≥ KB minimum (and wet, if leaf wetness needed). 7 days: ≥ 4 → high, ≥ 2 → rising. Bacterial leaf blight steps up one level after a storm day (≥ 20 mm rain with wind ≥ 25 km/h) | Provisional: our thresholds |
| Tomato yellow leaf curl, chilli leaf curl | none | Whitefly-borne; shown as a note: "Weather can't predict this. Check leaf undersides for whiteflies twice a week." | — |

**Leaf wetness isn't measured.** An hour counts as wet if RH ≥ 90% or rain ≥ 0.1 mm. This is a common proxy; Phase 10 sensors can replace it with a real leaf-wetness reading.

**Spraying resets TOM-CAST.** A treatment logged on any plant of that crop on the farm (category chemical, biological or organic, from Phase 7) restarts the count from the next day, as TOM-CAST intends. Cultural practices don't reset it.

**Outlook.** The same model is run on windows ending at 23:00 on each of the next 7 days, using forecast hours. The farmer sees one cell per day: ○ low, ↗ rising, ▲ high. The shape carries the meaning as well as the colour.

Sources are in `knowledge_base/references.json`; a test fails if a model cites an id that isn't there. Each risk card's *How this is worked out* panel lists the model name, a provisional flag where applicable, and links to its sources.

## Weather

`app/services/weather.py` makes one Open-Meteo request per farm per 30 minutes. It fetches 14 past days plus a 7-day forecast, hourly temperature, RH, rain, rain probability and wind. Past hours are stored in `weather_readings`.

**Spray windows** are daylight hours (06–18) in the next 3 days that have no rain in that hour or the next 4 (and rain chance < 40%), wind < 15 km/h and temperature < 32 °C, in runs of at least 2 hours. The screen notes that the product label's rain-free time takes precedence.

## Alerts

`services/risk.write_alerts` raises one active alert per farm and disease:

- **now:** current level is high (valid 24 h).
- **forecast:** high is expected within 3 days (valid until the end of that day). If it comes true, the same alert becomes *now* rather than duplicating.

Alerts are written by the service role; farmers can only read them and mark them read (RLS, tested). **`python -m app.jobs.risk_scan`** evaluates every farm that has a location and active plants. `render.yaml` schedules it every 3 hours (Render cron is a paid feature; without it, alerts are still raised when the farmer opens the app). Alerts are in-app only; SMS and push need a messaging provider and are not part of V1.

## Bug found and fixed while testing

When a farmer added plants **before** sharing their location, sharing it created a second, empty farm. Risk then covered every crop and ignored the farmer's sprays. Now:

- new plants join the farmer's farm;
- sharing location updates that farm (`PATCH /api/farms/{id}`);
- plants without a farm are adopted when one is created or updated.

Regression test: `test_plants_added_before_location_are_covered`.

## Demo mode parity

`frontend/src/lib/risk.ts` is a line-for-line TypeScript port of the models and spray windows. The demo uses it on generated weather (cool humid nights, a showery spell around today). `tests/test_risk_parity.py` runs both engines on 40 randomised 21-day weather series against every KB disease and requires identical output. TOM-CAST's temperature rounding is half-up in both, since Python's `round` would otherwise differ from JavaScript's.

## API

| Method | Path | Change |
|---|---|---|
| GET | `/api/weather?farm_id=` | 7 days (+ rain chance, max wind, wet hours) and `spray_windows` |
| GET | `/api/risk/{farm_id}` | now `{items, notes, generated_at, data_through, observed_through}`; each item has `model, provisional, sources, level, metrics, thresholds, outlook[7], peak_level, first_high_on` |
| GET | `/api/alerts` | adds `crop_id`, `active`; active first |
| PATCH | `/api/farms/{id}` | new (location, name, district, area) |

## Verification

| Check | Result |
|---|---|
| Backend tests | 124 pass. 35 model unit tests: the full DSV table, JHULSACAST thresholds and 7-day window, blast nights including the unfinished-night edge case, generic rule and storm step-up, vector notes, outlook timing, spray windows (rain, wind, daylight, rain chance), sources present. 11 API tests: response shape, forecast alert turning into *now*, spray reset (and cultural practice not resetting), weather days and spray windows, archived plants excluded, alert privacy, scheduled job (idempotent; only farms with plants call the weather API), plants added before location, farm PATCH privacy. Plus TS↔Python parity |
| ML tests | 13 pass (unchanged) |
| Phase 7 browser test | still passes |
| `tests/e2e/fullstack_phase8_risk.py` (real API, fake Open-Meteo scenarios) | Location shared → 7-day forecast and spray windows. Risk shows only the farmer's crops (tomato, rice) on one farm, high/rising/low with reasons, a 7-cell outlook, the whitefly note, sources under *How*. Home shows "2 new" and the top risk. *Got it* clears an alert. Crop filter works. Logging a Trichoderma spray drops tomato early blight from high (score 19) to low ("counting from the day after your spray"). A dry-weather account is all low, says "No high risk" and has 3 spray windows. Kannada renders. Demo mode shows all three levels, alerts and spray windows. No console errors, no horizontal overflow at 375 px |

## Not validated: needed before relying on it

1. **Local validation.** None of these models has been tested against disease records from Karnataka. With a KVK or UAS-B pathologist: collect first-appearance dates for late blight (Hassan/Kolar potato), early blight and blast for 2–3 seasons, rerun the engine on historical Open-Meteo data for those places (its archive API), and tune the thresholds. Until then every card says where its rule came from and flags the provisional ones.
2. Open-Meteo is a model-based regional estimate. Humidity near a canopy, and so leaf wetness, is usually higher than it reports.
3. The rule thresholds marked *ours* (rising levels, the generic rule, storm step-up, spray-window limits) need expert review, alongside the Phase 6 knowledge-base review packet.
