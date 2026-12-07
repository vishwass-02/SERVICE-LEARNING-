# Evaluation — SYNTHETIC SMOKE TEST (fake images, not a real model result)

This run uses generated leaf images to prove the pipeline works end to end. The numbers say nothing about real-world accuracy.


Predictions restricted to the selected crop, as in the app. Field = images from sources never trained on.

## SRS targets

| Target | Value | Pass |
|---|---|---|
| NFR-1 controlled macro-F1 >= 0.90 | 95.7% | ✅ |
| NFR-2 field macro-F1 (target 0.70) | 95.5% | ✅ |
| NFR-3 unsupported rejected >= 0.80 | 53.8% | ❌ |
| NFR-4 ECE <= 0.05 | 0.038 | ✅ |

## Summary

| Split | Images | Accuracy | Macro-F1 |
|---|---|---|---|
| val | 191 | 92.7% | 92.5% |
| test_controlled | 188 | 95.7% | 95.7% |
| test_field | 78 | 94.9% | 95.5% |

Temperature **T = 1.3633**, ECE on val 0.053 → 0.038.
Confidence threshold **0.8** — Lowest threshold with ≥95% selective accuracy on val. At this threshold 53.8% of 95 unsupported images are answered "Not sure".

## Threshold trade-off

| Threshold | Val coverage | Val selective acc | Field coverage | Field selective acc | Unsupported rejected |
|---|---|---|---|---|---|
| 0.30 | 100.0% | 92.7% | 100.0% | 94.9% | 0.0% |
| 0.35 | 100.0% | 92.7% | 100.0% | 94.9% | 0.7% |
| 0.40 | 100.0% | 92.7% | 100.0% | 94.9% | 2.4% |
| 0.45 | 99.5% | 92.6% | 100.0% | 94.9% | 4.1% |
| 0.50 | 99.0% | 93.1% | 100.0% | 94.9% | 7.3% |
| 0.55 | 97.4% | 93.0% | 98.7% | 96.1% | 13.9% |
| 0.60 | 97.4% | 93.0% | 97.4% | 96.1% | 21.7% |
| 0.65 | 94.8% | 92.8% | 97.4% | 96.1% | 28.2% |
| 0.70 | 92.1% | 93.8% | 97.4% | 96.1% | 34.5% |
| 0.75 | 88.5% | 94.1% | 92.3% | 97.2% | 45.5% |
| 0.80 | 85.3% | 95.7% | 89.7% | 98.6% | 53.8% |
| 0.85 | 82.2% | 96.8% | 85.9% | 98.5% | 60.3% |
| 0.90 | 79.6% | 96.7% | 80.8% | 98.4% | 68.1% |
| 0.95 | 67.5% | 97.7% | 66.7% | 100.0% | 75.2% |

## Accuracy by source

| Split:source | Accuracy | Images |
|---|---|---|
| test:ds_chili_bd | 100.0% | 15 |
| test:ds_chili_krishna | 100.0% | 7 |
| test:ds_chilli_bd_8814 | 100.0% | 12 |
| test:ds_plantdoc | 100.0% | 50 |
| test:ds_plantvillage | 97.1% | 70 |
| test:ds_rice_bd5 | 100.0% | 8 |
| test:ds_rice_sethy | 80.0% | 10 |
| test:ds_rice_uci | 100.0% | 6 |
| test:ds_riceleafbd | 60.0% | 10 |
| test_field:ds_local_field | 91.7% | 12 |
| test_field:ds_plantdoc | 95.5% | 66 |

## Background-shortcut probe

25 PlantVillage val images with the leaf blanked out. Most common prediction: **tomato_late_blight** (48.0%). No single class dominates.

## Per-class (controlled test)

| Class | Precision | Recall | F1 | Support |
|---|---|---|---|---|
| tomato_bacterial_spot | 100.0% | 88.9% | 94.1% | 9 |
| tomato_early_blight | 100.0% | 88.9% | 94.1% | 9 |
| tomato_late_blight | 90.9% | 100.0% | 95.2% | 10 |
| tomato_leaf_mold | 100.0% | 100.0% | 100.0% | 10 |
| tomato_yellow_leaf_curl | 100.0% | 100.0% | 100.0% | 10 |
| tomato_healthy | 90.9% | 100.0% | 95.2% | 10 |
| potato_early_blight | 100.0% | 100.0% | 100.0% | 10 |
| potato_late_blight | 100.0% | 100.0% | 100.0% | 10 |
| potato_healthy | 100.0% | 100.0% | 100.0% | 6 |
| rice_blast | 58.3% | 100.0% | 73.7% | 7 |
| rice_bacterial_leaf_blight | 83.3% | 50.0% | 62.5% | 10 |
| rice_brown_spot | 100.0% | 90.0% | 94.7% | 10 |
| rice_healthy | 100.0% | 100.0% | 100.0% | 7 |
| maize_common_rust | 100.0% | 100.0% | 100.0% | 10 |
| maize_gray_leaf_spot | 100.0% | 100.0% | 100.0% | 10 |
| maize_northern_leaf_blight | 100.0% | 100.0% | 100.0% | 9 |
| maize_healthy | 100.0% | 100.0% | 100.0% | 7 |
| chilli_anthracnose | 100.0% | 100.0% | 100.0% | 7 |
| chilli_bacterial_spot | 100.0% | 100.0% | 100.0% | 7 |
| chilli_leaf_curl | 100.0% | 100.0% | 100.0% | 10 |
| chilli_healthy | 100.0% | 100.0% | 100.0% | 10 |

## Per-class (field test)

| Class | Precision | Recall | F1 | Support |
|---|---|---|---|---|
| tomato_bacterial_spot | 88.9% | 88.9% | 88.9% | 9 |
| tomato_early_blight | 100.0% | 88.9% | 94.1% | 9 |
| tomato_late_blight | 100.0% | 77.8% | 87.5% | 9 |
| tomato_leaf_mold | 100.0% | 100.0% | 100.0% | 9 |
| tomato_yellow_leaf_curl | 100.0% | 100.0% | 100.0% | 6 |
| tomato_healthy | 66.7% | 100.0% | 80.0% | 6 |
| potato_early_blight | 100.0% | 100.0% | 100.0% | 6 |
| potato_late_blight | 100.0% | 100.0% | 100.0% | 6 |
| maize_common_rust | 100.0% | 100.0% | 100.0% | 6 |
| maize_gray_leaf_spot | 100.0% | 100.0% | 100.0% | 6 |
| maize_northern_leaf_blight | 100.0% | 100.0% | 100.0% | 6 |

Charts: `confusion_test.png`, `confusion_field.png`, `reliability_val.png`.
