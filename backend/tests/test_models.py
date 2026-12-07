"""Phase 5: real model inference, registration checks, admin activation/rollback.
Uses tests/fixtures/synth-smoke — a small model trained on SYNTHETIC images (not a real disease model)."""
import json
import shutil
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from app.database.db import service_tx
from app.inference import classifier as clf_mod
from app.inference.register_model import activate_model, register
from app.inference.tflite_classifier import ModelLoadError, TFLiteClassifier, preprocess, tf_bilinear_resize

FIX = Path(__file__).parent / "fixtures"
LABELS = json.loads((FIX / "images" / "labels.json").read_text())


@pytest.fixture(scope="module")
def models_dir(tmp_path_factory, database):
    from app.config import get_settings
    d = tmp_path_factory.mktemp("models")
    s = get_settings()
    old = s.models_dir
    s.models_dir = d
    clf_mod.clear_cache()
    yield d
    s.models_dir = old
    clf_mod.clear_cache()


@pytest.fixture
def restore_demo():
    yield
    with service_tx() as c:
        activate_model(c, "demo-mock-0")


def copy_model(dst_root: Path, name: str) -> Path:
    d = dst_root / f"src_{name}"
    shutil.copytree(FIX / "synth-smoke", d)
    meta = json.loads((d / "metadata.json").read_text())
    meta["name"] = name
    (d / "metadata.json").write_text(json.dumps(meta))
    return d


def make_admin(client, h):
    uid = client.get("/api/me", headers=h).json()["id"]
    with service_tx() as c:
        c.execute("update users set is_admin = true where id = %s", (uid,))


# ---------- preprocessing parity (golden values computed with real TensorFlow) ----------

def test_resize_matches_tensorflow():
    g = np.load(FIX / "tf_resize_golden.npz")
    assert np.abs(tf_bilinear_resize(g["x"], 16, 16) - g["y"]).max() < 1e-3
    assert np.abs(tf_bilinear_resize(g["x"], 64, 80) - g["y2"]).max() < 1e-3


def test_preprocess_shape_and_range():
    x = preprocess(Image.new("RGB", (1024, 768), (10, 200, 30)), 112)
    assert x.shape == (112, 112, 3) and x.dtype == np.float32
    assert np.allclose(x[50, 50], [10, 200, 30], atol=1)


# ---------- classifier ----------

def test_classifier_restricts_to_crop_and_is_calibrated():
    c = TFLiteClassifier(FIX / "synth-smoke")
    ids = [x for x in c.classes if x.startswith("rice_")]
    preds = c.predict(Image.open(FIX / "images" / "rice_blast.jpg"), ids)
    assert [p.disease_id for p in preds][0] == "rice_blast"
    assert all(p.disease_id.startswith("rice_") for p in preds)
    assert sum(p.p for p in preds) <= 1.0001


@pytest.mark.parametrize("fname,label", sorted(LABELS.items()))
def test_classifier_known_images(fname, label):
    c = TFLiteClassifier(FIX / "synth-smoke")
    ids = [x for x in c.classes if x.split("_")[0] == label.split("_")[0]]
    assert c.predict(Image.open(FIX / "images" / fname), ids)[0].disease_id == label


def test_corrupted_model_is_rejected(tmp_path):
    d = tmp_path / "m"
    shutil.copytree(FIX / "synth-smoke", d)
    with open(d / "model_fp16.tflite", "r+b") as f:
        f.seek(5000); f.write(b"\x00" * 64)
    with pytest.raises(ModelLoadError, match="checksum"):
        TFLiteClassifier(d)


# ---------- registration + end-to-end predict ----------

def test_register_refuses_to_activate_failing_model(models_dir, restore_demo):
    src = copy_model(models_dir, "smoke-refuse")
    with pytest.raises(SystemExit, match="SRS targets"):
        register(src, activate=True)


def test_register_activate_and_predict(client, login, models_dir, restore_demo):
    register(copy_model(models_dir, "smoke-live"), activate=True, force_failing=True)
    h = login()
    for fname, label in LABELS.items():
        crop = label.split("_")[0]
        r = client.post("/api/predict", headers=h, data={"crop_id": crop},
                        files={"image": (fname, (FIX / "images" / fname).read_bytes(), "image/jpeg")})
        assert r.status_code == 201, r.text
        s = r.json()
        assert s["model_version"] == "smoke-live"
        assert s["is_demo"] is True                 # metadata marks the synthetic model as demo
        assert s["predictions"][0]["disease_id"] == label
        assert all(p["disease_id"].startswith(crop + "_") for p in s["predictions"])
        if s["status"] == "completed":
            assert s["top_disease_id"] == label
    info = client.get("/api/model", headers=h).json()
    assert info["name"] == "smoke-live" and info["confidence_threshold"] == 0.8


def test_duplicate_name_rejected(models_dir):
    register(copy_model(models_dir, "smoke-dup"), force_failing=True)
    with pytest.raises(SystemExit, match="already"):
        register(models_dir / "smoke-dup")


def test_missing_model_file_gives_503(client, login, models_dir, restore_demo):
    register(copy_model(models_dir, "smoke-gone"), activate=True, force_failing=True)
    (models_dir / "smoke-gone" / "model_fp16.tflite").unlink()
    clf_mod.clear_cache()
    r = client.post("/api/predict", headers=login(), data={"crop_id": "tomato"},
                    files={"image": ("x.jpg", (FIX / "images" / "tomato_early_blight.jpg").read_bytes(), "image/jpeg")})
    assert r.status_code == 503 and r.json()["error"]["code"] == "MODEL_UNAVAILABLE"


# ---------- admin ----------

def test_admin_endpoints(client, login, models_dir, restore_demo):
    register(copy_model(models_dir, "smoke-admin"), force_failing=True)
    user = login()
    assert client.get("/api/admin/models", headers=user).status_code == 403
    assert client.post("/api/admin/models/smoke-admin/activate", headers=user).status_code == 403

    admin = login("Admin")
    make_admin(client, admin)
    names = [m["name"] for m in client.get("/api/admin/models", headers=admin).json()]
    assert "smoke-admin" in names and "demo-mock-0" in names
    assert client.post("/api/admin/models/nope/activate", headers=admin).status_code == 404

    assert client.post("/api/admin/models/smoke-admin/activate", headers=admin).json()["active"] == "smoke-admin"
    assert client.get("/api/model", headers=admin).json()["name"] == "smoke-admin"
    # rollback
    assert client.post("/api/admin/models/demo-mock-0/activate", headers=admin).status_code == 200
    assert client.get("/api/model", headers=admin).json()["name"] == "demo-mock-0"

    # a broken model cannot be activated
    (models_dir / "smoke-admin" / "model_fp16.tflite").write_bytes(b"broken")
    clf_mod.clear_cache()
    r = client.post("/api/admin/models/smoke-admin/activate", headers=admin)
    assert r.status_code == 422 and r.json()["error"]["code"] == "MODEL_LOAD_FAILED"
    assert client.get("/api/model", headers=admin).json()["name"] == "demo-mock-0"


# ---------- Phase 9: on-device model download ----------

def test_ondevice_manifest_and_file(client, login, models_dir, restore_demo):
    h = login()
    assert client.get("/api/model/ondevice", headers=h).status_code == 404       # demo classifier: nothing to download
    register(copy_model(models_dir, "smoke-ondevice"), activate=True, force_failing=True)
    m = client.get("/api/model/ondevice", headers=h).json()
    assert m["name"] == "smoke-ondevice" and m["bytes"] > 100_000 and len(m["sha256"]) == 64
    assert m["metadata"]["input"]["stored_short_side"] == 256 and len(m["metadata"]["classes"]) == 21
    assert m["metadata"]["confidence_threshold"] == 0.8 and m["model_path"].endswith("/model_fp16.tflite")
    r = client.get(m["model_path"], headers=h)
    assert r.status_code == 200 and len(r.content) == m["bytes"] and "immutable" in r.headers["cache-control"]
    import hashlib
    assert hashlib.sha256(r.content).hexdigest() == m["sha256"]
    # only the active model is served, and only to signed-in users
    assert client.get("/api/model/ondevice/synth-smoke/model_fp16.tflite", headers=h).status_code == 404
    assert client.get(m["model_path"]).status_code == 401
