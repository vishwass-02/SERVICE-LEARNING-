# Backend (Phase 3)

FastAPI + PostgreSQL. Built for Supabase (Postgres, Auth, Storage), also runs on plain PostgreSQL for local development and tests.

## Run locally (no Supabase needed)

```bash
cd backend
pip install -r requirements-dev.txt
createdb plant_health                                   # any PostgreSQL 14+
cp .env.example .env                                    # set DATABASE_URL and a long random JWT_SECRET; APP_ENV=dev
python -m app.database.migrate --local                  # schema + auth stub + grants + knowledge base
uvicorn main:app --reload                               # http://localhost:8000/docs
```

Frontend against it:

```bash
cd frontend
echo "VITE_API_URL=http://localhost:8000" > .env.local
npm run dev
```

With `APP_ENV=dev`, sign-in uses `POST /api/dev/login` (phone number only, no SMS). This route is not mounted in `prod`.

## Tests

```bash
TEST_DATABASE_ADMIN_URL=postgresql://postgres:postgres@localhost:5432/postgres pytest
```

60 tests against a real PostgreSQL database, including row-level security. They cover auth, image validation (bad files, tiny images, unsupported formats, GPS EXIF stripped), the "Not sure" rule, idempotent offline uploads, rate limiting, cross-user isolation on every endpoint, hidden chemicals, weather/risk/alerts (mocked Open-Meteo), and sensor ingestion (auth, ranges, timestamps, duplicates).

## Deploy (Supabase + Render)

1. **Supabase project**
   - SQL editor: run `app/database/schema.sql` (not the `local_*` / `grants_local` files: Supabase already has those).
   - Storage: create a **private** bucket named `scans`.
   - Auth → Providers → Phone: enable it and connect an SMS provider (Twilio, MessageBird or Vonage). SMS costs money beyond test numbers. For a demo, add test phone numbers with fixed OTPs.
   - Settings → API: copy the project URL, anon key, service-role key and JWT secret.
2. **Seed the knowledge base** from your machine: `DATABASE_URL=<supabase connection string> python -m app.database.seed`
3. **Render**: New → Blueprint → pick the repo (`render.yaml`). Set `DATABASE_URL`, `SUPABASE_URL`, `SUPABASE_SERVICE_KEY`, `JWT_SECRET`, `PUBLIC_BASE_URL` (the Render URL) and `CORS_ORIGINS` (your Vercel URL as a JSON list).
4. **Vercel**: import `frontend/` and set `VITE_API_URL` (Render URL), `VITE_SUPABASE_URL` and `VITE_SUPABASE_ANON_KEY`.

If your Supabase project uses the newer asymmetric JWT signing keys instead of a shared secret, leave `JWT_SECRET` empty. The backend then verifies tokens through `SUPABASE_URL`'s JWKS endpoint.

## How data is protected

- Every user request runs inside `user_tx()`, which switches to the `authenticated` role and sets the caller's JWT `sub` the same way Supabase does. All reads and writes therefore go through the RLS policies in `schema.sql`, and the routes also check ownership. `tests/test_rls.py` checks the database layer on its own.
- Only system writes (weather cache, alerts, sensor readings, seeding) use `service_tx()`.
- Images live in a private bucket. Clients get signed URLs that expire after 1 hour. Uploads are decoded and re-encoded, which drops EXIF/GPS data.
- Devices authenticate with per-device tokens. Only a SHA-256 hash of each token is stored.
- Chemical treatments are removed server-side unless `chemical_review = 'approved'`.

## Endpoints

Full interactive docs are at `/docs`. Summary:

| Area | Endpoints |
|---|---|
| Account | `GET/PATCH/DELETE /api/me` |
| Farms | `GET/POST /api/farms` |
| Plants | `GET/POST /api/plants`, `GET /api/plants/{id}`, `GET /api/plants/qr/{token}`, `GET/POST /api/plants/{id}/logs` |
| Scans | `POST /api/predict` (multipart: image, crop_id, plant_id?, captured_at?, client_id?), `GET /api/scans`, `GET /api/scans/{id}`, `POST /api/scans/{id}/feedback` |
| Knowledge base | `GET /api/crops`, `GET /api/diseases`, `GET /api/diseases/{id}`, `GET /api/treatments/{id}` |
| Environment | `GET /api/weather?farm_id=`, `GET /api/risk/{farm_id}`, `GET /api/alerts`, `POST /api/alerts/{id}/read` |
| IoT | `POST /api/devices/register`, `GET /api/devices`, `POST /api/sensors/readings` (device token) |

## Models

Trained models live in `MODELS_DIR` (default `machine_learning/exported_models/`). Register and activate one with:

```bash
python -m app.inference.register_model ../machine_learning/exported_models/<name> --activate
```

Switch or roll back with `POST /api/admin/models/{name}/activate` (admin users only). Classifier and severity (segmenter) models are activated independently; `POST /api/admin/models/severity/deactivate` turns severity off. See `documentation/phase5_integration.md` and `phase6_severity_treatment.md`.

## Known limits (handled in later phases)

- **Risk**: a simple 3-day temperature/humidity rule. Phase 8 replaces it with crop-specific models.
- **Account deletion** removes database rows, but stored image files need a cleanup job, for example a Supabase Storage lifecycle rule or a scheduled function.
- **Rate limiting** counts scans in the database, which is enough for one instance. Move it to Redis if you scale out.
