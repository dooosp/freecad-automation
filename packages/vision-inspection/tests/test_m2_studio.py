"""Synthetic tests for the isolated, camera-specific Studio advisory."""

import io
from pathlib import Path
from uuid import uuid4

import numpy as np
import pytest
from fastapi.testclient import TestClient
from PIL import Image
from test_cad_job_transfer import source
from test_m2_transfer import synthetic

from manufacturing_vision_studio.api import create_app
from manufacturing_vision_studio.canonical import sha256_bytes
from manufacturing_vision_studio.config import Settings
from manufacturing_vision_studio.errors import UnsafeInputError
from manufacturing_vision_studio.experimental import m2_studio as studio
from manufacturing_vision_studio.experimental.m2_body import Entry, fit
from manufacturing_vision_studio.experimental.m2_transfer import Models


def photo():
    gray = np.full((1280, 1024), 242, np.uint8)
    gray[320:850, 300:724] = synthetic()
    return np.repeat(gray[:, :, None], 3, axis=2)


def model(size):
    return fit(
        [Entry(str(i), bool(i % 2), np.full(size, i % 2, np.float32), True) for i in range(100)]
    )


def save_model(folder: Path):
    payload = studio._serialize(Models(model(128), model(292), 0.6, 89 / 160))
    digest = sha256_bytes(payload)
    (folder / studio.MODEL_FILE).write_bytes(digest.encode() + b"\n" + payload)
    return digest


def test_preparation_requires_exact_original_train_set_and_preserves_old_model(
    tmp_path, monkeypatch
):
    phases = []

    def swapped(body, training, workers):
        phases.append(training)
        return iter([])

    monkeypatch.setattr(studio.m2, "_frames", swapped)
    previous = save_model(tmp_path)
    with pytest.raises(ValueError, match="pixels"):
        studio.prepare(tmp_path, tmp_path, 1)
    assert phases == [True]
    assert studio.load(tmp_path)[1] == previous


def test_m2_cache_roundtrip_and_tamper_after_load(tmp_path):
    digest = save_model(tmp_path)
    models, actual = studio.load(tmp_path)
    assert actual == digest
    result = studio.compare(photo(), models)
    assert result["v26_cutoff"] == 96 and result["v27_cutoff"] == 89
    assert result["v26_votes"] is not None and result["v27_votes"] is not None
    assert studio.compare(np.zeros_like(photo()), models)["route"] == "needs_review"
    with pytest.raises(UnsafeInputError):
        studio.compare(photo()[:-1], models)
    path = tmp_path / studio.MODEL_FILE
    path.write_bytes(path.read_bytes()[:-1])
    with pytest.raises(UnsafeInputError, match="Prepare"):
        studio.load(tmp_path)
    path.rename(tmp_path / "other")
    path.symlink_to(tmp_path / "other")
    with pytest.raises(UnsafeInputError, match="Prepare"):
        studio.load(tmp_path)


@pytest.mark.parametrize(
    ("old", "new", "route", "fallback"),
    [
        (np.nan, 160, "needs_review", False),
        (97, 89, "second_look", False),
        (96, 89, "no_alert", False),
        (40, 90, "alert", False),
        (97, np.nan, "alert", True),
        (96, np.nan, "no_alert", True),
    ],
)
def test_m2_uses_paired_decisions_and_review_rule(monkeypatch, old, new, route, fallback):
    votes = iter([old, new])
    monkeypatch.setattr(studio.m2, "votes", lambda *_: np.array([next(votes) / 160]))
    result = studio.compare(photo(), Models(None, None, 0.6, 89 / 160))
    assert result["route"] == route
    assert result["fallback"] is fallback


def test_preview_binds_case_and_upload_without_writing_analysis_or_disposition(tmp_path):
    client = TestClient(create_app(Settings(data_dir=tmp_path)))
    identity = {"part_id": "M2-test", "cad_revision": "R1"}
    case_id = client.post("/api/cases", json=identity).json()["case"]["case_id"]
    path = f"/api/cases/{case_id}"
    buf = io.BytesIO()
    Image.fromarray(photo()).save(buf, format="PNG")
    upload = client.post(
        f"{path}/images",
        headers={"If-Match": "1"},
        files={"file": ("example.png", buf.getvalue(), "image/png")},
    )
    assert upload.status_code == 201
    snapshot = upload.json()
    image = snapshot["images"][0]
    request = {**identity, "image_id": image["image_id"], "image_sha256": image["sha256"]}

    def compare(revision="2", **extra):
        return client.post(
            f"{path}/m2-compare", headers={"If-Match": revision}, json={**request, **extra}
        )

    assert compare().json()["error"]["code"] == "M2_MODEL_UNAVAILABLE"
    digest = save_model(tmp_path)
    assert compare("1").status_code == 409
    assert compare(cad_revision="R2").status_code == 404
    assert compare(part_id="other").status_code == 404
    assert compare(image_id="missing-image").status_code == 404
    assert compare(image_sha256="0" * 64).json()["error"]["code"] == "HASH_MISMATCH"
    assert compare(model_path="/tmp/other").status_code == 422
    result = compare().json()
    assert result == compare().json()
    assert result["configuration_sha256"] == digest
    assert result["pixel_sha256"] == sha256_bytes(photo().tobytes())
    assert result["protocol"] == studio.PROTOCOL
    assert result["physical_evidence"] is False and result["requires_human_disposition"] is True
    assert all(result[k] == v for k, v in request.items())
    assert result["case_id"] == case_id and result["case_revision"] == 2
    assert snapshot == client.get(path).json()
    assert snapshot["analyses"] == snapshot["dispositions"] == []


def test_bound_cad_case_rejects_camera_comparison(tmp_path):
    app = create_app(Settings(data_dir=tmp_path))
    detail = app.state.registry.create_cad_case(source(), request_id=str(uuid4()), locale="ko")
    case, image = detail["case"], detail["images"][-1]
    response = TestClient(app).post(
        f"/api/cases/{case['case_id']}/m2-compare",
        headers={"If-Match": str(case["case_revision"])},
        json={
            **case["part_identity"],
            "image_id": image["image_id"],
            "image_sha256": image["sha256"],
        },
    )
    assert response.status_code == 422
    assert "CAD reference" in response.json()["error"]["message"]
