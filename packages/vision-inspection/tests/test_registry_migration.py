"""A migrated registry retains historical bytes and identities in an isolated directory."""

from __future__ import annotations

import hashlib
import json
import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

from manufacturing_vision_studio import migrate_data as migration
from manufacturing_vision_studio.config import Settings
from manufacturing_vision_studio.demo import DEMO_CASE_ID, seed_demo
from manufacturing_vision_studio.evidence import EvidenceService
from manufacturing_vision_studio.migrate_data import MigrationError, migrate_data
from manufacturing_vision_studio.registry import CaseRegistry


def tree_bytes(root: Path) -> dict[str, str]:
    return {
        path.relative_to(root).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in root.rglob("*")
        if path.is_file()
    }


def test_populated_registry_retains_case_history_exports_and_unreferenced_files(
    tmp_path: Path,
) -> None:
    source = tmp_path / "source"
    destination = tmp_path / "destination"
    registry = CaseRegistry(Settings(source))
    detail = seed_demo(registry)
    archive = EvidenceService(registry).export_case(
        DEMO_CASE_ID, expected_case_revision=detail["case"]["case_revision"]
    )
    legacy = Path(__file__).resolve().parents[1] / "docs/releases/v0.1.0/evidence-bundle.zip"
    (source / "exports" / "old.zip").write_bytes(legacy.read_bytes())
    orphan = source / "blobs" / "loose historical data"
    orphan.write_bytes(b"retained")
    (source / "e1-evaluation").mkdir()
    (source / "e1-evaluation" / "historical.json").write_bytes(b'{"verdict":"HOLD"}')
    before = tree_bytes(source)

    report = migrate_data(source, destination)

    assert before == tree_bytes(source)
    assert report["counts"]["cases"] == 1
    assert report["counts"]["images"] == 3
    assert report["counts"]["analyses"] == report["counts"]["dispositions"] == 2
    assert report["verified_blob_references"] == 10
    assert report["unreferenced_blob_files"] == 1
    assert report["verified_exports"] == 2
    copied = tree_bytes(destination)
    for name, digest in before.items():
        if not name.startswith("cases.sqlite3"):
            assert copied[name] == digest
    restored = CaseRegistry(Settings(destination))
    assert restored.get_case_detail(DEMO_CASE_ID) == detail
    assert (
        EvidenceService(restored)
        .verify_bundle(destination / "exports" / archive.path.name)
        .bundle_sha256
        == archive.bundle_sha256
    )


def test_committed_uncheckpointed_wal_is_included_without_touching_source(tmp_path: Path) -> None:
    source = tmp_path / "source"
    destination = tmp_path / "destination"
    registry = CaseRegistry(Settings(source))
    with closing(sqlite3.connect(registry.settings.database_path)) as writer:
        writer.execute("BEGIN")
        assert writer.execute("SELECT COUNT(*) FROM cases").fetchone() == (0,)
        registry.create_case(part_id="P", cad_revision="A", case_id="first")
        assert (source / "cases.sqlite3-wal").stat().st_size > 0
        before = tree_bytes(source)
        assert migrate_data(source, destination)["counts"]["cases"] == 1
        assert tree_bytes(source) == before
    assert CaseRegistry(Settings(destination)).get_case_document("first")["case_id"] == "first"


@pytest.mark.parametrize(
    "failure",
    ["blob", "size", "document", "export", "symlink", "unsafe", "foreign_key", "binding"],
)
def test_invalid_evidence_fails_without_publishing(tmp_path: Path, failure: str) -> None:
    source = tmp_path / "source"
    destination = tmp_path / "new"
    registry = CaseRegistry(Settings(source))
    seed_demo(registry)
    with closing(sqlite3.connect(registry.settings.database_path)) as db:
        if failure == "blob":
            path = db.execute("SELECT original_relpath FROM images LIMIT 1").fetchone()[0]
            (source / "blobs" / path).unlink()
        elif failure == "size":
            db.execute("UPDATE images SET original_size=original_size+1")
        elif failure == "document":
            db.execute("UPDATE dispositions SET document_json=x'7b7d'")
        elif failure == "export":
            (source / "exports" / "history.zip").write_bytes(b"corrupt")
        elif failure == "symlink":
            (source / "linked").symlink_to(tmp_path)
        elif failure == "foreign_key":
            db.execute(
                "UPDATE dispositions SET analysis_id='missing-analysis' "
                "WHERE id=(SELECT id FROM dispositions LIMIT 1)"
            )
        elif failure == "binding":
            identifier, payload = db.execute(
                "SELECT id, document_json FROM dispositions"
            ).fetchone()
            document = json.loads(payload)
            document["analysis_binding"]["analysis_result_sha256"] = "0" * 64
            changed = json.dumps(document, sort_keys=True, separators=(",", ":")).encode()
            db.execute(
                "UPDATE dispositions SET document_json=?, document_sha256=? WHERE id=?",
                (changed, hashlib.sha256(changed).hexdigest(), identifier),
            )
        else:
            db.execute("UPDATE images SET original_relpath='../cases.sqlite3'")
        db.commit()
    with pytest.raises(MigrationError):
        migrate_data(source, destination)
    assert not destination.exists()
    assert set(tmp_path.iterdir()) == {source}


def test_existing_or_overlapping_target_is_never_replaced(tmp_path: Path) -> None:
    source = tmp_path / "source"
    CaseRegistry(Settings(source))
    existing = tmp_path / "existing"
    existing.mkdir()
    with pytest.raises(MigrationError):
        migrate_data(source, existing)
    with pytest.raises(MigrationError):
        migrate_data(source, source / "nested" / "new")
    assert not (source / "nested").exists()
    assert not list(existing.iterdir())


def test_corrupt_wal_cannot_silently_restore_an_older_database(tmp_path: Path) -> None:
    source = tmp_path / "source"
    CaseRegistry(Settings(source))
    wal = source / "cases.sqlite3-wal"
    wal.write_bytes(b"incomplete WAL")
    before = tree_bytes(source)
    with pytest.raises(MigrationError):
        migrate_data(source, tmp_path / "destination")
    assert tree_bytes(source) == before
    assert set(tmp_path.iterdir()) == {source}


def test_source_change_or_target_race_prevents_publication(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = tmp_path / "source"
    destination = tmp_path / "destination"
    CaseRegistry(Settings(source))
    scan = migration._scan
    attempts = 0

    def changing_scan(path: Path) -> dict[str, migration._Stamp]:
        nonlocal attempts
        attempts += 1
        if attempts == 2:
            (path / "late-file").write_bytes(b"another writer")
        return scan(path)

    monkeypatch.setattr(migration, "_scan", changing_scan)
    with pytest.raises(MigrationError, match="Source changed"):
        migrate_data(source, destination)
    assert not destination.exists()

    publish = migration._publish_new_directory
    competing_inode = 0

    def competing_publish(staged: Path, target: Path) -> None:
        nonlocal competing_inode
        target.mkdir()
        competing_inode = target.stat().st_ino
        publish(staged, target)

    monkeypatch.setattr(migration, "_publish_new_directory", competing_publish)
    with pytest.raises(MigrationError):
        migrate_data(source, destination)
    assert destination.stat().st_ino == competing_inode
    assert list(destination.iterdir()) == []
