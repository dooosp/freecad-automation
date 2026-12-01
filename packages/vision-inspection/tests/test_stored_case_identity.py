"""Stored case documents must agree with their relational identities before disclosure."""

from __future__ import annotations

import json
import shutil
import sqlite3
from contextlib import closing
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from test_cad_job_transfer import source as cad_source

from manufacturing_vision_studio.api import create_app
from manufacturing_vision_studio.canonical import canonical_json_bytes, sha256_bytes
from manufacturing_vision_studio.config import Settings
from manufacturing_vision_studio.demo import DEMO_CASE_ID, seed_demo
from manufacturing_vision_studio.evidence import EvidenceService
from manufacturing_vision_studio.migrate_data import MigrationError, migrate_data
from manufacturing_vision_studio.registry import CaseRegistry


@pytest.fixture(scope="module")
def demo_store(tmp_path_factory: pytest.TempPathFactory) -> Path:
    root = tmp_path_factory.mktemp("case-records")
    seed_demo(CaseRegistry(Settings(root)))
    return root


def assert_hidden_and_unpublished(root: Path, case: str, part: str, revision: str) -> None:
    client = TestClient(create_app(Settings(root)))
    scoped = f"/api/v1/parts/{part}/revisions/{revision}/cases"
    for path in (f"/api/cases/{case}", f"{scoped}/{case}", scoped):
        response = client.get(path)
        assert response.status_code == 422, (path, response.status_code)
        assert set(response.json()) == {"error"}
    destination = root.parent / "new"
    with pytest.raises(MigrationError):
        migrate_data(root, destination)
    assert not destination.exists()


@pytest.mark.parametrize(
    "table,key,value",
    [
        ("cases", "cad_revision", "OTHER"),
        ("cases", "part_id", "OTHER-PART"),
        ("analyses", "part_identity", None),
        ("analyses", "analysis_id", "other-analysis"),
        ("analyses", "case_revision", 99),
        ("dispositions", "disposition_revision", 42),
        ("dispositions", "disposition_id", "other-decision"),
        ("dispositions", "part_identity", {"cad_revision": "rev-A"}),
    ],
)
def test_regular_case_record_disagreement_is_never_returned_or_migrated(
    tmp_path: Path, demo_store: Path, table: str, key: str, value: object
) -> None:
    data = tmp_path / "source"
    shutil.copytree(demo_store, data)
    with closing(sqlite3.connect(data / "cases.sqlite3")) as db:
        if table == "cases":
            db.execute(f"UPDATE cases SET {key}=?", (value,))
        else:
            identifier, raw = db.execute(f"SELECT id,document_json FROM {table} LIMIT 1").fetchone()
            document = json.loads(raw)
            if value is None:
                del document[key]
            else:
                document[key] = value
            changed = canonical_json_bytes(document)
            db.execute(
                f"UPDATE {table} SET document_json=?,document_sha256=? WHERE id=?",
                (changed, sha256_bytes(changed), identifier),
            )
        db.commit()
        part, revision = db.execute("SELECT part_id,cad_revision FROM cases").fetchone()
    assert_hidden_and_unpublished(data, DEMO_CASE_ID, part, revision)


def test_evaluation_snapshot_binds_its_embedded_report_and_run_identifiers(tmp_path: Path) -> None:
    data = tmp_path / "source"
    registry = CaseRegistry(Settings(data))
    release = Path(__file__).resolve().parents[1] / "docs/releases/v0.1.0/evidence-bundle.zip"
    original = EvidenceService(registry).import_bundle(release)
    with closing(sqlite3.connect(data / "cases.sqlite3")) as db:
        raw = db.execute("SELECT document_json FROM imported_evaluation_snapshots").fetchone()[0]
        doc = json.loads(raw)
        assert "part_identity" not in doc and "case_revision" not in doc
        doc["evaluation_run_id"] = "run-other-1"
        changed = canonical_json_bytes(doc)
        db.execute(
            "UPDATE imported_evaluation_snapshots SET document_json=?,document_sha256=?",
            (changed, sha256_bytes(changed)),
        )
        db.commit()
    assert_hidden_and_unpublished(data, original.case_id, original.part_id, original.cad_revision)


def test_pending_cad_case_binds_design_before_analysis_exists(tmp_path: Path) -> None:
    data = tmp_path / "source"
    registry = CaseRegistry(Settings(data))
    case = registry.create_cad_case(cad_source(), request_id="case-test", locale="ko")
    assert not case["analyses"]
    with closing(sqlite3.connect(data / "cases.sqlite3")) as db:
        db.execute("UPDATE cases SET cad_revision='OTHER'")
        db.commit()
    assert_hidden_and_unpublished(data, case["case"]["case_id"], "quality_pass_bracket", "OTHER")
