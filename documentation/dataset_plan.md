# Dataset plan (Phase 1 output → used in Phase 4)

## Coverage matrix

✓ = class present · — = not present · (f) = field / natural-background images

| Class | PlantVillage (lab) | PlantDoc (f) | Rice/Chilli sources (f) | Gap? |
|---|---|---|---|---|
| Tomato early blight | ✓ | ✓ | | |
| Tomato late blight | ✓ | ✓ | | |
| Tomato bacterial spot | ✓ | ✓ | | |
| Tomato leaf mold | ✓ | ✓ | | small field set |
| Tomato yellow leaf curl | ✓ | ✓ | | |
| Tomato healthy | ✓ | ✓ | | |
| Potato early blight | ✓ | ✓ | | |
| Potato late blight | ✓ | ✓ | | |
| Potato healthy | ✓ | — | | **no field healthy images** |
| Rice blast | — | — | Sethy 2020, BD5 | |
| Rice bacterial leaf blight | — | — | Sethy 2020, RiceLeafBD, UCI | |
| Rice brown spot | — | — | Sethy 2020, RiceLeafBD, UCI | |
| Rice healthy | — | — | RiceLeafBD, BD5 | Sethy has no healthy class |
| Maize common rust | ✓ (black background!) | ✓ | | **background shortcut risk** |
| Maize gray leaf spot | ✓ | ✓ | | |
| Maize northern leaf blight | ✓ | ✓ | | |
| Maize healthy | ✓ | — | | **no field healthy images** |
| Chilli anthracnose | — | — | Chili-BD (wzc6r6w5w5) only | **single source, mostly fruit symptom** |
| Chilli leaf curl | — | — | Chili-BD, Krishna basin (India), BD-8814 | |
| Chilli bacterial spot | — (bell pepper only) | — | Krishna basin (India), BD-8814 | |
| Chilli healthy | — | — | all three | |

Source ids and URLs: `knowledge_base/references.json`. Folder names: `machine_learning/datasets/class_map.json`.

## Licences — fill before training

| Dataset | Licence | Checked by | Date |
|---|---|---|---|
| PlantVillage | CC0 1.0 | | |
| PlantDoc | check repo | | |
| Rice — Sethy (fwcj7stb8r) | check Mendeley page | | |
| RiceLeafBD (kx9rx8p2mz) | check | | |
| Rice BD5 (sjkptpgv79) | check | | |
| UCI Rice (486) | check (UCI usually CC BY 4.0) | | |
| Chili-BD (wzc6r6w5w5) | check | | |
| Chili Krishna basin (ymt8k9bjkn) | check | | |
| Chilli BD-8814 (tm3v4zmh7c) | check | | |

## Things that will bite you

1. **Background shortcut.** PlantVillage corn common rust is shot on black, everything else on grey. Crop or segment the leaf, or randomise backgrounds, before training. Check Grad-CAM on that class.
2. **"Narrow brown spot" ≠ "brown spot".** Different pathogens. Keep BD5's narrow-brown-spot folder out of `rice_brown_spot`.
3. **Augmented copies.** Some Mendeley datasets ship augmented images next to originals. Use originals only and augment yourself, or the same leaf lands in train and test.
4. **Leakage.** Split by source image / plant (group split), not by file. Use perceptual hashing to catch near-duplicates across datasets.
5. **Domain imbalance.** PlantVillage has ~54k images; rice/chilli sources have 1.5–6k. Cap per-class counts or use class weights, and report metrics per source.
6. **Unsupported pool.** Keep chilli Cercospora, nutrient deficiency, powdery mildew, tomato Septoria/target spot/mosaic/spider mite, bell pepper, and random non-plant photos as an "unsupported" set for NFR-3.

## Local data collection (recommended, ~2 weekends)

- Target: 50–100 phone photos per class from farms near Bangalore (start with tomato, chilli, rice).
- Capture protocol: one leaf filling the frame, natural light, note crop / date / GPS / phone model.
- Labels: confirmed by a pathologist or KVK staff, not by the team alone.
- Use: **test set only** at first — this is the honest field-performance number for your report.

## Split strategy

| Split | Contents |
|---|---|
| train / val (70/15) | All sources, group-split |
| test-controlled (15) | Held-out group from same sources → NFR-1 |
| test-field | PlantDoc test + locally collected images, never seen in training → NFR-2 |
| test-unsupported | Pool above → NFR-3 |
