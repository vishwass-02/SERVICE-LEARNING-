"""Phase 9: the phone's preprocessing (frontend/src/lib/ondevice/preprocess.ts) must match the server's.
Pillow's bicubic step must be byte-identical; the final float input within 1e-3 (float32 rounding order)."""
import json
import shutil
import subprocess
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from app.inference.tflite_classifier import preprocess

ROOT = Path(__file__).parents[2]
FIX = Path(__file__).parent / "fixtures" / "images"
NODE = shutil.which("node")
pytestmark = pytest.mark.skipif(NODE is None, reason="node not installed")

RUNNER = """
import { pilBicubicResize, preprocess, roundHalfEven } from "%s";
import { readFileSync, writeFileSync } from "node:fs";
const cases = JSON.parse(readFileSync(process.argv[2], "utf8"));
const out = cases.map((c) => {
  const raw = new Uint8Array(readFileSync(c.raw));
  const img = { data: raw, width: c.w, height: c.h };
  const scale = 256 / Math.min(c.w, c.h);
  const rs = scale < 1 ? pilBicubicResize(img, roundHalfEven(c.w * scale), roundHalfEven(c.h * scale)) : img;
  writeFileSync(c.raw + ".resized", rs.data);
  writeFileSync(c.raw + ".input", Buffer.from(preprocess(img, c.size).buffer));
  return { w: rs.width, h: rs.height };
});
process.stdout.write(JSON.stringify(out));
"""


def _cases(tmp: Path):
    rng = np.random.default_rng(0)
    imgs = []
    for w, h in [(600, 450), (451, 800), (1024, 768), (300, 300), (257, 1000), (200, 150)]:   # last two: barely/no shrink
        yy, xx = np.mgrid[0:h, 0:w]
        a = np.stack([(xx * 255 // w), (yy * 255 // h), rng.integers(0, 256, (h, w))], -1).astype(np.uint8)
        imgs.append((f"synthetic_{w}x{h}", Image.fromarray(a)))
    for p in sorted(FIX.glob("*.jpg")):
        imgs.append((p.stem, Image.open(p).convert("RGB")))
    cases = []
    for name, im in imgs:
        raw = tmp / f"{name}.rgb"
        raw.write_bytes(np.asarray(im).tobytes())
        cases.append({"name": name, "raw": str(raw), "w": im.width, "h": im.height, "size": 112, "im": im})
    return cases


def test_preprocess_matches_server(tmp_path):
    cases = _cases(tmp_path)
    (tmp_path / "cases.json").write_text(json.dumps([{k: v for k, v in c.items() if k != "im"} for c in cases]))
    (tmp_path / "run.mts").write_text(RUNNER % (ROOT / "frontend/src/lib/ondevice/preprocess.ts").as_posix())
    p = subprocess.run([NODE, "--experimental-strip-types", "--no-warnings", str(tmp_path / "run.mts"), str(tmp_path / "cases.json")],
                       capture_output=True, text=True, timeout=180)
    assert p.returncode == 0, p.stderr
    sizes = json.loads(p.stdout)
    assert len(cases) > 8
    for c, sz in zip(cases, sizes):
        im = c["im"]
        scale = 256 / min(im.size)
        ref = im.resize((round(im.width * scale), round(im.height * scale)), Image.BICUBIC) if scale < 1 else im
        assert (sz["w"], sz["h"]) == ref.size, c["name"]
        got = np.frombuffer(Path(c["raw"] + ".resized").read_bytes(), np.uint8).reshape(ref.height, ref.width, 3)
        diff = np.abs(got.astype(int) - np.asarray(ref).astype(int))
        assert diff.max() == 0, f"{c['name']}: bicubic differs by up to {diff.max()} at {np.argwhere(diff > 0)[:3].tolist()}"
        x_ts = np.frombuffer(Path(c["raw"] + ".input").read_bytes(), np.float32).reshape(112, 112, 3)
        x_py = preprocess(im, 112, 256)
        assert np.abs(x_ts - x_py).max() < 1e-3, c["name"]
