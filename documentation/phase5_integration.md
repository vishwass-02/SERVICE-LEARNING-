# Phase 5 — Real-time disease detection (model integration)

Status: **done and tested with the synthetic test model.** Your trained model from Phase 4 drops in with one command, no code changes.

## Putting your trained model live

```bash
cd backend
python -m app.inference.register_model ../machine_learning/exported_models/mnv3s-v1 --activate
```

Before it registers anything, the command checks that:

- `metadata.json` is complete and the TFLite file matches its recorded checksum
- every model class exists in the knowledge base, and warns about any disease the model can't predict
- the model loads and runs on a test image for every crop
- the name isn't already registered (versions never change once registered)
- it refuses `--activate` if the model fails SRS targets. `--force-failing` overrides this, for development only

To switch or roll back later without redeploying: `POST /api/admin/models/{name}/activate` as an admin user. The model is test-run before it goes live, so a broken file can't be activated. The previous model stays registered.

On Render: commit the exported folder under `machine_learning/exported_models/` (the TFLite file is about 2–4 MB) or upload it to persistent storage, set `MODELS_DIR` if it lives elsewhere, then run the register command once against the production database.

## How inference works

```
photo → clean_image (validate, strip EXIF, ≤1024 px)
      → preprocess exactly as in training: short side 256 (bicubic) → centre square → 224 px (TensorFlow-style bilinear)
      → LiteRT runs model_fp16.tflite → 21 logits
      → keep only the selected crop's classes → softmax with calibrated temperature → top 3
      → top < threshold? → "Not sure" (no disease name shown)
```

- **LiteRT (`ai-edge-litert`), not TensorFlow, on the server.** A 21 MB install against about 600 MB, and it fits Render's free-tier memory.
- **Temperature, threshold and input size come from the model's own metadata**, stored with its database row. A new model brings its own calibration.
- **Thread-safe.** One interpreter per model, guarded by a lock. Loaded models are cached; switching the active model takes effect on the next request.
- **Failure handling.** A missing or corrupt model file returns `503 MODEL_UNAVAILABLE` instead of a wrong answer. The app shows the error and keeps the photo.

## Verification

**Preprocessing parity (the most important check).** If the server prepares images even slightly differently from training, the evaluation numbers stop describing what farmers get.

| Check | Result |
|---|---|
| NumPy resize against `tf.image.resize` | max difference 0.00003 (golden values from real TensorFlow kept as a test fixture) |
| Server prediction against evaluation prediction, same stored image | **266 / 266 agree** |
| Server on a raw upload against evaluation on its stored copy, non-PlantVillage sources | 192 / 196 agree (the extra JPEG re-encode on upload flips borderline cases) |
| Same, PlantVillage | 53 / 70. Expected: raw uploads keep the grey lab backdrop, which training replaced on purpose. Farmers' photos won't have that backdrop |

**Latency (NFR-5, target p95 < 3 s).** Measured on one CPU core:

| Step | p50 | p95 |
|---|---|---|
| Decode and clean a 12 MP phone photo (3.9 MB) | 118 ms | 152 ms |
| MobileNetV3-Small, 224 px (preprocess + inference) | 7 ms | 10 ms |
| EfficientNetB0, 224 px | 21 ms | 26 ms |

The app already shrinks photos to 1024 px before upload, so real requests are lighter. Render's free tier gives a fraction of a CPU, so expect several times slower there, still well under 3 s. **Cold starts** (about 30 s after the free instance sleeps) are the real risk for demos. Phase 11 measures it on the deployed server; a paid instance or a keep-warm ping solves it.

**Tests:**

- Backend: 48 tests pass, 14 of them new. They cover:
  - resize golden values and preprocessing
  - crop restriction and calibrated probabilities
  - correct predictions on 5 known images
  - corrupted-checksum rejection
  - refusing to activate a failing model
  - registration and an end-to-end `/api/predict` with the real runtime
  - duplicate names, missing model files (503)
  - admin access control, activate/rollback, and blocking a broken model
- Full stack in a browser, with Chrome's fake camera playing a known leaf (`tests/e2e/fullstack_phase5_camera.py`):
  - in-app camera opens on the rear camera at 1280 px
  - the shot is cropped to the frame and uploaded
  - the model's top prediction is the right disease (tomato early blight). At 78% confidence it fell just under the 0.80 threshold, so the app correctly said "Not sure"
  - a gallery upload of rice blast was named correctly
  - the admin page shows the live model
  - with camera permission denied, the app falls back to the phone's camera app
- The Phase 2 (demo mode) and Phase 3 (full-stack) browser tests still pass.

## In-app camera

- Opens the rear camera inside the app with a square framing guide ("Fit one leaf inside the frame"). The shot is cropped to the guide, which matches the model's centre-square input and cuts background clutter.
- A torch button appears on phones that support it, useful in low light.
- If the camera can't be opened (permission denied, unsupported browser, an older iOS home-screen app), the app explains why and offers the phone's own camera app. Gallery upload always works.

## Known limits

- **The blur check fired on the camera capture** in the test, because the synthetic leaf is flat and textureless. Real leaves have more texture, but tune `BLUR_LIMIT` in `frontend/src/lib/image.ts` on about 50 real phone photos: if good photos get flagged, lower it.
- **Until your real model is registered, every result is still labelled DEMO.** The synthetic model's metadata marks it as a demo, so nothing trained on fake data can look real to a farmer.
- **NFR-3 ("Not sure" for unsupported images)** is still open. See `phase4_training.md`; decide once real evaluation numbers exist.
