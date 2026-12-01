"""Bind a tracked CAD recipe to the archived orthographic projection of its STEP solid."""

from __future__ import annotations

import base64
import binascii
import io
import json
import re
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw

from manufacturing_vision_studio.canonical import canonical_json_bytes, sha256_bytes
from manufacturing_vision_studio.canonical_png import encode_png
from manufacturing_vision_studio.errors import EvidenceError

MANIFEST = "freecad-export-adapter-manifest.json"
PAYLOAD_NAMES = (MANIFEST, "reference.png", "feature-map.json", "cad-metadata.json")
PROFILE_SHA256 = "eeee74020bb49d9241d86854de86d8a5ca2bd4251d0b4fd7752bee21f4de849c"
MAX_SOURCE_BYTES = 256 * 1024
SOURCE_KEYS = {
    "job_id",
    "part_id",
    "cad_revision",
    "source_manifest_sha256",
    "config_sha256",
    "source_manifest_base64",
    "config_base64",
    "config_filename",
}
DESCRIPTIVE_FIELDS = {
    "product",
    "manufacturing",
    "drawing",
    "drawing_plan",
    "drawing_intent",
    "export",
    "standards",
    "production",
    "quality",
    "standard",
    "material",
    "process",
    "batch_size",
}
CAD_LIMITATION = (
    "Archived CAD top-face projection matched by shape recipe. Inspection examples are synthetic. "
    "No physical measurements, performance qualification, or manufacturing release are asserted."
)


def _bad(message: str, code: str = "SCHEMA_INVALID") -> EvidenceError:
    return EvidenceError(message, code=code)


def _json_object(data: bytes) -> dict[str, Any]:
    def unique(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        obj = dict(pairs)
        if len(obj) != len(pairs):
            raise ValueError("Duplicate JSON key")
        return obj

    def reject_constant(value: str) -> None:
        raise ValueError(value)

    try:
        obj = json.loads(data, object_pairs_hook=unique, parse_constant=reject_constant)
    except (ValueError, UnicodeError, RecursionError) as exc:
        raise _bad("Malformed CAD JSON") from exc
    if not isinstance(obj, dict):
        raise _bad("CAD JSON must contain an object")
    return obj


@cache
def _qualified_profile() -> tuple[dict[str, Any], bytes, str]:
    root = Path(__file__).with_name("cad_fixture")
    profile_bytes = (root / "profile.json").read_bytes()
    if sha256_bytes(profile_bytes) != PROFILE_SHA256:
        raise _bad("Archived CAD view profile changed", "HASH_MISMATCH")
    profile = _json_object(profile_bytes)
    reference = (root / "reference.png").read_bytes()
    if sha256_bytes(reference) != profile["reference_sha256"]:
        raise _bad("Archived CAD projection changed", "HASH_MISMATCH")
    with Image.open(io.BytesIO(reference)) as image:
        pixel_hash = sha256_bytes(image.convert("RGB").tobytes())
    return profile, reference, pixel_hash


def _source_bytes(source: Mapping[str, str], name: str) -> bytes:
    encoded = source[name + "_base64"]
    if len(encoded) > (MAX_SOURCE_BYTES + 2) // 3 * 4:
        raise _bad("CAD source exceeds transfer limit", "INPUT_TOO_LARGE")
    try:
        data = base64.b64decode(encoded, validate=True)
    except (ValueError, binascii.Error) as exc:
        raise _bad("Malformed CAD source encoding") from exc
    if not data or len(data) > MAX_SOURCE_BYTES or sha256_bytes(data) != source[name + "_sha256"]:
        raise _bad("CAD source byte digest mismatch", "HASH_MISMATCH")
    return data


def _same_recipe(actual: Any, expected: Any) -> bool:
    if isinstance(expected, dict):
        return (
            isinstance(actual, dict)
            and actual.keys() == expected.keys()
            and all(_same_recipe(actual[k], v) for k, v in expected.items())
        )
    if isinstance(expected, list):
        return (
            isinstance(actual, list)
            and len(actual) == len(expected)
            and all(_same_recipe(a, b) for a, b in zip(actual, expected, strict=True))
        )
    if isinstance(expected, (int, float)):
        return type(actual) in (int, float) and actual == expected
    return isinstance(actual, str) and actual == expected


def _validate_source(source: Mapping[str, str], profile: dict[str, Any]) -> dict[str, Any]:
    if set(source) != SOURCE_KEYS or not all(isinstance(value, str) for value in source.values()):
        raise _bad("Unexpected CAD source fields")
    for key in ("job_id", "part_id", "cad_revision"):
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,127}", source[key]):
            raise _bad("Invalid CAD source identifier")
    manifest = _json_object(_source_bytes(source, "source_manifest"))
    config_bytes = _source_bytes(source, "config")
    if (
        manifest.get("manifest_type") != "fcad.artifact-manifest"
        or manifest.get("status") != "succeeded"
        or manifest.get("request_id") != source["job_id"]
        or not isinstance(manifest.get("timestamps"), dict)
        or not isinstance(manifest["timestamps"].get("finished_at"), str)
    ):
        raise _bad("CAD manifest is not bound to this completed job")
    records = manifest.get("artifacts")
    if not isinstance(records, list) or not all(isinstance(r, dict) for r in records):
        raise _bad("CAD manifest has no input configuration record")
    declared = [r for r in records if r.get("type") == "config.declared"]
    selected = declared or [r for r in records if r.get("type") == "config.input"]
    if (
        len(selected) != 1
        or selected[0].get("sha256") != source["config_sha256"]
        or selected[0].get("size_bytes") != len(config_bytes)
        or selected[0].get("exists") is not True
    ):
        raise _bad("CAD manifest input does not bind this configuration", "HASH_MISMATCH")
    filename = source["config_filename"]
    if filename == "config.toml":
        try:
            config = tomllib.loads(config_bytes.decode())
        except (ValueError, UnicodeError, RecursionError) as exc:
            raise _bad("Malformed source TOML") from exc
    elif filename == "config.json":
        config = _json_object(config_bytes)
    else:
        raise _bad("Unsupported CAD configuration format")
    product = config.get("product")
    if (
        not isinstance(product, dict)
        or config.get("name") != source["part_id"]
        or product.get("revision") != source["cad_revision"]
    ):
        raise _bad(
            "CAD part or design revision does not match the tracked input", "REVISION_MISMATCH"
        )
    recipe = profile["recipe"]
    projection = {k: config.get(k) for k in recipe}
    if set(config) - set(recipe) - DESCRIPTIVE_FIELDS or not _same_recipe(projection, recipe):
        raise _bad("No confirmed CAD view exists for this geometry", "UNSUPPORTED_CAD_REFERENCE")
    return manifest


@dataclass(frozen=True, slots=True)
class CadFeatureBinding:
    manifest_sha256: str
    source_manifest_sha256: str
    feature_map_sha256: str
    metadata_sha256: str
    reference_sha256: str
    reference_pixel_sha256: str
    part_id: str
    cad_revision: str
    export_id: str
    job_id: str
    config_sha256: str

    def regions(self) -> dict[str, tuple[float, float, float, float]]:
        profile, _, _ = _qualified_profile()
        return {
            f["feature_id"]: (
                f["normalized_region"]["x_min"],
                f["normalized_region"]["y_min"],
                f["normalized_region"]["x_max"],
                f["normalized_region"]["y_max"],
            )
            for f in profile["features"]
        }

    def inspection_regions(
        self, kind: str, fixture: str | None, digest: str
    ) -> dict[str, tuple[float, float, float, float]]:
        if kind != "synthetic_fixture":
            return {}
        reference = _qualified_profile()[1]
        nominal, scratch = synthetic_inspections(reference)
        expected = {"cad-nominal": sha256_bytes(nominal), "cad-scratch": sha256_bytes(scratch)}
        if fixture not in expected or expected[fixture] != digest:
            raise _bad("CAD synthetic inspection fixture changed", "HASH_MISMATCH")
        return self.regions()

    def case_binding(self) -> dict[str, str]:
        return {"export_id": self.export_id, "manifest_sha256": self.manifest_sha256}

    def analysis_binding(self) -> dict[str, str]:
        return {
            **self.case_binding(),
            "source_manifest_sha256": self.source_manifest_sha256,
            "feature_map_sha256": self.feature_map_sha256,
            "metadata_sha256": self.metadata_sha256,
        }


def build_cad_reference(source: Mapping[str, str]) -> tuple[CadFeatureBinding, dict[str, bytes]]:
    """Use only the installed, hash-pinned STEP view; no filename from the source is opened."""
    profile, reference, pixel_sha = _qualified_profile()
    upstream = _validate_source(source, profile)
    metadata = {"source": dict(source), "qualified_view": profile, "physical_evidence": False}
    identity = {"part_id": source["part_id"], "cad_revision": source["cad_revision"]}
    payloads = {
        "reference.png": reference,
        "cad-metadata.json": canonical_json_bytes(metadata),
        "feature-map.json": canonical_json_bytes(
            {"profile": profile["profile"], "features": profile["features"]}
        ),
    }
    export_id = "cad-" + source["source_manifest_sha256"][:32]
    roles = {
        "reference.png": "reference_render",
        "cad-metadata.json": "cad_metadata",
        "feature-map.json": "feature_map",
    }
    manifest = {
        "schema_version": "1.0.0",
        "adapter_id": "freecad-automation-read-only-export",
        "adapter_version": "1.1.0",
        "export_id": export_id,
        "producer": {
            "system_id": "freecad-automation",
            "system_version": upstream.get("app_version"),
            "export_schema_version": upstream.get("schema_version"),
            "exported_at": upstream["timestamps"]["finished_at"],
        },
        "part_identity": identity,
        "source_manifest_sha256": source["source_manifest_sha256"],
        "adapter_policy": {
            "access_mode": "read_only",
            "copy_on_import": True,
            "allow_external_paths": False,
            "allow_symlinks": False,
            "execute_freecad": False,
        },
        "features": profile["features"],
        "artifacts": [
            {
                "artifact_id": roles[k],
                "role": roles[k],
                "relative_path": k,
                "media_type": "image/png" if k.endswith(".png") else "application/json",
                "sha256": sha256_bytes(v),
                "byte_size": len(v),
            }
            for k, v in payloads.items()
        ],
        "limitations": [CAD_LIMITATION],
    }
    # The manifest is reproduced byte-for-byte during independent verification.
    from manufacturing_vision_studio.schema_validation import validate_document

    validate_document(manifest, "freecad-export-adapter-manifest")
    payloads[MANIFEST] = canonical_json_bytes(manifest)
    return CadFeatureBinding(
        sha256_bytes(payloads[MANIFEST]),
        source["source_manifest_sha256"],
        sha256_bytes(payloads["feature-map.json"]),
        sha256_bytes(payloads["cad-metadata.json"]),
        profile["reference_sha256"],
        pixel_sha,
        **identity,
        export_id=export_id,
        job_id=source["job_id"],
        config_sha256=source["config_sha256"],
    ), payloads


def validate_cad_binding(
    manifest_bytes: bytes,
    artifacts: Mapping[str, bytes],
    *,
    expected_source: Mapping[str, str] | None = None,
) -> CadFeatureBinding:
    if set(artifacts) != set(PAYLOAD_NAMES) - {MANIFEST}:
        raise _bad("Incomplete CAD binding", "EVIDENCE_INCOMPLETE")
    source = _json_object(artifacts["cad-metadata.json"]).get("source")
    if not isinstance(source, dict):
        raise _bad("Missing CAD source snapshot")
    binding, reproduced = build_cad_reference(source)
    if reproduced != {MANIFEST: manifest_bytes, **artifacts} or (
        expected_source is not None
        and expected_source.get("manifest_sha256") != binding.manifest_sha256
    ):
        raise _bad("CAD reference or region differs from the qualified geometry", "HASH_MISMATCH")
    return binding


def bundle_cad_payloads(payloads: Mapping[str, bytes]) -> dict[str, bytes]:
    entries = {
        k.removeprefix("cad-reference/"): v
        for k, v in payloads.items()
        if k.startswith("cad-reference/")
    }
    if set(entries) != set(PAYLOAD_NAMES):
        raise _bad("CAD bundle payloads incomplete", "EVIDENCE_INCOMPLETE")
    return entries


@cache
def synthetic_inspections(reference: bytes) -> tuple[bytes, bytes]:
    """Create registered synthetic nominal and scratch images on the archived CAD projection."""
    with Image.open(io.BytesIO(reference)) as image:
        scratch = image.convert("RGB")
    profile, _, _ = _qualified_profile()
    region = next(
        f["normalized_region"] for f in profile["features"] if f["feature_id"] == "hole_right"
    )
    x = round((region["x_min"] + region["x_max"]) / 2 * scratch.width)
    y = round((region["y_min"] + region["y_max"]) / 2 * scratch.height)
    ImageDraw.Draw(scratch).line((x + 3, y - 14, x + 49, y + 3), fill=(52, 45, 44), width=7)
    return reference, encode_png(scratch, mode="RGB")
