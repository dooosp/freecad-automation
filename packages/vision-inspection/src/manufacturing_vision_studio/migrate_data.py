"""Copy a quiescent local Vision data directory into a new, verified registry."""

from __future__ import annotations

import argparse
import ctypes
import hashlib
import json
import os
import sqlite3
import stat
import sys
import tempfile
from contextlib import closing
from pathlib import Path
from typing import Any

from PIL import Image

from manufacturing_vision_studio.cad_binding import MANIFEST, PAYLOAD_NAMES
from manufacturing_vision_studio.config import Settings
from manufacturing_vision_studio.errors import MVSError
from manufacturing_vision_studio.evidence import EvidenceService
from manufacturing_vision_studio.images import ImageIngestor
from manufacturing_vision_studio.registry import CaseRegistry

_DATABASE = "cases.sqlite3"
_REQUIRED_TABLES = {"cases", "images", "analyses", "dispositions"}
_Stamp = tuple[int, int, int, int, int, int]
_Files = dict[str, tuple[str, int]]  # Relative path -> (SHA-256, byte length).


class MigrationError(Exception):
    """No verified copy could be published at the requested destination."""


def _stamp(info: os.stat_result) -> _Stamp:
    return (
        info.st_dev,
        info.st_ino,
        info.st_mode,
        info.st_size,
        info.st_mtime_ns,
        info.st_ctime_ns,
    )


def _scan(root: Path) -> dict[str, _Stamp]:
    entries = {}
    pending = [root]
    while pending:
        directory = pending.pop()
        for path in directory.iterdir():
            name = path.relative_to(root).as_posix()
            info = path.lstat()
            if not (stat.S_ISDIR(info.st_mode) or stat.S_ISREG(info.st_mode)):
                raise MigrationError(f"Source contains a link or special file: {name}")
            if name == _DATABASE + "-shm" and stat.S_ISREG(info.st_mode):
                continue  # SQLite regenerates its transient WAL index in the private copy.
            entries[name] = _stamp(info)
            if stat.S_ISDIR(info.st_mode):
                pending.append(path)
    return entries


def _copy_file(source: Path, target: Path, expected: _Stamp) -> tuple[str, int]:
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    digest = hashlib.sha256()
    with os.fdopen(os.open(source, flags), "rb") as reader:
        if _stamp(os.fstat(reader.fileno())) != expected:
            raise MigrationError("A source file changed before copying; pause writers and retry")
        with target.open("xb") as writer:
            while chunk := reader.read(1024 * 1024):
                writer.write(chunk)
                digest.update(chunk)
        if _stamp(os.fstat(reader.fileno())) != expected:
            raise MigrationError("A source file changed while copying; pause writers and retry")
    with target.open("rb") as reader:
        if hashlib.file_digest(reader, "sha256").digest() != digest.digest():
            raise MigrationError("Copied file hash mismatch")
    return digest.hexdigest(), expected[3]


def _logical_hash(db: sqlite3.Connection) -> str:
    digest = hashlib.sha256()
    for statement in db.iterdump():
        digest.update(statement.encode("utf-8") + b"\n")
    return digest.hexdigest()


def _backup(raw: Path, destination: Path) -> str:
    # Opening the original, even in SQLite read-only mode, can create WAL sidecars.
    # Let SQLite replay committed frames and run its backup API entirely on our copy.
    wal = raw.with_name(raw.name + "-wal")
    wal_size = wal.stat().st_size if wal.exists() else 0
    with closing(sqlite3.connect(raw)) as source, closing(sqlite3.connect(destination)) as target:
        source.execute("PRAGMA trusted_schema=OFF")
        target.execute("PRAGMA trusted_schema=OFF")
        if wal_size:
            with wal.open("rb") as stream:
                magic = int.from_bytes(stream.read(4), byteorder="big")
            page_size = source.execute("PRAGMA page_size").fetchone()[0]
            busy, frames, applied = source.execute("PRAGMA wal_checkpoint(PASSIVE)").fetchone()
            # SQLite can disregard a damaged or stale WAL suffix. Refuse an ambiguous
            # copy instead of publishing a seemingly healthy but older registry.
            if (
                magic not in (0x377F0682, 0x377F0683)
                or busy
                or frames != applied
                or frames < 0
                or wal_size != 32 + frames * (24 + page_size)
            ):
                raise MigrationError(
                    "WAL contains unreadable or unused frames; close writers first"
                )
        if source.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
            raise MigrationError("The source database failed the SQLite integrity check")
        source.backup(target)
        digest = _logical_hash(source)
        if digest != _logical_hash(target):
            raise MigrationError("Backup schema or rows differ from the source snapshot")
        return digest


def _verify_record_links(db: sqlite3.Connection) -> None:
    # Both FKs may exist while pointing at the wrong case, or a stored JSON document
    # may refer to an older image or decision. Check the evidence bindings themselves.
    for role in ("reference", "inspection"):
        for payload, case_id, image_case, image_role, *fields in db.execute(
            "SELECT a.document_json, a.case_id, i.case_id, i.role, i.id, i.original_sha256, "
            "i.canonical_sha256, i.pixel_sha256 FROM analyses a "
            f"LEFT JOIN images i ON i.id=a.{role}_image_id"
        ):
            document = json.loads(payload)
            binding = document["input_binding"]
            keys = ("image_id", "image_sha256", "canonical_image_sha256", "pixel_sha256")
            if (
                case_id != image_case
                or role != image_role
                or document["case_id"] != case_id
                or [binding[f"{role}_{key}"] for key in keys] != fields
            ):
                raise MigrationError("Stored analysis refers to a different case or image")
    for payload, case_id, analysis_case, *fields in db.execute(
        "SELECT d.document_json, d.case_id, a.case_id, a.id, a.document_sha256, "
        "i.id, i.original_sha256 FROM dispositions d LEFT JOIN analyses a ON a.id=d.analysis_id "
        "LEFT JOIN images i ON i.id=a.inspection_image_id"
    ):
        document = json.loads(payload)
        binding = document["analysis_binding"]
        keys = (
            "analysis_id",
            "analysis_result_sha256",
            "inspection_image_id",
            "inspection_image_sha256",
        )
        if (
            case_id != analysis_case
            or document["case_id"] != case_id
            or [binding[key] for key in keys] != fields
        ):
            raise MigrationError("Stored disposition refers to a different analysis or image")


def _verify_registry(staged: Path, files: _Files) -> dict[str, Any]:
    references = 0
    documents = 0
    used: set[str] = set()

    def verify_ref(path: str, digest: str, size: int | None = None) -> Path:
        nonlocal references
        if not isinstance(path, str) or not path or Path(path).as_posix() != path:
            raise MigrationError("Malformed blob reference")
        if Path(path).is_absolute() or ".." in Path(path).parts or "\\" in path:
            raise MigrationError("Blob reference escapes its directory")
        name = "blobs/" + path
        actual = files.get(name)
        if actual is None or actual[0] != digest or (size is not None and size != actual[1]):
            raise MigrationError(f"Referenced blob missing or hash/size mismatch: {name}")
        used.add(name)
        references += 1
        return staged / name

    settings = Settings(staged)
    with closing(sqlite3.connect(settings.database_path)) as db:
        db.execute("PRAGMA trusted_schema=OFF")
        if db.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
            raise MigrationError("The backup failed the SQLite integrity check")
        if db.execute("PRAGMA foreign_key_check").fetchone() is not None:
            raise MigrationError("The registry contains orphaned foreign-key records")
        tables = {row[0] for row in db.execute("SELECT name FROM sqlite_schema WHERE type='table'")}
        if _REQUIRED_TABLES.difference(tables):
            raise MigrationError("Required Vision registry tables are missing")
        counts = {}
        for table in sorted(tables):
            quoted = '"' + table.replace('"', '""') + '"'
            counts[table] = db.execute(f"SELECT COUNT(*) FROM {quoted}").fetchone()[0]

        ingestor = ImageIngestor(settings)
        for row in db.execute(
            "SELECT original_relpath, original_sha256, original_size, "
            "canonical_relpath, canonical_sha256, canonical_size, "
            "pixel_sha256, width, height FROM images"
        ):
            original = verify_ref(*row[:3])
            canonical = verify_ref(*row[3:6])
            image = ingestor.ingest_path(original, allowed_root=settings.blob_dir)
            if (image.pixel_sha256, image.width, image.height) != row[6:]:
                raise MigrationError("Image pixel hash or dimensions differ from the registry")
            # Normalized PNGs can legitimately exceed the upload byte limit for compressed JPEGs.
            with Image.open(canonical) as normalized:
                if (
                    normalized.format != "PNG"
                    or normalized.mode != "RGB"
                    or normalized.size != (image.width, image.height)
                    or hashlib.sha256(normalized.tobytes()).hexdigest() != image.pixel_sha256
                ):
                    raise MigrationError("Canonical image differs from the source pixels")

        for row in db.execute(
            "SELECT mask_relpath, mask_sha256, mask_size, "
            "registered_relpath, registered_sha256, registered_size, document_json FROM analyses"
        ):
            verify_ref(*row[:3])
            verify_ref(*row[3:6])
            mask = json.loads(row[6])["completed_output"]["mask"]
            if (mask["sha256"], mask["byte_size"]) != row[1:3]:
                raise MigrationError("Mask hash or size differs from its analysis document")

        # Older registries predate the additional CAD and imported-evaluation tables.
        if "cad_bindings" in tables:
            for manifest_hash, index in db.execute(
                "SELECT manifest_sha256, payload_index FROM cad_bindings"
            ):
                payloads = json.loads(index)
                if not isinstance(payloads, dict) or set(payloads) != set(PAYLOAD_NAMES):
                    raise MigrationError("Incomplete CAD evidence payload index")
                for name, entry in payloads.items():
                    if not isinstance(entry, dict) or not {"path", "sha256"} <= entry.keys():
                        raise MigrationError("Malformed CAD evidence payload index")
                    verify_ref(entry["path"], entry["sha256"])
                    if name == MANIFEST and entry["sha256"] != manifest_hash:
                        raise MigrationError("CAD manifest hash differs from its registry binding")
            if (
                "cad_requests" in tables
                and db.execute(
                    "SELECT 1 FROM cad_requests r LEFT JOIN cad_bindings b ON b.case_id=r.case_id "
                    "WHERE b.manifest_sha256 IS NOT r.manifest_sha256"
                ).fetchone()
            ):
                raise MigrationError("CAD request refers to a different manifest")

        for table in ("analyses", "dispositions", "imported_evaluation_snapshots"):
            if table in tables:
                for document, digest in db.execute(
                    f"SELECT document_json, document_sha256 FROM {table}"
                ):
                    encoded = document.encode("utf-8") if isinstance(document, str) else document
                    if hashlib.sha256(encoded).hexdigest() != digest:
                        raise MigrationError(f"Stored document hash mismatch in {table}")
                    documents += 1
        _verify_record_links(db)

    return {
        "counts": counts,
        "verified_blob_references": references,
        "unreferenced_blob_files": sum(name.startswith("blobs/") for name in files) - len(used),
        "verified_documents": documents,
    }


def _publish_new_directory(staging: Path, destination: Path) -> None:
    # POSIX rename may replace an existing *empty* directory. Request exclusive rename in
    # the kernel so even a competing process creating the target at publication wins safely.
    if os.name == "nt":
        os.rename(staging, destination)
        return
    libc = ctypes.CDLL(None, use_errno=True)
    old, new = os.fsencode(staging), os.fsencode(destination)
    if sys.platform == "darwin" and hasattr(libc, "renamex_np"):
        status = libc.renamex_np(old, new, 4)  # RENAME_EXCL
    elif sys.platform.startswith("linux") and hasattr(libc, "renameat2"):
        status = libc.renameat2(-100, old, -100, new, 1)  # AT_FDCWD, RENAME_NOREPLACE
    else:
        raise MigrationError("This filesystem platform has no supported exclusive directory rename")
    if status:
        raise OSError(ctypes.get_errno(), os.strerror(ctypes.get_errno()), destination)


def migrate_data(source: Path, destination: Path) -> dict[str, Any]:
    """Read an existing data root and publish a verified copy at an absent, disjoint path."""
    try:
        source = source.expanduser()
        destination = destination.expanduser()
        if source.is_symlink() or not source.is_dir():
            raise MigrationError("Source must be an existing data directory")
        source = source.resolve(strict=True)
        if os.path.lexists(destination):
            raise MigrationError("Destination already exists; choose a fresh directory")
        destination = destination.resolve()
        if (
            destination.is_relative_to(source)
            or source.is_relative_to(destination)
            or any(parent.exists() and parent.samefile(source) for parent in destination.parents)
        ):
            raise MigrationError("Source and destination must be separate directories")
        entries = _scan(source)
        if _DATABASE not in entries or not stat.S_ISREG(entries[_DATABASE][2]):
            raise MigrationError(f"Source must contain {_DATABASE}")
        for directory in ("blobs", "exports"):
            if directory not in entries or not stat.S_ISDIR(entries[directory][2]):
                raise MigrationError(f"Source must contain the {directory} directory")
        journal = entries.get(_DATABASE + "-journal")
        if journal is not None and (not stat.S_ISREG(journal[2]) or journal[3]):
            raise MigrationError("Source has a rollback journal; close writers and recover first")

        destination.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix=".mvs-migrate-", dir=destination.parent) as temp:
            workspace = Path(temp)
            staged = workspace / "data"
            staged.mkdir(mode=0o700)
            files: _Files = {}
            for name, stamp in sorted(entries.items()):
                raw_db = name in {_DATABASE, _DATABASE + "-wal", _DATABASE + "-journal"}
                target = (workspace if raw_db else staged) / name
                if stat.S_ISDIR(stamp[2]):
                    target.mkdir(mode=0o700)
                else:
                    copied = _copy_file(source / name, target, stamp)
                    if not raw_db:
                        files[name] = copied

            database_hash = _backup(workspace / _DATABASE, staged / _DATABASE)
            report = _verify_registry(staged, files)
            zips = [n for n in files if n.startswith("exports/") and n.lower().endswith(".zip")]
            if zips:
                verifier = EvidenceService(CaseRegistry(Settings(workspace / "verifier")))
                for name in zips:
                    result = verifier.verify_bundle(staged / name)
                    if not result.valid or result.bundle_sha256 != files[name][0]:
                        raise MigrationError(f"Export verification failed: {name}")
            if _scan(source) != entries:
                raise MigrationError("Source changed during migration; pause writers and retry")
            report.update(
                {
                    "database_contents_sha256": database_hash,
                    "copied_files": len(files),
                    "file_inventory_sha256": hashlib.sha256(
                        json.dumps(files, sort_keys=True, ensure_ascii=True).encode()
                    ).hexdigest(),
                    "verified_exports": len(zips),
                }
            )
            _publish_new_directory(staged, destination)
            return report
    except (OSError, sqlite3.Error, MVSError, ValueError, TypeError, KeyError) as exc:
        raise MigrationError(str(exc)) from exc


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="Existing, quiescent Vision data directory")
    parser.add_argument("destination", type=Path, help="New directory for this registry")
    args = parser.parse_args()
    try:
        report = migrate_data(args.source, args.destination)
    except MigrationError as exc:
        parser.exit(1, f"Migration failed: {exc}\n")
    print(json.dumps(report, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
