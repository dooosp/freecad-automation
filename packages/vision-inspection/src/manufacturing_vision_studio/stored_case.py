"""Read and bind one case's immutable records to their SQLite rows in one snapshot."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Callable, Collection
from dataclasses import dataclass
from typing import Any

from manufacturing_vision_studio.cad_binding import (
    MANIFEST,
    PAYLOAD_NAMES,
    CadFeatureBinding,
    validate_cad_binding,
)
from manufacturing_vision_studio.canonical import sha256_bytes
from manufacturing_vision_studio.errors import UnsafeInputError


def _invalid(record: str) -> UnsafeInputError:
    return UnsafeInputError(
        f"Stored {record} does not match its registry binding", code="HASH_MISMATCH"
    )


def _document(row: sqlite3.Row) -> dict[str, Any]:
    raw = row["document_json"]
    if isinstance(raw, str):
        raw = raw.encode()
    if not isinstance(raw, bytes) or sha256_bytes(raw) != row["document_sha256"]:
        raise _invalid("document hash")
    try:
        document = json.loads(raw)
    except ValueError as exc:
        raise _invalid("document JSON") from exc
    if not isinstance(document, dict):
        raise _invalid("document")
    return document


def _case_document(case: sqlite3.Row, row: sqlite3.Row, kind: str) -> dict[str, Any]:
    doc = _document(row)
    if (
        not isinstance(row["id"], str)
        or not row["id"]
        or doc.get(f"{kind}_id") != row["id"]
        or doc.get("part_identity")
        != {"part_id": case["part_id"], "cad_revision": case["cad_revision"]}
        or doc.get("case_id") != row["case_id"]
        or row["case_id"] != case["id"]
        or type(doc.get("case_revision")) is not int
        or type(row["case_revision"]) is not int
        or doc["case_revision"] != row["case_revision"]
        or not 1 <= row["case_revision"] <= case["case_revision"]
    ):
        raise _invalid(kind)
    return doc


def read_cad_binding(
    db: sqlite3.Connection,
    case: sqlite3.Row,
    read_blob: Callable[[str, str], bytes],
    *,
    tables: Collection[str] | None = None,
) -> tuple[CadFeatureBinding | None, dict[str, bytes], bool]:
    """Old standalone cases can have a FreeCAD image source without an integrated CAD binding."""
    case_id = (case["id"],)
    row = (
        db.execute("SELECT * FROM cad_bindings WHERE case_id=?", case_id).fetchone()
        if tables is None or "cad_bindings" in tables
        else None
    )
    request = (
        db.execute("SELECT * FROM cad_requests WHERE case_id=?", case_id).fetchone()
        if tables is None or "cad_requests" in tables
        else None
    )
    marked = bool(dict(case).get("cad_bound", row is not None))
    if row is None:
        if marked or request is not None:
            raise UnsafeInputError("CAD binding is missing", code="EVIDENCE_INCOMPLETE")
        return None, {}, False
    reference = db.execute(
        "SELECT * FROM images WHERE case_id=? AND role='reference'", case_id
    ).fetchone()
    if not marked or reference is None or reference["source_kind"] != "freecad_export":
        raise _invalid("CAD reference")
    try:
        index = json.loads(row["payload_index"])
        if not isinstance(index, dict) or set(index) != set(PAYLOAD_NAMES):
            raise _invalid("CAD payload index")
        payloads = {}
        for name, entry in index.items():
            if (
                not isinstance(entry, dict)
                or not isinstance(entry.get("path"), str)
                or not isinstance(entry.get("sha256"), str)
            ):
                raise _invalid("CAD payload index")
            payloads[name] = read_blob(entry["path"], entry["sha256"])
    except (ValueError, TypeError) as exc:
        raise _invalid("CAD payload index") from exc
    binding = validate_cad_binding(
        payloads[MANIFEST],
        {k: v for k, v in payloads.items() if k != MANIFEST},
        expected_source={"manifest_sha256": row["manifest_sha256"]},
    )
    if (
        binding.part_id != case["part_id"]
        or binding.cad_revision != case["cad_revision"]
        or binding.reference_sha256 != reference["original_sha256"]
        or binding.reference_pixel_sha256 != reference["pixel_sha256"]
        or binding.export_id != reference["freecad_export_id"]
    ):
        raise _invalid("CAD case/reference")
    if request is not None:
        if (
            request["job_id"] != binding.job_id
            or request["manifest_sha256"] != binding.manifest_sha256
        ):
            raise _invalid("CAD request")
        recorded = dict(request)
        for field in ("source_manifest_sha256", "config_sha256"):
            if recorded.get(field) not in {None, getattr(binding, field)}:
                raise _invalid("CAD request")
    return binding, payloads, request is not None


@dataclass
class CaseRecords:
    images: list[sqlite3.Row]
    analyses: list[sqlite3.Row]
    dispositions: list[sqlite3.Row]
    analysis_documents: list[dict[str, Any]]
    disposition_documents: list[dict[str, Any]]
    binding: CadFeatureBinding | None
    tracked: bool


def read_case_records(
    db: sqlite3.Connection,
    case: sqlite3.Row,
    read_blob: Callable[[str, str], bytes],
    *,
    tables: Collection[str] | None = None,
) -> CaseRecords:
    if (
        not all(
            isinstance(case[key], str) and case[key] for key in ("id", "part_id", "cad_revision")
        )
        or type(case["case_revision"]) is not int
        or case["case_revision"] < 1
    ):
        raise _invalid("case identity")
    case_id = (case["id"],)
    images = db.execute(
        "SELECT * FROM images WHERE case_id=? ORDER BY ingested_at,id", case_id
    ).fetchall()
    analyses = db.execute(
        "SELECT * FROM analyses WHERE case_id=? ORDER BY produced_at,id", case_id
    ).fetchall()
    dispositions = db.execute(
        "SELECT * FROM dispositions WHERE case_id=? ORDER BY recorded_at,id", case_id
    ).fetchall()
    binding, _, tracked = read_cad_binding(db, case, read_blob, tables=tables)
    image_by_id = {row["id"]: row for row in images}
    analysis_by_id = {row["id"]: row for row in analyses}
    revisions = {(row["analysis_id"], row["disposition_revision"]): row for row in dispositions}
    checked_analyses, checked_dispositions = [], []
    for row in analyses:
        doc = _case_document(case, row, "analysis")
        inputs = doc.get("input_binding")
        if not isinstance(inputs, dict) or doc.get("produced_at") != row["produced_at"]:
            raise _invalid("analysis")
        for role in ("reference", "inspection"):
            image = image_by_id.get(row[f"{role}_image_id"])
            if (
                image is None
                or image["role"] != role
                or any(
                    inputs.get(f"{role}_{key}") != image[column]
                    for key, column in (
                        ("image_id", "id"),
                        ("image_sha256", "original_sha256"),
                        ("canonical_image_sha256", "canonical_sha256"),
                        ("pixel_sha256", "pixel_sha256"),
                    )
                )
            ):
                raise _invalid("analysis image")
        completed = doc.get("completed_output")
        mask = completed.get("mask") if isinstance(completed, dict) else None
        if (
            not isinstance(mask, dict)
            or mask.get("sha256") != row["mask_sha256"]
            or mask.get("byte_size") != row["mask_size"]
        ):
            raise _invalid("analysis mask")
        if doc.get("cad_binding") != (binding.analysis_binding() if binding else None):
            raise _invalid("analysis CAD source")
        checked_analyses.append(doc)
    for row in dispositions:
        doc = _case_document(case, row, "disposition")
        linked = doc.get("analysis_binding")
        analysis = analysis_by_id.get(row["analysis_id"])
        if analysis is None or not isinstance(linked, dict):
            raise _invalid("disposition analysis")
        inspection = image_by_id[analysis["inspection_image_id"]]
        revision = row["disposition_revision"]
        if type(revision) is not int or revision < 1:
            raise _invalid("disposition revision")
        prior = revisions.get((row["analysis_id"], revision - 1))
        if (
            type(doc.get("disposition_revision")) is not int
            or doc["disposition_revision"] != revision
            or doc.get("recorded_at") != row["recorded_at"]
            or row["case_revision"] <= analysis["case_revision"]
            or "supersedes_disposition_id" not in doc
            or (revision > 1 and (prior is None or prior["case_revision"] >= row["case_revision"]))
            or doc["supersedes_disposition_id"] != (prior["id"] if prior is not None else None)
            or linked
            != {
                "analysis_id": analysis["id"],
                "analysis_result_sha256": analysis["document_sha256"],
                "inspection_image_id": inspection["id"],
                "inspection_image_sha256": inspection["original_sha256"],
            }
        ):
            raise _invalid("disposition")
        checked_dispositions.append(doc)
    if tables is None or "imported_evaluation_snapshots" in tables:
        for row in db.execute(
            "SELECT * FROM imported_evaluation_snapshots WHERE case_id=?", case_id
        ):
            doc = _document(row)
            rev = row["case_revision"]
            dataset = doc.get("dataset")
            if (
                type(rev) is not int
                or not 1 <= rev <= case["case_revision"]
                or doc.get("report_id") != f"eval-{case['id']}-{rev}"
                or doc.get("evaluation_run_id") != f"run-{case['id']}-{rev}"
                or not isinstance(dataset, dict)
                or dataset.get("dataset_id") != f"case-dataset-{case['id']}"
            ):
                raise _invalid("evaluation snapshot")
    return CaseRecords(
        images, analyses, dispositions, checked_analyses, checked_dispositions, binding, tracked
    )
