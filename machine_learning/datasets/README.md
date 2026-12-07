# Getting the datasets

Download each dataset yourself and extract it into `datasets/raw/<dataset_id>/` **as downloaded**. The builder finds class folders by name, so exact nesting doesn't matter. Don't rename folders; the names must match `class_map.json`.

| Folder (`datasets/raw/…`) | Dataset | Where | Size | Used for |
|---|---|---|---|---|
| `ds_plantvillage/` | PlantVillage (color) | Mendeley `tywbtsjrjv`, or the GitHub repo `spMohanty/PlantVillage-Dataset` (`raw/color/`) | ~1 GB | tomato, potato, maize classes. Background is randomised automatically |
| `ds_plantdoc/` | PlantDoc | `git clone https://github.com/pratikkayal/PlantDoc-Dataset` (keep its `train/` and `test/` folders) | ~1 GB | field images. `test/` becomes the **field test set** and is never trained on |
| `ds_rice_sethy/` | Rice Leaf Disease Image Samples | Mendeley `fwcj7stb8r` (v2) | ~0.5 GB | rice blast, BLB, brown spot |
| `ds_riceleafbd/` | RiceLeafBD | Mendeley `kx9rx8p2mz` | small | rice healthy, BLB, brown spot (real field) |
| `ds_rice_bd5/` | RiceLeafDisease-BD5 | Mendeley `sjkptpgv79` | small | rice blast, healthy. Narrow brown spot goes to the unsupported pool |
| `ds_rice_uci/` | UCI Rice Leaf Diseases | UCI dataset 486 | tiny | extra BLB / brown spot |
| `ds_chili_bd/` | Chili Leaf Disease (Bangladesh) | Mendeley `wzc6r6w5w5` | small | **only source for chilli anthracnose** |
| `ds_chili_krishna/` | Chili leaf, Krishna basin (India) | Mendeley `ymt8k9bjkn` | small | chilli bacterial spot, curl, healthy. Use the *original* images, not the augmented folder |
| `ds_chilli_bd_8814/` | Chilli Leaf Disease 8,814 | Mendeley `tm3v4zmh7c` | ~1 GB | chilli bacterial spot, curl, healthy |
| `ds_local_field/<disease_id>/` | **Your own photos** | phone, near Bangalore, labelled by a pathologist or KVK | — | field test only (the honest number for your report) |
| `ds_local_unsupported/` | **Your own photos** | pests, nutrient deficiency, other crops, soil, hands, random objects | — | "Not sure" test (NFR-3) |

Before training, record each licence in `documentation/dataset_plan.md`.

## Check the folder names first

```bash
python -m preprocessing.build_dataset --raw datasets/raw --out datasets/processed
```

Read the output carefully:

- **`missing_classes`**: a class with no training images. Usually a folder-name mismatch: compare the "Unmatched folders" list with `class_map.json` and fix the class map, not the dataset.
- **`largest_groups`**: groups of near-duplicate images. If one group has hundreds of images, `--group-dist` is too high for that data. Look at `nn_distance_hist` in `build_report.json`: true copies sit near 0, unrelated photos much higher. Pick a value in the valley between them.
- **`status.conflict`**: near-identical images carrying different labels. These are dropped; a high count means a dataset has labelling problems.

## Expected class coverage

See `documentation/dataset_plan.md`. Two known weak spots:

- **Chilli anthracnose** has one source, and its symptoms mostly show on fruit. Expect low field recall.
- **Potato and maize healthy** have no field images, so their field-test numbers will be missing.
