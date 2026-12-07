# Frontend

React 18 + TypeScript + Vite + Tailwind, installable PWA.

- `VITE_API_URL` **unset** → runs entirely on an on-device mock (every result labelled DEMO). Good for UI work.
- `VITE_API_URL` **set** → talks to the FastAPI backend (Phase 3). Sign-in uses Supabase phone OTP when `VITE_SUPABASE_URL`/`VITE_SUPABASE_ANON_KEY` are set, otherwise the backend's dev login. See `.env.example`.

Offline: scans taken without internet are queued in IndexedDB and uploaded with an idempotency key when the connection returns. The last-fetched lists are cached so history opens offline.

```bash
cd frontend
npm install
npm run dev        # http://localhost:5173 — open on your phone via the LAN URL Vite prints
npm run build      # type-check + production build (dist/)
npm run preview    # serve the build (service worker active)
```

Camera note: phones only allow camera/PWA install over HTTPS or localhost. To test on a phone, deploy to Vercel or use `npx vite --host` with a tunnel (e.g. `cloudflared tunnel --url http://localhost:5173`).

## Structure

| Path | What |
|---|---|
| `src/pages/` | 18 screens (splash, onboarding, login, home, scan, result, treatment, plants, plant detail + QR, QR resolver, history, library, disease detail, weather, alerts, sensors, settings, admin, 404) |
| `src/services/types.ts` | `Api` contract every screen uses |
| `src/services/mockApi.ts` | IndexedDB mock: deterministic demo predictions, offline queue, plants, notes |
| `src/services/api.ts` | Single switch point — Phase 3 swaps in `HttpApi` here |
| `src/lib/kb.ts` | Reads `../knowledge_base/*.json` directly; strips unapproved chemical entries |
| `src/lib/image.ts` | Brightness / blur / size checks + JPEG compression to 1024 px |
| `src/lib/i18n.tsx` | en / kn / hi, Kannada & Hindi lazy-loaded |
| `src/translations/` | UI strings — kn/hi are **drafts for native-speaker review** |

## Verified (Phase 2)

- `tsc` strict: 0 errors. Main bundle 77 kB gzip (NFR-6 limit 300 kB); every other page lazy-loaded.
- Playwright at 375×812 (`tests/e2e/smoke_phase2.py`): onboarding → login → plant + QR → scan (dark/blurry rejected, good photo accepted) → result → treatment (chemical hidden) → all crops → offline scan queued and synced on reconnect → every page → Kannada.
- No horizontal scroll, no touch target under 40 px, no console errors, service worker registered.
