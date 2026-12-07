# Severity — SYNTHETIC SMOKE TEST (fake images, not a real model result)

| Target | Value | Pass |
|---|---|---|
| lesion IoU >= 0.50 | 0.9903 | ✅ |
| severity MAE <= 5 pts | 3.65 | ✅ |

IoU — background 0.998 · leaf 0.998 · lesion 0.990 · lesion Dice 0.995

**severity vs true**: MAE 3.65 pts, median 1.93, within 5 pts 67%, band agreement 89%, correlation 0.962 (n=45)
**severity vs labels**: MAE 5.12 pts, median 1.32, within 5 pts 87%, band agreement 93%, correlation 0.741 (n=45)

Leaf/background labels are colour-based pseudo-labels, so 'vs labels' errors include label noise. Lesion labels are PlantSeg ground truth.

Charts: `severity_scatter.png`, `examples.png`.
