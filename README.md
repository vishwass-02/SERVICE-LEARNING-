# Plant Disease Detection Platform

Mobile-first PWA for AI-based plant disease detection, monitoring and weather-based risk alerts for Indian farmers (English / ಕನ್ನಡ / हिन्दी). Software works without hardware; IoT sensors plug in later.

## Status

| Phase | Status |
|---|---|
| 1 — Research & requirements | ✅ done (pending expert KB review) |
| 2 — Mobile-first UI | ✅ done (mock API, see frontend/README.md) |
| 3 — Backend & database | ✅ done (see backend/README.md) |
| 4 — Dataset & model training | 🟡 pipeline done and verified on synthetic data; real training run pending (Colab) |
| 5 — Disease detection integration | ✅ done with the synthetic test model; real model registers with one command (see documentation/phase5_integration.md) |
| 6 — Severity & treatment | 🟡 pipeline done and verified on synthetic data; PlantSeg training pending (Colab). Knowledge base gaps filled, expert review packet ready |
| 7 — Plant health monitoring | ✅ done (see documentation/phase7_monitoring.md) |
| 8 — Weather forecasting & risk | ✅ done (see documentation/phase8_weather_risk.md); models need local validation |
| 9 — Offline & multilingual | ✅ done (see documentation/phase9_offline_multilingual.md); translations await native-speaker review |
| 10 — IoT-ready infrastructure | ⏳ next |
| 11 | not started |

## Website and Android app

The same React frontend ships two ways:

- **Website / installable PWA:** `cd frontend && npm run build` (deploy `dist/`, e.g. Vercel).
- **Android app:** `cd frontend && npm run app:build && npm run app:open` (Android Studio), or let GitHub build the APK:
  *Actions → Android app → Run workflow* (`.github/workflows/android.yml`). Details, permissions and Play Store
  steps: [documentation/mobile_app.md](documentation/mobile_app.md).

## Phase 1 outputs

| File | What it is |
|---|---|
| `documentation/SRS.md` | Requirements (38 FR, 14 NFR), API, use cases, risks, traceability |
| `documentation/dataset_plan.md` | Dataset coverage matrix, gaps, licences, split strategy |
| `knowledge_base/crops.json` | 5 V1 crops |
| `knowledge_base/diseases.json` | 21 classes: symptoms, pathogen, favourable conditions, risk-rule hints, sources |
| `knowledge_base/treatments.json` | Cultural / biological / chemical management with display policy |
| `knowledge_base/references.json` | 30 sources (TNAU, ICAR-IIMR, CIB&RC, datasets) |
| `knowledge_base/validate_kb.py` | Checks structure, cross-references and safety rules |
| `machine_learning/datasets/class_map.json` | Model class index → disease id → dataset folders |
| `backend/app/database/schema.sql` | PostgreSQL/Supabase schema with RLS (tested on PG 16) |

## Check the knowledge base

```bash
python knowledge_base/validate_kb.py
```

## Stack

React + TypeScript + Vite · Tailwind + shadcn/ui · PWA · FastAPI · Supabase · TensorFlow/Keras (MobileNetV3) · Open-Meteo · Vercel + Render.

## Safety rule

No pesticide name or dose is shown to users unless its entry in `treatments.json` has `chemical_review.status = "approved"` after a plant pathologist's review and a CIB&RC registration check.
