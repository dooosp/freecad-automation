"""Local, opt-in M2 BODY comparison. Never registers a CAD or evidence model."""

from __future__ import annotations

import os
import stat
from functools import lru_cache
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Any

import cv2 as cv
import numpy as np

from ..canonical import canonical_json_hash, sha256_bytes
from ..errors import UnsafeInputError
from ..images import _read_regular_no_follow
from . import m2_transfer as m2

PROTOCOL = "m2-transfer-2.7.0"
MODEL_FILE = "m2-v27.model"
# Canonical JSON of sorted (native RGB SHA-256, is_defective) pairs, Train only.
TRAIN_SHA256 = "f5cd62090b95ffdca2b56739ec56d347a59f3517272b1005d140a1cf22823e45"
_MAX_BYTES = 64 * 1024 * 1024


def prepare(body: Path, data_dir: Path, workers: int) -> dict[str, Any]:
    """Rebuild the two forests locally from the publisher's Train split alone."""
    if not 1 <= workers <= 8:
        raise ValueError("Expected 1 to 8 workers")
    source = m2.index(m2._frames(body, True, workers), set())
    fingerprint = canonical_json_hash(
        sorted((key, frame.baseline["original"].ng) for key, frame in source.items())
    )
    if fingerprint != TRAIN_SHA256:
        raise ValueError("M2 BODY V2 Train pixels or class labels differ from the reference")
    models, development, _ = m2.develop(source)
    payload = _serialize(models)
    digest = sha256_bytes(payload)
    _restore(payload)  # Check the serialized models before replacing a previous run.
    data_dir.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=data_dir, delete=False) as output:
        temp = Path(output.name)
        output.write(digest.encode("ascii") + b"\n" + payload)
    try:
        os.replace(temp, data_dir / MODEL_FILE)
    finally:
        temp.unlink(missing_ok=True)
    return {"protocol": PROTOCOL, "configuration_sha256": digest, "development": development}


def _serialize(models: m2.Models) -> bytes:
    store = cv.FileStorage(
        "", cv.FILE_STORAGE_WRITE | cv.FILE_STORAGE_MEMORY | cv.FILE_STORAGE_FORMAT_YAML
    )
    store.write("protocol", PROTOCOL)
    store.write("train_sha256", TRAIN_SHA256)
    store.write("opencv", cv.__version__)
    store.write("numpy", np.__version__)
    store.write("v26_limit", models.old_limit)
    store.write("v27_limit", models.limit)
    models.previous.write(store, "v26")
    models.current.write(store, "v27")
    return store.releaseAndGetString().encode("ascii")


@lru_cache(maxsize=1)
def _restore(payload: bytes) -> m2.Models:
    if not 0 < len(payload) <= _MAX_BYTES:
        raise ValueError("Invalid M2 model size")
    store = cv.FileStorage(payload.decode("ascii"), cv.FILE_STORAGE_MEMORY | cv.FILE_STORAGE_READ)
    try:
        if (
            store.getNode("protocol").string() != PROTOCOL
            or store.getNode("train_sha256").string() != TRAIN_SHA256
            or store.getNode("opencv").string() != cv.__version__
            or store.getNode("numpy").string() != np.__version__
        ):
            raise ValueError("Incompatible M2 model")
        old_limit = store.getNode("v26_limit").real()
        limit = store.getNode("v27_limit").real()
        if not (0.5 <= old_limit < 1 and 0.5 <= limit < 1):
            raise ValueError("Invalid M2 calibration")
        previous, current = cv.ml.RTrees.create(), cv.ml.RTrees.create()
        for model, key, size in ((previous, "v26", 128), (current, "v27", 292)):
            model.read(store.getNode(key))
            if not model.isTrained() or not model.isClassifier() or model.getVarCount() != size:
                raise ValueError("Invalid M2 forest")
        return m2.Models(previous, current, old_limit, limit)
    finally:
        store.release()


def load(data_dir: Path) -> tuple[m2.Models, str]:
    """Read only the locally prepared file, never a path supplied by an API caller."""
    path = data_dir / MODEL_FILE
    try:
        info = path.lstat()
        if not stat.S_ISREG(info.st_mode) or info.st_size > _MAX_BYTES + 65:
            raise ValueError("Invalid model file")
        raw = _read_regular_no_follow(
            path,
            expected_device=info.st_dev,
            expected_inode=info.st_ino,
            byte_limit=_MAX_BYTES + 65,
        )
        header, _, payload = raw.partition(b"\n")
        digest = sha256_bytes(payload)
        if header != digest.encode("ascii"):
            raise ValueError("Invalid model checksum")
        return _restore(payload), digest
    except (OSError, ValueError, cv.error, SystemError, UnsafeInputError) as exc:
        raise UnsafeInputError(
            'Prepare the M2 BODY models locally with npm run vision:m2:prepare -- "$BODY".',
            code="M2_MODEL_UNAVAILABLE",
        ) from exc


def compare(rgb: np.ndarray, models: m2.Models) -> dict[str, Any]:
    """Run the same camera transform, vote thresholds and fallback used by the study."""
    if rgb.shape != (1280, 1024, 3) or rgb.dtype != np.uint8:
        raise UnsafeInputError("Expected native M2 BODY RGB input", code="IMAGE_DIMENSION_MISMATCH")
    frame = m2._encode((rgb, False), training=False, views=("original",))
    old = m2.votes(models.previous, [frame.baseline["original"]])
    new = m2.votes(models.current, [frame.candidate["original"]])
    result = m2.decide(old, new, models.old_limit, models.limit)
    if not result.automatic[0]:
        route = "needs_review"
    elif result.current[0]:
        route = "alert"
    elif result.previous[0]:
        route = "second_look"
    else:
        route = "no_alert"
    return {
        "v26_votes": round(float(old[0]) * 160) if np.isfinite(old[0]) else None,
        "v27_votes": round(float(new[0]) * 160) if np.isfinite(new[0]) else None,
        "v26_cutoff": round(models.old_limit * 160),
        "v27_cutoff": round(models.limit * 160),
        "fallback": bool(result.fallback[0]),
        "route": route,
    }
