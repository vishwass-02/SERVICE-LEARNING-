# Phase 4 — Dataset preparation and model training

Status: **pipeline built and verified on synthetic data. The real training run is pending** (it needs the datasets and a GPU, see "What you need to do").

## Pipeline

```
datasets/raw/<dataset_id>/…   ──build_dataset──►  processed/images + manifest.csv + build_report.json
                              ──split──────────►  splits.csv (train/val/test, test_field, test_unsupported)
                              ──train──────────►  runs/<run>/model.keras  (logits)
                              ──evaluate───────►  runs/<run>/eval/{report.md, metrics.json, *.png}
                              ──export─────────►  exported_models/<name>/{model.keras, model_fp16.tflite, metadata.json}
```

## Decisions and why

| Decision | Why |
|---|---|
| **One 21-class model, predictions restricted to the crop the farmer selected** | Matches the app (SRS §2.4). Training once on everything shares features across crops. Masking at inference stops a rice leaf being called a tomato disease. Evaluation applies the same mask, so the reported numbers are the numbers the app will deliver. |
| **256-bit dHash for near-duplicates** (not 64-bit) | On the synthetic test, 64-bit hashes judged different leaves on plain backgrounds identical: 105 false "label conflicts" and 344 wrongly dropped images. With 256 bits, true copies sit at 0–13 bits apart, unrelated images mostly far higher. PlantVillage (one leaf on grey) has the same risk, so the build report prints a distance histogram to tune `--group-dist` on the real data. |
| **Near-duplicates grouped and split together** | PlantVillage contains several photos of the same leaf. Splitting them across train and test inflates accuracy (the roadmap's data-leakage warning). `split.py` asserts that no group spans two splits. |
| **Training images that near-duplicate a field-test image are removed** | Keeps the field test honestly unseen. |
| **PlantVillage background randomised** | Corn common rust is photographed on black, every other class on grey, so a model can learn "black = rust". The lab backdrop is replaced with random soil/foliage/concrete textures; lesions stay untouched (checked visually and by unit test). The **shortcut probe** in evaluation blanks the leaf and checks no class wins on background alone. |
| **PlantDoc `test/` and your own photos = field test only** | The SRS asks for real-world performance reported separately (NFR-2). These images are never trained on. |
| **Unsupported pool** (other PlantVillage diseases and crops, rice narrow brown spot, chilli Cercospora and deficiency, your junk photos) | Measures how often the app correctly says "Not sure" (NFR-3). |
| **MobileNetV3-Small, two-stage fine-tuning, BatchNorm frozen** | Small enough for free-tier hosting and later on-device use. Freezing BatchNorm during fine-tuning is standard practice when the dataset is small relative to ImageNet. |
| **Model outputs logits; temperature scaling on validation** | Makes "confidence" mean something: SRS NFR-4 requires ECE ≤ 0.05. The temperature and threshold travel with the model in `metadata.json`. |
| **Threshold = lowest value giving ≥ 95% selective accuracy on val** | Above it the app names a disease; below it, "Not sure". The trade-off table shows the cost in coverage, field accuracy and unsupported rejection, so you can choose differently with evidence. |
| **Square-root class weights and `--max-per-class`** | PlantVillage has around 1,000 images per class, while some rice and chilli classes have about 100. Without these, the model would mostly learn PlantVillage. |
| **Export refuses runs that fail SRS targets** unless `--allow-failing` | A model that doesn't meet the spec shouldn't reach farmers by accident. `metadata.json` records the pass/fail state either way. |

## Verification done here (synthetic data, CPU)

Unit tests (8): class-map consistency, hash catches re-encoded copies, blocked near-duplicate search matches brute force exactly, union-find, leaf mask area and background replacement leaving the leaf untouched, folder-matching rules (PlantDoc test → field, grayscale skipped, narrow brown spot → unsupported, case and space differences), temperature scaling roughly halving ECE, crop masking.

End to end on 1,429 synthetic images in the real folder layouts, including the traps (grayscale copies, a corrupt file, a tiny image, re-encoded duplicates, corn rust on black):

- **Build:** 1,380 kept; the corrupt file, tiny image and grayscale copy skipped; 35 duplicates removed; largest group 4 images.
- **Split:** no group crosses splits, and 0 training images had to be dropped for touching the field test.
- **Training:** about 4 minutes on CPU at 112 px with random weights. Pretrained weights can't be downloaded in this sandbox.
- **Evaluation:** every report section and chart produced. See `phase4_eval/synthetic-smoke/`. **These numbers are not real accuracy.** The synthetic patterns are easy by design.
- **Export:** blocked without `--allow-failing` because NFR-3 failed. With it, a 1.9 MB float16 TFLite model matched the Keras model on all 8 test inputs (largest probability difference 0.0014).

Two problems were found and fixed during this work: the 64-bit hash false matches, and BatchNorm statistics not settling in the from-scratch smoke path. The second affects only `--weights none`.

## Early warning: "Not sure" (NFR-3)

On the synthetic run, at the chosen threshold only **54%** of unsupported images got "Not sure" (target 80%). Synthetic unsupported leaves look like supported ones, so the real figure may differ. But a confidence threshold alone is known to be weak at rejecting unfamiliar inputs. If the real run also misses 80%, the usual fixes, in order of effort:

1. **Raise the threshold** using the trade-off table. Cheap, but costs coverage on real diseases.
2. **Add a 22nd "not a supported leaf" class** trained on part of the unsupported pool, keeping a separate part (for example, your own junk photos) for testing. This is usually the most effective option. It changes the class contract, so the backend and frontend need a small update in Phase 5.
3. **Energy-based score** instead of max-softmax. No retraining, a moderate gain.

Decide after seeing the real numbers.

## What you need to do

1. **Download the datasets** into Google Drive following `machine_learning/datasets/README.md`, and record each licence in `dataset_plan.md`.
2. **Collect local photos if you can**: 50–100 per class near Bangalore, labelled by someone qualified, into `ds_local_field/`, plus random non-target photos into `ds_local_unsupported/`. This gives you the one number examiners trust most.
3. **Open `machine_learning/notebooks/train_colab.ipynb` in Colab** (T4 GPU) and run the cells. Stop and fix things if the build step reports missing classes.
4. **Send back** `documentation/phase4_eval/<name>/`. I'll read the results with you and decide on threshold, retraining or the extra class before Phase 5 plugs the model into the backend.

## Deliverables (roadmap) → where

| Roadmap deliverable | Location |
|---|---|
| Trained AI model | `machine_learning/exported_models/<name>/` (after your Colab run) |
| Confusion matrix | `<run>/eval/confusion_test.png`, `confusion_field.png` |
| Classification report | `<run>/eval/report.md`, `metrics.json` (per class, per split, per source) |
| Documented evaluation results | `report.md` + this document; model comparison via `evaluation.compare` |
