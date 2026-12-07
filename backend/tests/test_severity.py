"""Phase 6: severity from the segmentation model (fixtures/synth-unet: trained on SYNTHETIC images only)."""
import json
import shutil
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from app.database.db import service_tx
from app.inference import classifier as clf_mod
from app.inference.register_model import activate_model, deactivate_kind, register
from app.inference.segmenter import TFLiteSegmenter, band_for, overlay_jpeg

FIX = Path(__file__).parent / "fixtures"
SEG_TRUTH = json.loads((FIX / "seg_images" / "truth.json").read_text())


@pytest.fixture(scope="module")
def models_dir(tmp_path_factory, database):
    from app.config import get_settings
    d = tmp_path_factory.mktemp("models_sev")
    s = get_settings()
    old, s.models_dir = s.models_dir, d
    clf_mod.clear_cache()
    yield d
    s.models_dir = old
    clf_mod.clear_cache()


@pytest.fixture
def restore():
    yield
    with service_tx() as c:
        activate_model(c, "demo-mock-0")
        deactivate_kind(c, "segmenter")


def copy_as(src: str, dst_root: Path, name: str) -> Path:
    d = dst_root / f"src_{name}"
    shutil.copytree(FIX / src, d)
    meta = json.loads((d / "metadata.json").read_text())
    meta["name"] = name
    (d / "metadata.json").write_text(json.dumps(meta))
    return d


# ---------- unit ----------

def test_bands_generic_and_disease_specific():
    assert band_for(None, None) == (None, True)
    assert band_for(3.0, None) == ("low", True)
    assert band_for(5.0, None) == ("low", True)
    assert band_for(12.0, None) == ("moderate", True)
    assert band_for(60.0, None) == ("high", True)
    validated = [{"band": "low", "max_pct": 2}, {"band": "moderate", "max_pct": 10}, {"band": "high", "max_pct": 100}]
    assert band_for(5.0, validated) == ("moderate", False)


@pytest.mark.parametrize("fname,true_pct", sorted(SEG_TRUTH.items()))
def test_segmenter_on_known_images(fname, true_pct):
    seg = TFLiteSegmenter(FIX / "synth-unet")
    r = seg.segment(Image.open(FIX / "seg_images" / fname))
    assert r.pct is not None
    assert abs(r.pct - true_pct) <= 8, f"predicted {r.pct}% vs true {true_pct}%"


def test_no_leaf_means_no_severity():
    seg = TFLiteSegmenter(FIX / "synth-unet")
    r = seg.segment(Image.new("RGB", (600, 600), (120, 95, 70)))      # bare soil
    assert r.pct is None                                               # no healthy leaf in view → no percentage


def test_overlay_is_a_square_jpeg():
    seg = TFLiteSegmenter(FIX / "synth-unet")
    img = Image.open(FIX / "seg_images" / sorted(SEG_TRUTH)[0])
    jpg = overlay_jpeg(img, seg.segment(img).mask)
    from io import BytesIO
    o = Image.open(BytesIO(jpg))
    assert o.format == "JPEG" and o.size == (512, 512)
    red = (np.asarray(o)[..., 0] > 180) & (np.asarray(o)[..., 1] < 90)
    assert red.mean() > 0.005                                          # lesions are tinted


def test_segmenter_rejects_classifier_metadata():
    from app.inference.tflite_classifier import ModelLoadError
    with pytest.raises(ModelLoadError, match="segmenter"):
        TFLiteSegmenter(FIX / "synth-smoke")


# ---------- end to end ----------

def scan(client, h, fname, crop):
    path = FIX / "images" / fname
    r = client.post("/api/predict", headers=h, data={"crop_id": crop}, files={"image": (fname, path.read_bytes(), "image/jpeg")})
    assert r.status_code == 201, r.text
    return r.json()


def test_predict_adds_severity(client, login, models_dir, restore):
    register(copy_as("synth-smoke", models_dir, "clf-sev"), activate=True, force_failing=True)
    register(copy_as("synth-unet", models_dir, "unet-sev"), activate=True, force_failing=True)
    h = login()
    s = scan(client, h, "rice_blast.jpg", "rice")                 # confidently named in Phase 5 tests
    assert s["status"] == "completed" and s["top_disease_id"] == "rice_blast"
    assert s["severity_model"] == "unet-sev" and s["severity_is_demo"] is True
    if s["severity_pct"] is not None:
        assert 0 <= s["severity_pct"] <= 100
        assert s["severity_band"] in ("low", "moderate", "high") and s["severity_provisional"] is True
        o = client.get(s["overlay"].replace("http://testserver", ""))
        assert o.status_code == 200 and o.headers["content-type"] == "image/jpeg"
    info = client.get("/api/model", headers=h).json()
    assert info["name"] == "clf-sev" and info["severity_model"]["name"] == "unet-sev"


def test_uncertain_scan_has_no_severity(client, login, models_dir, restore):
    register(copy_as("synth-smoke", models_dir, "clf-unc"), activate=True, force_failing=True)
    register(copy_as("synth-unet", models_dir, "unet-unc"), activate=True, force_failing=True)
    with service_tx() as c:                                         # force "Not sure" for every scan
        c.execute("update model_versions set confidence_threshold = 0.999 where name = 'clf-unc'")
    s = scan(client, login(), "rice_blast.jpg", "rice")
    assert s["status"] == "uncertain"
    assert s["severity_pct"] is None and s["severity_model"] is None and s["overlay"] is None


def test_broken_segmenter_does_not_break_the_scan(client, login, models_dir, restore):
    register(copy_as("synth-smoke", models_dir, "clf-brk"), activate=True, force_failing=True)
    register(copy_as("synth-unet", models_dir, "unet-brk"), activate=True, force_failing=True)
    (models_dir / "unet-brk" / "model_fp16.tflite").unlink()
    clf_mod.clear_cache()
    s = scan(client, login(), "rice_blast.jpg", "rice")
    assert s["status"] == "completed" and s["severity_model"] is None


def test_activating_a_segmenter_keeps_the_classifier(client, login, models_dir, restore):
    register(copy_as("synth-smoke", models_dir, "clf-keep"), activate=True, force_failing=True)
    register(copy_as("synth-unet", models_dir, "unet-keep"), force_failing=True)
    admin = login("Admin")
    uid = client.get("/api/me", headers=admin).json()["id"]
    with service_tx() as c:
        c.execute("update users set is_admin = true where id = %s", (uid,))
    r = client.post("/api/admin/models/unet-keep/activate", headers=admin)
    assert r.json() == {"active": "unet-keep", "kind": "segmenter"}
    info = client.get("/api/model", headers=admin).json()
    assert info["name"] == "clf-keep" and info["severity_model"]["name"] == "unet-keep"
    assert client.post("/api/admin/models/severity/deactivate", headers=admin).status_code == 200
    assert client.get("/api/model", headers=admin).json()["severity_model"] is None
    kinds = {m["name"]: m["kind"] for m in client.get("/api/admin/models", headers=admin).json()}
    assert kinds["unet-keep"] == "segmenter" and kinds["clf-keep"] == "classifier"


def test_one_active_model_per_kind_enforced_in_db(models_dir, restore):
    register(copy_as("synth-unet", models_dir, "unet-a"), activate=True, force_failing=True)
    register(copy_as("synth-unet", models_dir, "unet-b"), activate=True, force_failing=True)
    with service_tx() as c:
        active = c.execute("select name, kind from model_versions where is_active order by kind").fetchall()
    assert [a["kind"] for a in active] == ["classifier", "segmenter"]
    assert [a["name"] for a in active if a["kind"] == "segmenter"] == ["unet-b"]
