import base64
import copy
import hashlib
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from test_evidence_bundles import read_archive, reseal

from manufacturing_vision_studio.api import create_app
from manufacturing_vision_studio.cad_binding import (
    MANIFEST,
    build_cad_reference,
    validate_cad_binding,
)
from manufacturing_vision_studio.canonical import canonical_json_bytes
from manufacturing_vision_studio.config import Settings
from manufacturing_vision_studio.errors import ConflictError, EvidenceError
from manufacturing_vision_studio.evidence import EvidenceService
from manufacturing_vision_studio.images import ImageIngestor
from manufacturing_vision_studio.registry import CaseRegistry

PACKAGE = Path(__file__).resolve().parents[1]
PROFILE = json.loads(
    (PACKAGE / "src/manufacturing_vision_studio/cad_fixture/profile.json").read_bytes()
)


def source(revision="A", *, job_id="bracket-job-A", config=None, finished="2026-12-01T00:00:00Z"):
    document = copy.deepcopy(PROFILE["recipe"]) if config is None else config
    config_bytes = canonical_json_bytes({**document, "product": {"revision": revision}})
    config_sha = hashlib.sha256(config_bytes).hexdigest()
    upstream = canonical_json_bytes(
        {
            "manifest_type": "fcad.artifact-manifest",
            "schema_version": "1.0",
            "status": "succeeded",
            "app_version": "1.0.0",
            "request_id": job_id,
            "timestamps": {"finished_at": finished},
            "artifacts": [
                {
                    "type": "config.input",
                    "sha256": config_sha,
                    "size_bytes": len(config_bytes),
                    "exists": True,
                }
            ],
        }
    )
    return {
        "job_id": job_id,
        "part_id": PROFILE["part_id"],
        "cad_revision": revision,
        "config_filename": "config.json",
        "config_sha256": config_sha,
        "source_manifest_sha256": hashlib.sha256(upstream).hexdigest(),
        "config_base64": base64.b64encode(config_bytes).decode(),
        "source_manifest_base64": base64.b64encode(upstream).decode(),
    }


def test_user_request_authentication_idempotency_and_revision_history(tmp_path, monkeypatch):
    monkeypatch.setenv("MVS_STUDIO_BRIDGE_TOKEN", "bridge-test-only")
    app = create_app(Settings(data_dir=tmp_path))
    client = TestClient(app)
    headers = {"X-Studio-Bridge-Token": "bridge-test-only"}
    route = "/api/internal/cad-cases"
    body = {**source(), "request_id": str(uuid4()), "locale": "ko"}
    assert client.post(route, json=body).status_code == 404
    assert (
        client.post(route, json={**body, "source_root": "/tmp"}, headers=headers).status_code == 422
    )

    def create(body):
        response = client.post(route, json=body, headers=headers)
        assert response.status_code == 201, response.text
        return response.json()

    with ThreadPoolExecutor(2) as pool:
        first, replay = pool.map(create, [body, body])
    assert first == replay
    assert len(first["images"]) == 3 and first["analyses"] == first["dispositions"] == []
    assert first["case"]["feature_ids"] == ["hole_left", "hole_right"]
    assert first["cad_reference"]["source_manifest_sha256"] == body["source_manifest_sha256"]
    assert (
        first["cad_reference"]["origin"] == "tracked_job"
        and not first["cad_reference"]["physical_evidence"]
    )
    a = "/api/v1/parts/quality_pass_bracket/revisions/A/cases"
    b = "/api/v1/parts/quality_pass_bracket/revisions/B/cases"
    second = create({**body, "request_id": str(uuid4())})
    other = create({**source("B", job_id="bracket-job-B"), "request_id": str(uuid4())})
    assert {r["case_id"] for r in client.get(a).json()["items"]} == {
        x["case"]["case_id"] for x in [first, second]
    }
    assert [r["case_id"] for r in client.get(b).json()["items"]] == [other["case"]["case_id"]]
    assert client.get(f"{b}/{first['case']['case_id']}").status_code == 404
    assert (
        client.post(
            route,
            json={**source("B", job_id="bracket-job-B"), "request_id": body["request_id"]},
            headers=headers,
        ).status_code
        == 409
    )
    assert (
        client.post(
            route,
            json={**source(finished="2026-12-01T01:00:00Z"), "request_id": str(uuid4())},
            headers=headers,
        ).status_code
        == 409
    )


def test_failed_creation_leaves_no_case_request_or_new_blobs(tmp_path, monkeypatch):
    registry = CaseRegistry(Settings(data_dir=tmp_path))
    request_id = str(uuid4())
    original = registry._insert_image

    def fail_on_scratch(*args, **kwargs):
        if kwargs["fixture_id"] == "cad-scratch":
            raise OSError("simulated failed write")
        return original(*args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(registry, "_insert_image", fail_on_scratch)
        with pytest.raises(OSError):
            registry.create_cad_case(source(), request_id=request_id, locale="en")
    assert registry.list_cases() == []
    assert not any(p.is_file() for p in (tmp_path / "blobs").rglob("*"))
    assert registry.create_cad_case(source(), request_id=request_id, locale="en")["images"]


def test_renamed_geometry_and_rehashed_reference_or_regions_are_rejected():
    altered = copy.deepcopy(PROFILE["recipe"])
    altered["shapes"][1]["position"][0] += 1
    with pytest.raises(EvidenceError, match="No confirmed CAD"):
        build_cad_reference(source(config=altered))
    with pytest.raises(EvidenceError, match="digest mismatch"):
        build_cad_reference({**source(), "config_sha256": "0" * 64})
    with pytest.raises(EvidenceError, match="design revision"):
        build_cad_reference({**source(), "cad_revision": "B"})
    _, payloads = build_cad_reference(source())
    for name in ["reference.png", "feature-map.json"]:
        modified = dict(payloads)
        modified[name] += b" "
        manifest = json.loads(modified.pop(MANIFEST))
        row = next(row for row in manifest["artifacts"] if row["relative_path"] == name)
        row.update(sha256=hashlib.sha256(modified[name]).hexdigest(), byte_size=len(modified[name]))
        with pytest.raises(EvidenceError, match="qualified geometry"):
            validate_cad_binding(canonical_json_bytes(manifest), modified)


def test_cad_regions_analysis_and_zip_restore_without_original_store(tmp_path):
    registry = CaseRegistry(Settings(data_dir=tmp_path / "studio"))
    detail = registry.create_cad_case(source(), request_id=str(uuid4()), locale="en")
    case = detail["case"]
    case_id = case["case_id"]
    # A file uploaded separately cannot inherit the camera/view registration of a synthetic input.
    scratch = next(d for d in detail["images"] if d["source"].get("fixture_id") == "cad-scratch")
    image, _ = registry.get_image_bytes(scratch["image_id"])
    upload = ImageIngestor().ingest_bytes(image, filename="unconfirmed-view.png")
    unknown = registry.add_inspection(case_id, upload, expected_case_revision=case["case_revision"])
    results = registry.analyze_case(case_id, expected_case_revision=case["case_revision"] + 1)
    expected = {d["input_binding"]["inspection_image_id"]: d for d in results}
    assert len(expected) == 3
    assert {d["pipeline"]["pipeline_version"] for d in results} == {"1.1.0"}
    assert {d["configuration_sha256"] for d in results} == {
        case["analysis_configuration"]["configuration_sha256"]
    }
    assert {d["completed_output"]["automated_classification"] for d in results} == {
        "anomaly",
        "normal",
    }
    assert {
        f["feature_id"]
        for f in expected[scratch["image_id"]]["completed_output"]["feature_findings"]
    } == {"hole_right", None}
    assert {
        f["feature_id"]
        for f in expected[unknown["image_id"]]["completed_output"]["feature_findings"]
    } == {None}
    for result in results:
        rev = registry.get_case_document(case_id)["case_revision"]
        registry.add_disposition(
            case_id,
            analysis_id=result["analysis_id"],
            decision="needs_review",
            reviewer_id="qa",
            rationale="Checked the synthetic view.",
            reason_codes=["visual_confirmation"],
            expected_case_revision=rev,
        )
    before = registry.get_case_detail(case_id)
    archive = EvidenceService(registry).export_case(
        case_id, expected_case_revision=before["case"]["case_revision"]
    )
    archive_bytes = archive.path.read_bytes()
    clean = CaseRegistry(Settings(data_dir=tmp_path / "clean"))
    evidence = EvidenceService(clean)
    assert evidence.verify_bundle(archive_bytes).valid
    altered = read_archive(archive_bytes)
    evaluation = json.loads(altered["records/evaluation-report.json"])
    runs = evaluation["reproducibility"]["run_result_sha256s"]
    evaluation["reproducibility"]["run_result_sha256s"] = ["0" * 64] * len(runs)
    altered["records/evaluation-report.json"] = canonical_json_bytes(evaluation)
    with pytest.raises(EvidenceError, match="evidence artifacts"):
        evidence.verify_bundle(reseal(altered))
    altered = read_archive(archive_bytes)
    path = next(p for p in altered if p.startswith("records/dispositions/"))
    disposition = json.loads(altered[path])
    selected = disposition["analysis_binding"]
    other = next(
        img
        for img in before["images"]
        if img["role"] == "inspection" and img["image_id"] != selected["inspection_image_id"]
    )
    selected.update(inspection_image_id=other["image_id"], inspection_image_sha256=other["sha256"])
    altered[path] = canonical_json_bytes(disposition)
    with pytest.raises(EvidenceError, match="different inspection image"):
        evidence.verify_bundle(reseal(altered))
    assert evidence.import_bundle(archive_bytes).case_id == case_id
    after = clean.get_case_detail(case_id)
    for k in ["case", "analyses", "dispositions"]:
        assert before[k] == after[k]
    assert after["cad_reference"]["origin"] == "verified_bundle_copy"
    assert archive.manifest["schema_version"] == "1.1.0"
    assert (
        evidence.export_case(
            case_id, expected_case_revision=after["case"]["case_revision"]
        ).path.read_bytes()
        == archive_bytes
    )
    with pytest.raises(ConflictError):
        evidence.import_bundle(archive_bytes)
