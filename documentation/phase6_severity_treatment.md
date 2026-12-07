# Phase 6 — Disease severity and treatment knowledge

Status: **severity pipeline built and verified end to end on synthetic data. Real training on PlantSeg is pending (Colab). Knowledge base gaps filled; expert review tooling ready.**

## Part A — Severity (visible leaf damage)

### Data: real lesion masks + colour-based leaf masks

- **PlantSeg** (Wei et al., University of Queensland, 2024; Zenodo record 17719108): 11,400 field photos with pixel lesion masks, 115 diseases, 34 plants. **Licence CC BY-NC 4.0, so non-commercial use only.** Fine for this project and a research paper; a commercial product would need another dataset or permission.
- PlantSeg labels **only diseased pixels**. Severity also needs the leaf area, so healthy-leaf labels come from colour (`segmentation/pseudo_labels.py`):
  - **lesion** = PlantSeg ground truth
  - **leaf** = confidently green and connected to a lesion or the centre of the frame (where the farmer aims)
  - **background** = confidently not plant
  - **ignore** = ambiguous colour, other foliage, and a 2-pixel ring around lesion edges (polygon masks are approximate). Ignored pixels don't affect training.
- **Mask review page** (`review.html`): flag bad masks with one key and export `rejected.json`. The rebuild then drops them. This replaces hand-drawing masks with a few minutes of checking.

**How the colour rules were tuned** (synthetic images with known true leaf masks):

| Version | Label accuracy | Severity error from labels |
|---|---|---|
| Plain green threshold | 69% | 9.6 pts |
| + keep only the region with the lesion / frame centre | 87% | 4.7 pts |
| + stricter "leaf" threshold (0.40), middle band ignored | **96%** | **4.25 pts** |

The second step was needed because green background (other leaves) is genuinely green, so colour can't separate it from the photographed leaf. Real field photos have the same problem, which is why the in-app camera's framing guide matters.

### Model

U-Net with an EfficientNetB0 encoder (ImageNet weights), about 6 M parameters after slimming the decoder (10 M at first). Loss: cross-entropy on labelled pixels plus Dice on lesions.

**Severity = lesion ÷ (leaf + lesion) × 100**, from the predicted mask. Never from classifier confidence or Grad-CAM, as the roadmap requires.

### Results on synthetic data (not real accuracy)

| Metric | Value |
|---|---|
| Severity error against **true** leaf masks | **3.65 pts** average (median 1.9), correlation 0.96 |
| Band agreement (low / moderate / high) | 89% |
| Lesion IoU (labelled pixels only, flattering) | 0.99 |
| TFLite against Keras, pixel agreement | 99.98% |

The model beats its own training labels (3.65 against 4.25 points): it learned to fill in leaf regions the labels left as ignore.

Two findings changed the code:

- Weighting lesion pixels ×2 made it over-estimate by about 2 points. The default is now 1.0, which gives a slightly lower bias (+1.9 points). The rest comes from blur at lesion edges; check it again on the real data.
- A morphological speckle clean-up made it worse, so it isn't used.

### In the app

- Severity runs **only** when a disease is named confidently. It is skipped for "Not sure", healthy leaves, and when no severity model is active.
- **No percentage without visible healthy leaf.** A bare-soil photo once came out as "100% damage", so now at least 0.5% healthy leaf (and 3% plant overall) must be visible, or the app says it couldn't measure. Under 1% shows as "<1%" with a note, not "0%".
- Result card: percentage, band, a 0–100 bar, a **damage map** toggle (lesions red, leaf edge green), and the note "this leaf only, not the whole plant".
- **Bands are provisional** (≤5% low, ≤25% moderate, above that high; `knowledge_base/severity.json`) and labelled as such. A disease's own `severity_bands` replaces them once validated cut-offs exist.
- A failing severity model never breaks a scan. Classifier and severity model are activated and rolled back independently (one active per kind, enforced by a database index).

## Part B — Treatment knowledge engine

**Sources added:** ICAR-CPRI (late blight weather requirements), ICAR JHULSACAST (Punjab calibration), ICAR-IIHR (tomato late blight), current ICAR-IIMR maize pages, TNAU (tomato leaf curl, tomato bacterial spot, chilli anthracnose, chilli pests), RHS and University of Kentucky (tomato leaf mould), and peer-reviewed reviews (maize foliar pathogens, chilli leaf curl). That's 43 references in total.

| Change | Detail |
|---|---|
| Gaps closed | Partly cited diseases: **7 → 1**. Grey leaf spot remains; no Indian source covers it |
| Late blight thresholds | Now cited: infection 7.2–26.7 °C, spores die below about 75% RH; JHULSACAST rule (7-day RH > 85% for ≥ 90 h and 7.2–26.6 °C for ≥ 115 h). Ready for Phase 8's weather rules |
| Maize doses | ICAR-IIMR: mancozeb 2.5–4 g/L for rust; thiram/captan seed treatment, mancozeb/hexaconazole or azoxystrobin + difenoconazole for turcicum blight. A Pseudomonas entry with an unverified dose was removed |
| **Antibiotics rejected** | Streptocycline (tomato bacterial spot) and streptomycin + tetracycline (rice bacterial blight): a December 2021 Government of India draft order bans their agricultural use, with a complete ban from 1 Jan 2024. Marked *rejected* with the reason, never shown. Final gazette status not verified |
| Review tooling | `make_review_packet.py` produces a printable 33-page packet (`documentation/kb_review_packet.html`). `record_review.py` records sign-off with reviewer, date and pre-harvest intervals into the JSON `review_log`, so git history is the audit trail. The validator enforces this |

## Verification

- Backend: **60 tests pass**. New ones cover severity bands, known-severity fixtures (4.2/14.8/49.7% true → 3.8/15.2/48.0% predicted), bare soil → no percentage, overlay output, wrong model type rejected, severity on a real scan, none for uncertain scans, a broken severity model not breaking scans, activating one kind keeping the other, and one active model per kind in the database.
- ML: **13 tests**. Knowledge-base validator: OK.
- Full stack in a browser: scan → severity stored, overlay saved and served, damage map loads, Photo/Map toggle, history "% damage" chip, admin shows the severity model, demo mode still works.
- **Bug fixed:** the scan route fetched "the active model" without a type filter, so after a severity model was activated it could have run the U-Net as the disease classifier. Caught by the broken-model test.

## What you need to do

1. Run the Phase 6 section of `train_colab.ipynb`: PlantSeg download, build, **review masks**, train, evaluate, export.
2. Register it: `python -m app.inference.register_model ../machine_learning/exported_models/unet-v1 --activate`.
3. Give `documentation/kb_review_packet.html` (print to PDF) to a plant pathologist, then record their sign-off with `knowledge_base/record_review.py`.
4. **For your report:** severity labels for healthy leaf are generated, not hand-annotated. Report "severity vs labels" as an approximation, and if you can, hand-check about 30 field photos.
