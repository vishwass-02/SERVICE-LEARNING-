"""Transfer-learning training (SRS Phase 4).

    python -m training.train --data datasets/processed --out runs/mnv3s_v1

Two stages:
  1. Head only (base frozen)            --epochs-head, --lr-head
  2. Fine-tune top of the base network  --epochs-ft,   --lr-ft (roadmap: Adam 1e-4), BatchNorm stays frozen
The model outputs LOGITS (no softmax) so evaluation can calibrate them with temperature scaling.
Inputs are RGB 0–255; the Keras application models include their own preprocessing.
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import random
import sys
import time
from collections import Counter
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from mlcommon import class_map_hash, class_names, load_class_map  # noqa: E402

os.environ.setdefault("TF_CPP_MIN_LOG_LEVEL", "2")
import keras  # noqa: E402
import tensorflow as tf  # noqa: E402

ARCHS = {
    "mnv3s": lambda **kw: keras.applications.MobileNetV3Small(include_preprocessing=True, minimalistic=False, **kw),
    "mnv3l": lambda **kw: keras.applications.MobileNetV3Large(include_preprocessing=True, minimalistic=False, **kw),
    "effb0": lambda **kw: keras.applications.EfficientNetB0(**kw),
}


def read_split(data: Path, split: str) -> tuple[list[str], np.ndarray]:
    rows = [r for r in csv.DictReader(open(data / "splits.csv")) if r["split"] == split]
    return [str(data / r["file"]) for r in rows], np.array([int(r["class_index"]) for r in rows], dtype=np.int32)


def make_ds(files: list[str], labels: np.ndarray, img: int, batch: int, train: bool, seed: int) -> tf.data.Dataset:
    ds = tf.data.Dataset.from_tensor_slices((files, labels))
    if train:
        ds = ds.shuffle(len(files), seed=seed, reshuffle_each_iteration=True)

    def load(path, y):
        x = tf.io.decode_jpeg(tf.io.read_file(path), channels=3)
        if train:
            # Random-resized crop (scale 0.55–1) — simulates framing differences between phones/farmers.
            shape = tf.shape(x)
            side = tf.cast(tf.cast(tf.minimum(shape[0], shape[1]), tf.float32) * tf.random.uniform([], 0.55, 1.0), tf.int32)
            x = tf.image.random_crop(x, tf.stack([side, side, 3]))
            x = tf.image.resize(x, (img, img))
            x = tf.image.random_flip_left_right(x)
            x = tf.image.random_flip_up_down(x)
            x = tf.image.rot90(x, tf.random.uniform([], 0, 4, dtype=tf.int32))
            x = tf.image.random_brightness(x, 0.2 * 255)          # field light varies a lot
            x = tf.image.random_contrast(x, 0.75, 1.3)
            x = tf.image.random_saturation(x, 0.75, 1.3)
            x = tf.image.random_hue(x, 0.03)                       # small: lesion colour is a real signal
            x = tf.clip_by_value(x, 0.0, 255.0)
        else:
            shape = tf.shape(x)
            side = tf.minimum(shape[0], shape[1])
            x = tf.image.resize_with_crop_or_pad(x, side, side)     # centre square, like the app's preview
            x = tf.image.resize(x, (img, img))
        return x, y

    return ds.map(load, num_parallel_calls=tf.data.AUTOTUNE).batch(batch).prefetch(tf.data.AUTOTUNE)


def baseline_cnn(input_shape, include_top=False, weights=None) -> keras.Model:
    """Small from-scratch CNN — the roadmap's baseline, to show what transfer learning adds."""
    inp = keras.Input(input_shape)
    x = keras.layers.Rescaling(1 / 255.0)(inp)
    for f in (32, 64, 128, 192):
        x = keras.layers.Conv2D(f, 3, padding="same", use_bias=False)(x)
        x = keras.layers.BatchNormalization(momentum=0.9)(x)
        x = keras.layers.ReLU()(x)
        x = keras.layers.Conv2D(f, 3, padding="same", use_bias=False)(x)
        x = keras.layers.BatchNormalization(momentum=0.9)(x)
        x = keras.layers.ReLU()(x)
        x = keras.layers.MaxPooling2D()(x)
    return keras.Model(inp, x, name="baseline_cnn")


ARCHS["cnn"] = baseline_cnn


def build_model(arch: str, n: int, img: int, weights: str | None, dropout: float) -> tuple[keras.Model, keras.Model]:
    if arch == "cnn":
        weights = None                            # always trained from scratch
    base = ARCHS[arch](input_shape=(img, img, 3), include_top=False, weights=weights)
    inp = keras.Input((img, img, 3), name="image")
    if weights is None:
        # Smoke-test path only (no internet for ImageNet weights): a random base must train fully,
        # BatchNorm included, or its features collapse.
        base.trainable = True
        for layer in base.layers:                 # default 0.999 needs thousands of steps to settle
            if isinstance(layer, keras.layers.BatchNormalization):
                layer.momentum = 0.9
        x = base(inp)
    else:
        base.trainable = False
        x = base(inp, training=False)             # pretrained BatchNorm stays in inference mode in both stages
    x = keras.layers.GlobalAveragePooling2D()(x)
    x = keras.layers.Dropout(dropout)(x)
    out = keras.layers.Dense(n, name="logits", dtype="float32")(x)
    return keras.Model(inp, out, name=f"{arch}_plant"), base


def class_weights(y: np.ndarray, n: int) -> dict[int, float]:
    """Square-root inverse frequency: helps small classes without letting them dominate."""
    c = Counter(y.tolist())
    w = {k: (len(y) / (n * c.get(k, 1))) ** 0.5 for k in range(n)}
    mean = np.mean(list(w.values()))
    return {k: float(v / mean) for k, v in w.items()}


def main(argv: list[str] | None = None) -> dict:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data", type=Path, default=Path("datasets/processed"))
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--arch", choices=["mnv3s", "mnv3l", "effb0", "cnn"], default="mnv3s")
    ap.add_argument("--img", type=int, default=224)
    ap.add_argument("--batch", type=int, default=32)
    ap.add_argument("--epochs-head", type=int, default=5)
    ap.add_argument("--epochs-ft", type=int, default=40)
    ap.add_argument("--lr-head", type=float, default=1e-3)
    ap.add_argument("--lr-ft", type=float, default=1e-4)
    ap.add_argument("--unfreeze", type=float, default=0.35, help="fraction of base layers (from the top) to fine-tune")
    ap.add_argument("--dropout", type=float, default=0.25)
    ap.add_argument("--label-smoothing", type=float, default=0.0)
    ap.add_argument("--patience", type=int, default=7)
    ap.add_argument("--weights", default="imagenet", help="'imagenet' or 'none' (offline smoke tests only)")
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--max-steps", type=int, default=0, help="limit steps per epoch (smoke tests)")
    a = ap.parse_args(argv)

    random.seed(a.seed); np.random.seed(a.seed); tf.random.set_seed(a.seed)
    if tf.config.list_physical_devices("GPU"):
        keras.mixed_precision.set_global_policy("mixed_float16")
    a.out.mkdir(parents=True, exist_ok=True)

    names = class_names(load_class_map())
    n = len(names)
    tr_f, tr_y = read_split(a.data, "train")
    va_f, va_y = read_split(a.data, "val")
    missing = sorted(set(range(n)) - set(tr_y.tolist()))
    if missing:
        raise SystemExit(f"No training images for: {[names[i] for i in missing]} — fix the dataset before training.")
    train_ds = make_ds(tr_f, tr_y, a.img, a.batch, True, a.seed)
    val_ds = make_ds(va_f, va_y, a.img, a.batch, False, a.seed)
    if a.max_steps:
        train_ds = train_ds.take(a.max_steps)

    model, base = build_model(a.arch, n, a.img, None if a.weights == "none" else a.weights, a.dropout)
    # Integer labels; label smoothing needs one-hot, so use categorical CE on one-hot via a small wrapper.
    if a.label_smoothing:
        train_ds = train_ds.map(lambda x, y: (x, tf.one_hot(y, n)))
        val_ds = val_ds.map(lambda x, y: (x, tf.one_hot(y, n)))
        loss = keras.losses.CategoricalCrossentropy(from_logits=True, label_smoothing=a.label_smoothing)
        acc = keras.metrics.CategoricalAccuracy(name="acc")
    else:
        loss = keras.losses.SparseCategoricalCrossentropy(from_logits=True)
        acc = keras.metrics.SparseCategoricalAccuracy(name="acc")
    cw = class_weights(tr_y, n)

    def callbacks(stage: str):
        return [
            keras.callbacks.ModelCheckpoint(a.out / f"best_{stage}.keras", monitor="val_loss", save_best_only=True),
            keras.callbacks.EarlyStopping(monitor="val_loss", patience=a.patience, restore_best_weights=True),
            keras.callbacks.ReduceLROnPlateau(monitor="val_loss", factor=0.3, patience=max(2, a.patience // 3), min_lr=1e-6),
            keras.callbacks.CSVLogger(a.out / f"history_{stage}.csv"),
        ]

    t0 = time.time()
    model.compile(optimizer=keras.optimizers.Adam(a.lr_head), loss=loss, metrics=[acc])
    model.fit(train_ds, validation_data=val_ds, epochs=a.epochs_head, class_weight=cw, callbacks=callbacks("head"), verbose=2)

    if a.epochs_ft > 0 and a.weights != "none" and a.arch != "cnn":
        base.trainable = True
        cut = int(len(base.layers) * (1 - a.unfreeze))
        for i, layer in enumerate(base.layers):
            layer.trainable = i >= cut and not isinstance(layer, keras.layers.BatchNormalization)
        model.compile(optimizer=keras.optimizers.Adam(a.lr_ft), loss=loss, metrics=[acc])
        model.fit(train_ds, validation_data=val_ds, epochs=a.epochs_ft, class_weight=cw, callbacks=callbacks("ft"), verbose=2)

    model.save(a.out / "model.keras")
    info = {
        "arch": a.arch, "img": a.img, "weights": a.weights, "classes": names, "class_map_hash": class_map_hash(),
        "train_images": len(tr_f), "val_images": len(va_f), "train_seconds": round(time.time() - t0),
        "class_weights": cw, "args": {k: str(v) for k, v in vars(a).items()},
        "params": int(model.count_params()), "tf_version": tf.__version__, "keras_version": keras.__version__,
    }
    (a.out / "train_info.json").write_text(json.dumps(info, indent=2))
    print(f"saved {a.out / 'model.keras'}  ({info['params']:,} params, {info['train_seconds']} s)")
    return info


if __name__ == "__main__":
    main()
