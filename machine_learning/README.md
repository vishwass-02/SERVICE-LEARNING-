# Machine learning (Phase 4)

Pipeline: **build dataset → group-aware split → train → evaluate → export**. Every step is a plain Python module run from this folder. The Colab notebook `notebooks/train_colab.ipynb` runs them in order on a free T4 GPU.

```bash
cd machine_learning
pip install -r requirements.txt
python -m preprocessing.build_dataset --raw datasets/raw --out datasets/processed     # merge, clean, de-duplicate
python -m preprocessing.split --data datasets/processed --max-per-class 1200         # 70/15/15 + field + unsupported
python -m training.train --data datasets/processed --out runs/mnv3s_v1 --arch mnv3s  # transfer learning
python -m evaluation.evaluate --run runs/mnv3s_v1 --data datasets/processed          # SRS targets, calibration, threshold
python -m training.export --run runs/mnv3s_v1 --name mnv3s-v1                        # model + TFLite + metadata.json
```

Dataset download guide: `datasets/README.md`. Design decisions and how to read the results: `../documentation/phase4_training.md`.

## Test without data or a GPU

```bash
python -m pytest tests -q                                            # unit tests (no TensorFlow needed)
python -m tools.make_synthetic --out /tmp/synth_raw                  # fake data in the real folder layout
python -m preprocessing.build_dataset --raw /tmp/synth_raw --out /tmp/synth_proc
python -m preprocessing.split --data /tmp/synth_proc
python -m training.train --data /tmp/synth_proc --out /tmp/run --img 112 --epochs-head 30 --epochs-ft 0 --lr-head 2e-3 --weights none
python -m evaluation.evaluate --run /tmp/run --data /tmp/synth_proc
```

`--weights none` exists only for offline smoke tests; real training always uses ImageNet weights.

## Files

| Path | What |
|---|---|
| `mlcommon.py` | class map, 256-bit dHash, near-duplicate search, leaf mask, background randomisation, temperature scaling, ECE, crop masking |
| `preprocessing/build_dataset.py` | merges sources via `datasets/class_map.json`; validates, de-duplicates, groups, randomises lab backgrounds |
| `preprocessing/split.py` | group-aware stratified split; field and unsupported test sets; leakage assertions |
| `training/train.py` | MobileNetV3-Small/Large, EfficientNetB0 or baseline CNN; two-stage fine-tuning; logits output |
| `evaluation/evaluate.py` | per-split reports, confusion matrices, per-source accuracy, calibration, threshold table, shortcut probe, SRS pass/fail |
| `evaluation/compare.py` | comparison table across runs |
| `training/export.py` | `exported_models/<name>/` with model.keras, model_fp16.tflite, labels.txt, metadata.json |
| `tools/make_synthetic.py` | fake dataset for pipeline tests |
| `notebooks/train_colab.ipynb` | the whole thing on Colab |

## Severity (Phase 6)

```bash
python -m segmentation.build_seg_dataset --src datasets/raw/ds_plantseg --out datasets/seg_processed   # + review.html
python -m segmentation.train_unet --data datasets/seg_processed --out runs/unet_v1                    # EfficientNetB0 U-Net
python -m segmentation.evaluate_seg --run runs/unet_v1 --data datasets/seg_processed
python -m segmentation.export_seg --run runs/unet_v1 --name unet-v1
```

Smoke test without data: `python -m tools.make_synthetic_seg --out /tmp/synth_seg`, then build with `--src /tmp/synth_seg`, train with `--encoder scratch --img 128`, and evaluate with `--gt-leaf /tmp/synth_seg/gt_leaf`. See `../documentation/phase6_severity_treatment.md`.
