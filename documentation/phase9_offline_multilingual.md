# Phase 9: Offline use, on-device detection and languages

Roadmap targets (Phase 9 table) and where each stands:

| Feature | Status |
|---|---|
| Open the app offline | ✅ service worker precaches the app (≈ 825 KB, fonts included) |
| Capture photos offline | ✅ (Phase 2), now also answered on the phone when the model is downloaded |
| Save pending scans | ✅ (Phase 3); survive an app restart (tested) |
| View cached disease information | ✅ knowledge base is bundled; library and treatment pages open offline |
| Access cached scan history | ✅ plus plants, plant records, reminders, weather, disease risk and alerts |
| Cloud AI detection | needs internet (unchanged) |
| **On-device AI detection** | ✅ new: LiteRT.js runs the server's own `.tflite` file in the browser |
| Live weather | needs internet; the last forecast and risk stay readable offline |
| Kannada / Hindi UI | ✅ all strings present (machine drafts) + review tooling, voice output and voice navigation |
| Installable | ✅ manifest with shortcuts, install prompt (Android) / instructions (iPhone) |

## Offline foundations

- **Fonts are bundled.** Inter, Noto Sans Kannada and Noto Sans Devanagari, only the scripts we use, via `@fontsource`. Previously they came from Google Fonts, so Kannada and Hindi fell back to system fonts offline.
- **Records written offline are queued** (`ph-http-outbox` in IndexedDB): notes, treatments, *Mark checked*, alert *Got it*. They show at once with a *Not sent yet* mark and are replayed in order when the connection returns. Two server changes make replay safe (migration `008_offline_writes.sql`):
  - `client_id`: a retry after a dropped connection returns the record already saved instead of duplicating it.
  - `recorded_at`: the record keeps the time the farmer wrote it, up to 30 days back. A reminder that came due while offline is accepted and shows as overdue.
- **Adding a plant still needs internet**, because the server issues its QR code. The form says so instead of failing silently.
- **Background refresh:** whenever the app is online (at most every 10 minutes) it refreshes saved copies of history, plants and each plant's record (up to 40 plants), reminders, weather, risk and alerts. Screens you never opened still work offline.
- **The offline banner** says what you're seeing ("Showing what was saved 25 Nov, 11:46 am") and what's waiting ("27 waiting to send").
- Weather and risk used to look the farm up live before reading the saved copy; now the farm lookup is saved too.
- The app asks the browser for **persistent storage**, so saved scans aren't evicted when space runs low. Browsers grant this to installed or well-used apps, so Settings suggests installing. Settings also shows storage used.

## On-device detection (FR-15)

**How it works:** the farmer taps *Settings → Offline disease check → Download* (1.8 MB for the test model; a trained MobileNetV3 will be a few MB). The app then:

1. fetches `/api/model/ondevice` (manifest: name, size, SHA-256, metadata);
2. downloads the active classifier's own `model_fp16.tflite`, which is served only to signed-in users, under a versioned URL;
3. verifies the checksum, stores the file in Cache Storage, loads the LiteRT.js runtime and test-runs the model.

The runtime is ~11 MB of WebAssembly, served from our own `/litert/` and copied from `node_modules` at build time. Phones fetch only the variant their browser needs, and only on download; the service worker then keeps it for offline use.

**A scan without internet** is checked on the phone. The Result page shows the answer with *Checked on this phone (offline). It will be re-checked by the server when you're back online, and damage % will be added then.* History marks it *On phone*. The scan is still uploaded later and the server's answer replaces the phone's, adding severity, which stays server-side. Feedback buttons wait for the server's result.

**Same rules as the server:** only the selected crop's classes, softmax with the calibrated temperature, and *Not sure* below the model's threshold.

**Preprocessing parity:** `frontend/src/lib/ondevice/preprocess.ts` ports the server's steps:

1. Pillow BICUBIC shrink to short side 256, following Pillow's C code (fixed-point coefficients, horizontal then vertical pass, 8-bit rounding);
2. centre crop;
3. TensorFlow half-pixel bilinear resize in float32.

`test_ondevice_preprocess.py` requires the bicubic output to be **byte-identical** to Pillow (6 synthetic shapes + 5 photos), and the final input within 1e-3.

**Model export change:** Keras→TFLite leaves the batch size flexible, which LiteRT.js rejects. `training/pin_batch.py` pins it to 1 (outputs verified identical) and now runs inside `training/export.py`. The existing test model was pinned the same way.

**Measured in real Chrome** (`tests/e2e/fullstack_phase9_offline.py`): 25 offline scans (5 photos + 20 synthetic leaves across all 5 crops; 21 answered, 4 *Not sure*) were compared with the server's results for the same images after syncing:

| | Result |
|---|---|
| Same top disease | **25 / 25** |
| Same *Not sure* decision | **25 / 25** |
| Largest probability difference | **0.0000** (to 4 decimals) |
| Model run on the phone (median, test machine CPU, no GPU) | 112 ms |

These figures use the synthetic test model. The same file and preprocessing carry over to the trained model, but rerun this test after the Colab model is registered. A cheap Android phone will be slower than the test machine.

## Languages and speech

- **i18n lint** (`frontend/scripts/i18n_lint.py`, run by `backend/tests/test_i18n.py`) fails on:
  - a key missing in any language, or an empty value;
  - placeholders that differ between languages;
  - a `t("key")` not in `en.json`;
  - visible English typed straight into JSX.

  It warns about unused keys and Kannada/Hindi values identical to English, and reports review progress.
- **Native-speaker review** (`frontend/scripts/translations.py`):
  - `export --lang kn` writes a spreadsheet (key, English, translation, approve, corrected, comment);
  - `import … --reviewer "Name"` applies it, refuses translations that break placeholders, and records reviewer and date per string in `review_status.json`. A later edit makes the string unreviewed again;
  - `packet` writes a printable `documentation/translation_review_packet.html`.

  **Status: 0 of 379 Kannada and 0 of 379 Hindi strings reviewed.** Everything shown in Kannada and Hindi is still a machine draft (NFR-10 not yet met).
- **Crop and disease names** stay empty in the knowledge base, as decided in Phase 1. Machine-drafted suggestions live in `knowledge_base/name_suggestions.json` and appear in the review sheet marked `[SUGGESTION]`. They reach the app only after a reviewer approves them, to be checked against a UAS Bangalore / state agriculture glossary.
- **Disease details (symptoms, treatments) are English-only.** Kannada and Hindi pages say so: "Disease details are in English until a reviewed translation is ready."
- **Listen** (text-to-speech) on Result, disease and treatment pages:
  - reads what's on screen, skipping buttons and form fields;
  - each sentence is read by the voice for its own script, so English knowledge-base text gets the English voice and Kannada UI text the Kannada voice;
  - if the phone has no voice for the app language it explains how to add one, instead of mispronouncing.
- **Voice navigation** on Home ("Say where to go"):
  - Scan, My plants, Weather, Disease risk, History, Library, Home, in English, Kannada and Hindi (`lib/voiceCommands.ts`, unit-tested including whole-word matching and "ರೋಗದ ಅಪಾಯ" before "ರೋಗ");
  - uses the browser's speech recognition, which in Chrome needs internet, so the button is hidden offline and where unsupported.

## Verification

| Check | Result |
|---|---|
| Backend tests | 133 pass. New: offline record replay (idempotent, `recorded_at` limits, per-plant `client_id`), on-device model download (checksum, auth, active model only), preprocessing parity vs Pillow/NumPy, voice commands (24 phrases), i18n lint, translation review round-trip |
| ML tests | 13 pass; real export run confirms the pinned batch and unchanged TFLite parity |
| `tests/e2e/fullstack_phase9_offline.py` | Online: plant + due reminder, location, model download. **Offline after an app restart:** banner with saved time; Home, weather, disease risk (5 diseases), history, library, plant page open; reminder checked; 25 scans answered on the phone; note queued; Kannada font loads offline. **Back online:** queue empties, note on server with `client_id`, reminder checked on server, parity as above. No console errors, no horizontal overflow. One of four runs stopped early with no saved output; the other three passed fully, so treat this test as possibly flaky. |
| `tests/e2e/phase9_speech.py` (demo build, speech APIs replaced by recording stand-ins) | Kannada voice command → Weather (`kn-IN`); unknown phrase → "Heard … Try: …"; Listen uses the Kannada voice for Kannada and the English voice for English sentences, skips button labels; Hindi voice registered as `hi_IN` found; no Kannada voice → explanation, nothing spoken |
| Phase 7 and 8 browser tests | still pass |
| Bundle | main JS 94 KB gzip (NFR-6 ≤ 300 KB); LiteRT.js loads only on download |

## Known limits / next steps

1. **Native-speaker review** of 379 Kannada and 379 Hindi strings, and of crop/disease names, using `translations.py export`.
2. **Translate disease details** (symptoms, conditions, treatments) after the pathologist review of the English, so translators work from approved text.
3. **Rerun the parity test with the trained model**, and time the on-device run on a low-end Android phone (target: under 1 s).
4. Voice recognition depends on Google's servers in Chrome: online only, and quality for Kannada varies. Treat it as a convenience, not the main way to use the app.
5. Offline plant creation would need client-generated QR tokens. It's deferred because printed labels must never collide.
