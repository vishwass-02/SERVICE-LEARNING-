# Software Requirements Specification — Plant Disease Detection Platform

| | |
|---|---|
| Version | 0.1 (Phase 1 baseline) |
| Date | 24 Nov 2026 |
| Status | Draft for team / guide review |
| Follows | IEEE 830-style structure, trimmed for a student project |

---

## 1. Introduction

### 1.1 Purpose
This document defines what the V1–V3 platform must do and how well it must do it. It is the reference for design, testing and the final evaluation. Every requirement has an ID (FR-x / NFR-x) so test cases and commits can point back to it.

### 1.2 Scope
A mobile-first Progressive Web App (PWA) that lets a farmer photograph a leaf, get a likely disease from a trained image classifier, see management guidance from a source-cited knowledge base, track individual plants over time, and receive weather-based disease-risk alerts. The software runs fully without hardware. A sensor ingestion API is built and tested with simulated data so ESP32 devices can be added later without redesign.

**In scope for V1:** 5 crops, 16 diseases + 5 healthy classes (21 model classes), English UI with Kannada/Hindi scaffolding, cloud inference.
**Out of scope for V1:** pest identification, nutrient-deficiency diagnosis, fruit/root/stem diagnosis, on-device inference, physical sensors, pesticide purchasing.

### 1.3 Supported crops and diseases (V1)

| Crop | Diseases | Healthy class |
|---|---|---|
| Tomato | Early blight, Late blight, Bacterial spot, Leaf mold, Yellow leaf curl | ✓ |
| Potato | Early blight, Late blight | ✓ |
| Rice | Blast, Bacterial leaf blight, Brown spot | ✓ |
| Maize | Common rust, Northern (Turcicum) leaf blight, Gray leaf spot | ✓ |
| Chilli | Anthracnose, Leaf curl, Bacterial leaf spot | ✓ |

Full records: `knowledge_base/diseases.json`. Model label order: `machine_learning/datasets/class_map.json`.

### 1.4 Definitions
| Term | Meaning |
|---|---|
| Confidence | Calibrated softmax probability of the top class. Not severity, not diagnostic accuracy. |
| Severity | % of visible leaf area that is diseased, from a segmentation model only (Phase 6). |
| Uncertain result | A prediction below the calibrated threshold, or flagged as out-of-distribution. Shown as "Not sure" — no disease name presented as the answer. |
| Source-cited | A knowledge-base field taken from a listed extension / government / peer-reviewed source. |
| KVK | Krishi Vigyan Kendra — district farm science centre. |

### 1.5 References
`knowledge_base/references.json` (30 sources: TNAU Agritech, ICAR-IIMR, CIB&RC, datasets).

---

## 2. Overall description

### 2.1 Users

| User | Description | Key needs |
|---|---|---|
| Farmer (primary) | Smartphone user in the field, patchy 2G/4G, may prefer Kannada, may have limited literacy | Big buttons, few words, works offline, clear "what do I do now" |
| Extension worker / agri student | Helps several farmers, more technical | Scan history, disease library, export reports |
| Admin (project team) | Maintains model and knowledge base | Upload model versions, edit KB, review user feedback |

### 2.2 Operating environment
- Android Chrome 110+ and iOS Safari 16.4+ (PWA install, camera via `getUserMedia` / file input with `capture`).
- Screen widths 360–430 px first; responsive up to desktop.
- HTTPS everywhere (required for camera and service worker).
- Backend: Python 3.11, FastAPI, TensorFlow/Keras inference; Supabase (PostgreSQL 15+, Auth, Storage).

### 2.3 Design and implementation constraints
- C-1 Free-tier hosting (Vercel, Render, Supabase). Model file must be ≤ 25 MB to keep cold starts acceptable.
- C-2 Training on Google Colab GPU.
- C-3 Datasets must have a licence allowing academic use; licence recorded per dataset before training.
- C-4 No pesticide name or dose may appear in the app unless it exists in `treatments.json` with `chemical_review = approved`.

### 2.4 Assumptions and dependencies
- The user selects the crop before scanning (reduces confusion between crops and lets the model ignore other crops' classes).
- Open-Meteo stays free for non-commercial use.
- A plant pathologist (faculty or KVK contact) can review the knowledge base before V1 release.

---

## 3. Functional requirements

Priority: **M** = must (V1), **S** = should (V2), **C** = could (V3).

### 3.1 Accounts and onboarding
| ID | Requirement | Pri |
|---|---|---|
| FR-1 | Choose language (English / ಕನ್ನಡ / हिन्दी) on first launch; changeable in Settings. | M |
| FR-2 | Register/sign in with phone OTP or email via Supabase Auth. | M |
| FR-3 | Use the scanner as a guest; guest scans are kept only on the device. | S |
| FR-4 | Create one or more farms with location (GPS or map pin). | M |

### 3.2 Scanning and detection
| ID | Requirement | Pri |
|---|---|---|
| FR-5 | Capture a photo with the rear camera or pick from gallery. | M |
| FR-6 | Select the crop before capture. | M |
| FR-7 | Show on-screen capture guidance (one leaf, fill the frame, avoid harsh shadow). | M |
| FR-8 | Reject images that are too dark, too blurry or too small before upload (client-side check), with a retake prompt. | M |
| FR-9 | Compress images on device to ≤ 1024 px long edge, JPEG, before upload. | M |
| FR-10 | Backend returns top-3 classes with calibrated confidence, model version and scan id. | M |
| FR-11 | If top confidence < model's calibrated threshold, or the image is flagged out-of-distribution, show **"Not sure"** with retake tips and a link to the disease library. Do not present a disease name as the result. | M |
| FR-12 | Result screen shows disease name, pathogen, key symptoms to check, and a link to the treatment guide. | M |
| FR-13 | User can mark a result as correct / wrong; feedback is stored for retraining. | S |
| FR-14 | Without internet, the scan is saved locally and submitted automatically when online. | S |
| FR-15 | On-device inference (TF.js / ONNX Runtime Web) when offline. | C |

### 3.3 Knowledge base and treatment
| ID | Requirement | Pri |
|---|---|---|
| FR-16 | Treatment guide shows cultural, preventive and biological steps, each with its source. | M |
| FR-17 | Chemical entries are hidden unless `chemical_review = approved`; otherwise show a "consult your KVK / Raitha Samparka Kendra" message. | M |
| FR-18 | Searchable disease library per crop, readable offline once cached. | M |
| FR-19 | Every disease page shows its sources and last review date. | M |
| FR-20 | Admin can edit KB entries; every change records editor and timestamp. | S |
| FR-21 | Optional assistant may only rephrase KB content and must refuse to name products or doses not in the KB. | C |

### 3.4 Plant monitoring
| ID | Requirement | Pri |
|---|---|---|
| FR-22 | Register a plant or plot (crop, label, farm, date). | S |
| FR-23 | Generate a printable QR code per plant that opens its record. | S |
| FR-24 | Link new scans to a plant; show a timeline of results, photos and notes. | S |
| FR-25 | Log a treatment applied and set a reassessment date with reminder. | S |
| FR-26 | Show severity trend when severity is available (FR-28). | S |

### 3.5 Severity
| ID | Requirement | Pri |
|---|---|---|
| FR-27 | Segment leaf and lesion pixels with a U-Net trained on annotated masks. | S |
| FR-28 | Severity % = lesion pixels / leaf pixels × 100, shown with a band (low/moderate/high) whose cut-offs are set per disease from literature. Never derived from classifier confidence or Grad-CAM. | S |

### 3.6 Weather and risk
| ID | Requirement | Pri |
|---|---|---|
| FR-29 | Fetch hourly temperature, RH, rainfall and wind from Open-Meteo for each farm; store history. | S |
| FR-30 | Compute rule-based risk per supported disease from multi-day weather windows using `rule_hints`; show Low / Elevated / High with the reason. | S |
| FR-31 | Label every reading with its source (WEATHER_API / SIMULATED / LIVE_SENSOR) and show it in the UI. | S |
| FR-32 | Push / in-app alert when risk rises to High. | S |

### 3.7 IoT readiness
| ID | Requirement | Pri |
|---|---|---|
| FR-33 | `POST /api/devices/register` registers a device to a farm and issues a per-device secret. | C |
| FR-34 | `POST /api/sensors/readings` accepts the JSON payload in §6.3, validates ranges and timestamps, rejects duplicates. | C |
| FR-35 | Python simulator produces realistic readings to test ingestion, charts and alerts. | C |
| FR-36 | Device marked STALE after 30 min without data and OFFLINE after 6 h. | C |

### 3.8 Administration
| ID | Requirement | Pri |
|---|---|---|
| FR-37 | Upload a new model version with its metrics and threshold; activate / roll back. | S |
| FR-38 | View aggregated wrong-prediction feedback per class. | S |

---

## 4. Non-functional requirements

| ID | Category | Requirement | How it is tested |
|---|---|---|---|
| NFR-1 | Model quality (controlled) | Macro-F1 ≥ 0.90 on the held-out test split of the training sources | Classification report |
| NFR-2 | Model quality (field) | Per-class recall and precision reported separately on a field-only test set (PlantDoc + field-collected). Target macro-F1 ≥ 0.70; report the real number either way | Separate evaluation notebook |
| NFR-3 | Reliability | On an "unsupported" image set (other crops, other diseases, pests, deficiencies, non-plant images) ≥ 80% are returned as "Not sure" | Uncertainty test set |
| NFR-4 | Calibration | Expected Calibration Error ≤ 0.05 after temperature scaling | Reliability diagram |
| NFR-5 | Latency | Server inference p95 < 3 s on deployed backend (warm); full scan round-trip on 4G < 6 s | Load test, field test |
| NFR-6 | Performance | First load ≤ 3 s on mid-range Android over 4G; JS bundle ≤ 300 kB gzipped for the scan path | Lighthouse |
| NFR-7 | Offline | App shell, disease library and scan history open with no network; pending scans survive app restart | Manual + Playwright offline mode |
| NFR-8 | Usability | Touch targets ≥ 44 px; core task (scan → result) in ≤ 4 taps; tested with 5–10 representative users | Usability sessions |
| NFR-9 | Accessibility | Text contrast ≥ 4.5:1; works at 200% font size; no information conveyed by colour alone | axe / manual |
| NFR-10 | Localisation | All UI strings externalised; Kannada and Hindi strings reviewed by native speakers | i18n lint |
| NFR-11 | Security | RLS on all user tables; images in a private bucket via signed URLs; service-role key only on backend; rate limit 30 predictions/user/hour | Automated tests using two test users |
| NFR-12 | Privacy | Farm GPS stored only with consent; user can delete account and all data | Manual |
| NFR-13 | Traceability | Every prediction stores model version; every KB field stores its sources | Schema constraint |
| NFR-14 | Maintainability | Backend test coverage ≥ 70% for routes and risk engine; KB validated in CI (`validate_kb.py`) | CI |

---

## 5. Data requirements

### 5.1 Datasets
See `documentation/dataset_plan.md` for the coverage matrix, gaps and split strategy.

### 5.2 Database
Physical schema: `backend/app/database/schema.sql` (13 tables, enums, RLS). Entity summary:

```
users 1─* farms 1─* plants 1─* plant_health_logs
users 1─* scans *─1 plants (optional)    scans *─1 model_versions
crops 1─* diseases 1─1 treatments
farms 1─* weather_readings | alerts | devices 1─* sensor_readings
```

### 5.3 Knowledge base lifecycle
1. Edit JSON in `knowledge_base/` → 2. `python knowledge_base/validate_kb.py` passes → 3. pathologist sets `reviewed_by` / approves chemical entries → 4. seed script loads into DB.

---

## 6. External interfaces

### 6.1 User interface
15 screens (see roadmap §Phase 2). Bottom navigation: Home · Scan · My Plants · Library · Settings.

### 6.2 REST API (FastAPI, JSON, Bearer JWT from Supabase)
| Method | Endpoint | Req | Notes |
|---|---|---|---|
| POST | `/api/predict` | FR-10 | multipart image + crop_id (+ plant_id). Returns scan record |
| GET | `/api/scans` | FR-24 | paginated, own scans only |
| POST/GET | `/api/plants` | FR-22 | |
| GET | `/api/diseases/{id}` | FR-18 | |
| GET | `/api/treatments/{disease_id}` | FR-16/17 | filters unapproved chemical entries server-side |
| GET | `/api/weather?farm_id=` | FR-29 | |
| GET | `/api/risk/{farm_id}` | FR-30 | |
| GET | `/api/alerts` | FR-32 | |
| POST | `/api/devices/register` | FR-33 | admin/owner only |
| POST | `/api/sensors/readings` | FR-34 | device auth (HMAC or per-device token) |

Error format: `{"error": {"code": "IMAGE_TOO_BLURRY", "message": "..."}}`.

### 6.3 Sensor payload
```json
{
  "device_id": "ESP32_001",
  "farm_id": "<uuid>",
  "temperature_c": 28.5,
  "humidity_pct": 82,
  "soil_moisture_pct": 43,
  "leaf_wetness": true,
  "rainfall_mm": 4.2,
  "timestamp": "2026-11-24T04:10:00Z",
  "source": "SIMULATED"
}
```
Validation: ranges as in schema CHECK constraints; timestamp not > 5 min in the future nor > 7 days old; `(device_id, timestamp)` unique.

### 6.4 Third-party services
Open-Meteo (weather), Supabase (auth, DB, storage), Vercel (frontend), Render (backend).

---

## 7. Use cases (main flows)

**UC-1 Scan a leaf.** Farmer opens app → Scan → picks Tomato → takes photo → client quality check passes → upload → result "Early blight, 87%" with symptoms to verify → taps Treatment → sees cultural and biological steps with sources.
*Alt:* confidence below threshold → "Not sure — retake with one leaf filling the frame".
*Alt:* offline → "Saved. We'll check it when you're online."

**UC-2 Track a plant.** Farmer registers "Tomato #001" → prints QR → later scans QR → new scan auto-linked → timeline shows previous results and treatment notes.

**UC-3 Risk alert.** Nightly job pulls weather → late-blight rule fires on 3 consecutive cool, humid days → High alert pushed in user's language with the reason.

---

## 8. Risks and mitigations

| Risk | Impact | Mitigation |
|---|---|---|
| Model trained on PlantVillage fails on field photos | High | Mix field datasets, field-only test set (NFR-2), report honestly |
| Background shortcut (e.g. PlantVillage corn rust on black background) | High | Leaf cropping / background randomisation; Grad-CAM sanity check |
| Wrong or banned pesticide advice | High | C-4, FR-17, CIB&RC check, pathologist sign-off |
| Chilli anthracnose mostly shows on fruit, few leaf images | Medium | Accept fruit images for this class; collect local images; may move to V2 |
| Rice and chilli datasets are from Bangladesh/other regions | Medium | Collect local Karnataka images; per-source evaluation |
| Weather API ≠ field microclimate | Medium | Label as estimate (FR-31); sensors in V3 |
| Free-tier cold starts exceed latency target | Medium | Small model (MobileNetV3-Small), keep-warm ping, or move to on-device |

---

## 9. Traceability to roadmap phases

| Phase | Requirements |
|---|---|
| 2 UI | FR-1, FR-5–9, FR-12, FR-18, NFR-6/8/9 |
| 3 Backend | FR-2, FR-4, FR-10, FR-16/17, NFR-11/13 |
| 4 Model | NFR-1–4 |
| 5 Integration | FR-10–13, NFR-5 |
| 6 Severity & KB | FR-19–21, FR-27/28 |
| 7 Monitoring | FR-22–26 |
| 8 Weather/risk | FR-29–32 |
| 9 Offline & i18n | FR-14/15, NFR-7, NFR-10 |
| 10 IoT | FR-33–36 |
| 11 Testing | all NFRs |

---

## 10. Open items before Phase 2

1. Find a plant pathologist reviewer (faculty / UAS Bangalore / local KVK).
2. Fill the 7 "partially_cited" gaps listed by `validate_kb.py`.
3. Confirm licences of every Mendeley dataset in `dataset_plan.md`.
4. Decide phone-OTP vs email auth (OTP costs money on Supabase beyond free tier).
5. Native-speaker review for Kannada and Hindi crop/disease names.
