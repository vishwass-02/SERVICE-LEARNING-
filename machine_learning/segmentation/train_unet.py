"""Train the severity U-Net: 3 classes (background, leaf, lesion), pixels labelled 255 are ignored.

    python -m segmentation.train_unet --data datasets/seg_processed --out runs/unet_v1
    python -m segmentation.train_unet --data /tmp/seg_proc --out /tmp/unet --encoder scratch --img 128   # offline smoke test

Encoders:
  effb0    EfficientNetB0 pretrained on ImageNet (default; best accuracy for a ~4 M-parameter model)
  scratch  small plain U-Net, no pretrained weights (smoke tests / very small devices)
Loss = cross-entropy on labelled pixels + soft Dice on the lesion class (lesions are a small share of pixels).
Severity is NOT a training target; it is computed from the predicted mask: lesion / (leaf + lesion).
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import random
import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("TF_CPP_MIN_LOG_LEVEL", "2")
import keras  # noqa: E402
import tensorflow as tf  # noqa: E402

N_CLASSES, IGNORE = 3, 255
CLASS_NAMES = ["background", "leaf", "lesion"]
EFFB0_SKIPS = ["block2a_expand_activation", "block3a_expand_activation", "block4a_expand_activation", "block6a_expand_activation"]


def read_split(data: Path, split: str) -> tuple[list[str], list[str]]:
    rows = [r for r in csv.DictReader(open(data / "manifest.csv")) if r["split"] == split]
    return [str(data / "images" / f"{r['id']}.jpg") for r in rows], [str(data / "masks" / f"{r['id']}.png") for r in rows]


def make_ds(imgs: list[str], masks: list[str], img: int, batch: int, train: bool, seed: int) -> tf.data.Dataset:
    ds = tf.data.Dataset.from_tensor_slices((imgs, masks))
    if train:
        ds = ds.shuffle(len(imgs), seed=seed, reshuffle_each_iteration=True)

    def load(ip, mp):
        x = tf.cast(tf.io.decode_jpeg(tf.io.read_file(ip), channels=3), tf.float32)
        y = tf.io.decode_png(tf.io.read_file(mp), channels=1)
        h, w = tf.shape(x)[0], tf.shape(x)[1]
        s = tf.minimum(h, w)
        if train:
            side = tf.cast(tf.cast(s, tf.float32) * tf.random.uniform([], 0.6, 1.0), tf.int32)
            oy = tf.random.uniform([], 0, h - side + 1, dtype=tf.int32)
            ox = tf.random.uniform([], 0, w - side + 1, dtype=tf.int32)
        else:
            side, oy, ox = s, (h - s) // 2, (w - s) // 2
        x = tf.image.resize(x[oy:oy + side, ox:ox + side], (img, img))                       # bilinear, as at inference
        y = tf.image.resize(y[oy:oy + side, ox:ox + side], (img, img), method="nearest")
        if train:
            if tf.random.uniform([]) < 0.5:
                x, y = tf.image.flip_left_right(x), tf.image.flip_left_right(y)
            if tf.random.uniform([]) < 0.5:
                x, y = tf.image.flip_up_down(x), tf.image.flip_up_down(y)
            k = tf.random.uniform([], 0, 4, dtype=tf.int32)
            x, y = tf.image.rot90(x, k), tf.image.rot90(y, k)
            x = tf.image.random_brightness(x, 0.15 * 255)
            x = tf.image.random_contrast(x, 0.8, 1.25)
            x = tf.image.random_saturation(x, 0.8, 1.2)
            x = tf.clip_by_value(x, 0.0, 255.0)
        return x, tf.cast(y[..., 0], tf.int32)

    return ds.map(load, num_parallel_calls=tf.data.AUTOTUNE).batch(batch).prefetch(tf.data.AUTOTUNE)


def conv_block(x, f: int):
    for _ in range(2):
        x = keras.layers.Conv2D(f, 3, padding="same", use_bias=False)(x)
        x = keras.layers.BatchNormalization(momentum=0.9)(x)
        x = keras.layers.ReLU()(x)
    return x


def build_unet(encoder: str, img: int, weights: str | None) -> keras.Model:
    inp = keras.Input((img, img, 3), name="image")
    if encoder == "effb0":
        base = keras.applications.EfficientNetB0(include_top=False, weights=weights, input_tensor=inp)
        skips = [base.get_layer(n).output for n in EFFB0_SKIPS]            # /2, /4, /8, /16
        x = base.get_layer("top_activation").output                         # /32
        x = keras.layers.Conv2D(256, 1, use_bias=False)(x)              # squeeze 1280 → 256 before the decoder
        for f, s in zip((128, 64, 48, 32), reversed(skips)):
            x = keras.layers.UpSampling2D(interpolation="bilinear")(x)
            x = conv_block(keras.layers.Concatenate()([x, s]), f)
        x = keras.layers.UpSampling2D(interpolation="bilinear")(x)
        x = conv_block(x, 16)
    else:
        x = keras.layers.Rescaling(1 / 255.0)(inp)
        skips = []
        for f in (16, 32, 64, 128):
            x = conv_block(x, f); skips.append(x); x = keras.layers.MaxPooling2D()(x)
        x = conv_block(x, 256)
        for f, s in zip((128, 64, 32, 16), reversed(skips)):
            x = keras.layers.UpSampling2D(interpolation="bilinear")(x)
            x = conv_block(keras.layers.Concatenate()([x, s]), f)
    out = keras.layers.Conv2D(N_CLASSES, 1, name="logits", dtype="float32")(x)
    return keras.Model(inp, out, name=f"unet_{encoder}")


class MaskedLoss(keras.losses.Loss):
    """CE over labelled pixels + soft Dice on the lesion class."""

    def __init__(self, lesion_weight: float = 1.0, dice_weight: float = 1.0, **kw):
        super().__init__(**kw)
        self.lw, self.dw = lesion_weight, dice_weight

    def call(self, y_true, logits):
        y = tf.cast(y_true, tf.int32)
        valid = tf.cast(tf.not_equal(y, IGNORE), tf.float32)
        y0 = tf.where(tf.equal(y, IGNORE), 0, y)
        ce = tf.nn.sparse_softmax_cross_entropy_with_logits(labels=y0, logits=logits)
        w = valid * tf.where(tf.equal(y0, 2), self.lw, 1.0)
        ce = tf.reduce_sum(ce * w) / (tf.reduce_sum(w) + 1e-6)
        p = tf.nn.softmax(logits)[..., 2] * valid
        t = tf.cast(tf.equal(y0, 2), tf.float32) * valid
        dice = 1 - (2 * tf.reduce_sum(p * t) + 1) / (tf.reduce_sum(p) + tf.reduce_sum(t) + 1)
        return ce + self.dw * dice


class MaskedAcc(keras.metrics.Metric):
    def __init__(self, name="px_acc", **kw):
        super().__init__(name=name, **kw)
        self.ok = self.add_weight(name="ok", initializer="zeros")
        self.n = self.add_weight(name="n", initializer="zeros")

    def update_state(self, y_true, logits, sample_weight=None):
        y = tf.cast(y_true, tf.int32)
        valid = tf.not_equal(y, IGNORE)
        pred = tf.argmax(logits, -1, output_type=tf.int32)
        self.ok.assign_add(tf.reduce_sum(tf.cast(valid & tf.equal(pred, y), tf.float32)))
        self.n.assign_add(tf.reduce_sum(tf.cast(valid, tf.float32)))

    def result(self):
        return self.ok / (self.n + 1e-6)


def main(argv: list[str] | None = None) -> dict:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data", type=Path, default=Path("datasets/seg_processed"))
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--encoder", choices=["effb0", "scratch"], default="effb0")
    ap.add_argument("--img", type=int, default=256)
    ap.add_argument("--batch", type=int, default=16)
    ap.add_argument("--epochs", type=int, default=40)
    ap.add_argument("--lr", type=float, default=5e-4)
    ap.add_argument("--freeze-epochs", type=int, default=3, help="effb0: train decoder only for the first N epochs")
    ap.add_argument("--weights", default="imagenet", help="'imagenet' or 'none'")
    ap.add_argument("--patience", type=int, default=8)
    ap.add_argument("--lesion-weight", type=float, default=1.0,
                    help="extra CE weight on lesion pixels; >1 biases masks toward lesion (2.0 over-estimated severity by ~2 pts in tests)")
    ap.add_argument("--dice-weight", type=float, default=1.0)
    ap.add_argument("--seed", type=int, default=42)
    a = ap.parse_args(argv)

    random.seed(a.seed); np.random.seed(a.seed); tf.random.set_seed(a.seed)
    if tf.config.list_physical_devices("GPU"):
        keras.mixed_precision.set_global_policy("mixed_float16")
    a.out.mkdir(parents=True, exist_ok=True)
    tr = make_ds(*read_split(a.data, "train"), a.img, a.batch, True, a.seed)
    va = make_ds(*read_split(a.data, "val"), a.img, a.batch, False, a.seed)
    weights = None if (a.weights == "none" or a.encoder == "scratch") else a.weights
    model = build_unet(a.encoder, a.img, weights)
    cbs = [keras.callbacks.ModelCheckpoint(a.out / "best.keras", monitor="val_loss", save_best_only=True),
           keras.callbacks.EarlyStopping(monitor="val_loss", patience=a.patience, restore_best_weights=True),
           keras.callbacks.ReduceLROnPlateau(monitor="val_loss", factor=0.3, patience=max(2, a.patience // 3), min_lr=1e-6),
           keras.callbacks.CSVLogger(a.out / "history.csv", append=True)]
    t0 = time.time()
    encoder_layers = [l for l in model.layers if l.name.startswith(("block", "stem", "top_"))] if a.encoder == "effb0" else []
    if encoder_layers and weights and a.freeze_epochs:
        for l in encoder_layers:
            l.trainable = False
        model.compile(optimizer=keras.optimizers.Adam(a.lr * 2), loss=MaskedLoss(a.lesion_weight, a.dice_weight), metrics=[MaskedAcc()])
        model.fit(tr, validation_data=va, epochs=a.freeze_epochs, callbacks=cbs, verbose=2)
        for l in encoder_layers:
            l.trainable = not isinstance(l, keras.layers.BatchNormalization)
    model.compile(optimizer=keras.optimizers.Adam(a.lr), loss=MaskedLoss(a.lesion_weight, a.dice_weight), metrics=[MaskedAcc()])
    model.fit(tr, validation_data=va, epochs=a.epochs, callbacks=cbs, verbose=2)
    model.save(a.out / "model.keras")

    stored = 320
    rep = a.data / "build_report.json"
    if rep.is_file():
        stored = json.loads(rep.read_text()).get("args", {}).get("size", 320)
    info = {"kind": "segmenter", "encoder": a.encoder, "img": a.img, "weights": a.weights if weights else "none",
            "classes": CLASS_NAMES, "stored_short_side": stored, "params": int(model.count_params()),
            "train_seconds": round(time.time() - t0), "args": {k: str(v) for k, v in vars(a).items()},
            "tf_version": tf.__version__}
    (a.out / "train_info.json").write_text(json.dumps(info, indent=2))
    print(f"saved {a.out / 'model.keras'} ({info['params']:,} params, {info['train_seconds']} s)")
    return info


if __name__ == "__main__":
    main()
