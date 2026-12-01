"""Published PNG compatibility follows immutable release records through later reviews."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from test_evidence_bundles import read_archive, reseal

from manufacturing_vision_studio import registry as registry_module
from manufacturing_vision_studio.canonical import canonical_json_bytes, sha256_bytes
from manufacturing_vision_studio.config import Settings
from manufacturing_vision_studio.errors import MVSError
from manufacturing_vision_studio.evidence import EvidenceService
from manufacturing_vision_studio.images import ImageIngestor
from manufacturing_vision_studio.registry import CaseRegistry

RELEASE = Path(__file__).resolve().parents[1] / "docs/releases/v0.1.0/evidence-bundle.zip"


@pytest.fixture(scope="module")
def edited_history(tmp_path_factory: pytest.TempPathFactory) -> tuple[bytes, str]:
    registry = CaseRegistry(Settings(tmp_path_factory.mktemp("published-case")))
    source = EvidenceService(registry)
    initial = source.import_bundle(RELEASE)
    detail = registry.get_case_detail(initial.case_id)
    new_review = registry.add_disposition(
        initial.case_id,
        analysis_id=detail["analyses"][0]["analysis_id"],
        decision="needs_review",
        reviewer_id="migration-test",
        reason_codes=["insufficient_evidence"],
        rationale="Synthetic follow-up review.",
        expected_case_revision=initial.case_revision,
    )
    reviewed = source.export_case(
        initial.case_id, expected_case_revision=new_review["case_revision"]
    )
    assert reviewed.bundle_sha256 != initial.bundle_sha256
    # A new inspection of the same source bytes uses the current canonical encoder.
    previous = next(
        image for image in detail["images"] if image["source"].get("fixture_id") == "demo-nominal"
    )
    data, _ = registry.get_image_bytes(previous["image_id"])
    fresh = registry.add_inspection(
        initial.case_id,
        ImageIngestor().ingest_bytes(data, filename="second-inspection.png"),
        source_kind="synthetic_fixture",
        fixture_id="demo-nominal",
        expected_case_revision=new_review["case_revision"],
    )
    current = registry.get_case_document(initial.case_id)["case_revision"]
    analysis = registry.analyze_case(
        initial.case_id, image_id=fresh["image_id"], expected_case_revision=current
    )[0]
    decision = registry.add_disposition(
        initial.case_id,
        analysis_id=analysis["analysis_id"],
        decision="needs_review",
        reviewer_id="migration-test",
        reason_codes=["insufficient_evidence"],
        rationale="Additional synthetic image.",
        expected_case_revision=analysis["case_revision"],
    )
    result = source.export_case(initial.case_id, expected_case_revision=decision["case_revision"])
    return result.path.read_bytes(), fresh["image_id"]


def test_edited_and_extended_release_imports_and_reexports_identically(
    tmp_path: Path, edited_history: tuple[bytes, str]
) -> None:
    bundle, _ = edited_history
    registry = CaseRegistry(Settings(tmp_path))
    service = EvidenceService(registry)
    result = service.import_bundle(bundle)
    detail = registry.get_case_detail(result.case_id)
    assert (len(detail["images"]), len(detail["analyses"]), len(detail["dispositions"])) == (
        4,
        3,
        4,
    )
    exported = service.export_case(result.case_id, expected_case_revision=result.case_revision)
    assert exported.path.read_bytes() == bundle
    assert sha256_bytes(RELEASE.read_bytes()) == (
        "1d492d942aa061e16399f715255760b0a37a8b91eba85cb7b729626ff9e435e7"
    )


def test_reopened_release_records_keep_the_published_ingest_decoder(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    registry = CaseRegistry(Settings(tmp_path))
    service = EvidenceService(registry)
    imported = service.import_bundle(RELEASE)
    monkeypatch.setattr(registry_module, "pillow_version", "99.0.0")
    exported = service.export_case(imported.case_id, expected_case_revision=imported.case_revision)
    assert exported.path.read_bytes() == RELEASE.read_bytes()


@pytest.mark.parametrize("change", ["original_image", "original_decision", "new_image"])
def test_resealed_history_cannot_extend_legacy_encoding_to_other_records(
    tmp_path: Path, edited_history: tuple[bytes, str], change: str
) -> None:
    archive, modern_image = edited_history
    files = read_archive(archive)
    published = read_archive(RELEASE.read_bytes())
    if change == "new_image":
        path = f"records/images/{modern_image}.json"
        document = json.loads(files[path])
        assert document["canonical_image_sha256"] != document["sha256"]
        document["canonical_image_sha256"] = document["sha256"]
    elif change == "original_image":
        path = next(p for p in published if p.startswith("records/images/"))
        document = json.loads(files[path])
        document["decoder"]["decoder_version"] = "0.0.0"
    else:
        path = next(p for p in published if p.startswith("records/dispositions/"))
        document = json.loads(files[path])
        document["rationale"] = "Changed the sealed historical review."
    files[path] = canonical_json_bytes(document)
    changed = reseal(files)
    registry = CaseRegistry(Settings(tmp_path))
    service = EvidenceService(registry)
    for operation in (service.verify_bundle, service.import_bundle):
        with pytest.raises(MVSError, match="Canonical image binding") as exc:
            operation(changed)
        assert exc.value.code == "HASH_MISMATCH"
    assert registry.list_cases() == []
