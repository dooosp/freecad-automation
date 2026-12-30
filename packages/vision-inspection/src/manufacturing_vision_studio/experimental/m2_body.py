"""A separate supervised baseline for upright M2 body photographs.

This does not replace the square-input MVTec detector. Only the publisher's
training partition supplies fitting and calibration examples.
"""

from __future__ import annotations

import hashlib
from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import cv2 as cv
import numpy as np

from ..errors import UnsafeInputError
from .illumination import field


def contour_features(rgb: np.ndarray) -> np.ndarray | None:
    """Find the tip above the fixture. Analyze the shaft above the head."""
    if rgb.shape != (1280, 1024, 3) or rgb.dtype != np.uint8:
        return None
    gray = cv.cvtColor(rgb[320:850, 300:724], cv.COLOR_RGB2GRAY)
    y, x = np.nonzero(gray[:410, 80:-80] < 135)
    if x.size < 1500:
        return None
    cx = int(np.median(x)) + 80
    tip = int(np.percentile(y, 1))
    if cx < 95 or cx > gray.shape[1] - 95 or tip < 20 or tip + 160 >= len(gray):
        return None
    crop = gray[tip : tip + 152, cx - 90 : cx + 90].astype(np.float32)
    # Estimate the local white background independently in each row.
    back = np.median(np.hstack((crop[:, :20], crop[:, -20:])), axis=1)
    if np.min(back) < 90:
        return None
    patch = crop[:, 30:-30] / back[:, None]
    mask = cv.morphologyEx(
        (patch < 0.79).astype(np.uint8), cv.MORPH_CLOSE, np.ones((3, 5), np.uint8)
    )
    rows = np.arange(len(mask))
    ok = mask.sum(axis=1) >= 9
    if int(ok.sum()) < 125:
        return None
    left = np.interp(rows, rows[ok], mask.argmax(axis=1)[ok])
    right = np.interp(rows, rows[ok], 119 - mask[:, ::-1].argmax(axis=1)[ok])
    if not 25 <= np.median(right - left) <= 100:
        return None
    mid = (right + left) / 2
    axis = np.polyval(np.polyfit(rows, mid, 1), rows)
    out: list[float] = []
    for trace in (right - left, axis - left, right - axis, mid - axis):
        out.extend(np.percentile(trace, [2, 10, 25, 50, 75, 90, 98]).tolist())
        out.extend([float(trace.std()), float(np.abs(np.diff(trace)).mean())])
        # Compare repeats at the expected spacing in this camera.
        mismatch = np.array([np.abs(trace[lag:] - trace[:-lag]).mean() for lag in range(14, 31)])
        out.extend([float(mismatch.min()), float(mismatch.mean()), float(mismatch.argmin())])
        for sub in np.array_split(trace, 4):
            out.extend([float(np.ptp(sub)), float(sub.std())])
    # The central strip excludes the fixture and lateral background.
    columns = np.clip(np.rint(axis).astype(int)[:, None] + np.arange(-14, 15), 0, 119)
    core = patch[rows[:, None], columns]
    gx = cv.Sobel(core, cv.CV_32F, 1, 0)
    gy = cv.Sobel(core, cv.CV_32F, 0, 1)
    mag = cv.magnitude(gx, gy)
    orientation = np.mod(np.arctan2(gy, gx), np.pi)
    for block in np.array_split(rows, 4):
        hist = np.histogram(orientation[block], bins=12, range=(0, np.pi), weights=mag[block])[0]
        out.extend((hist / (hist.sum() + 1e-6)).tolist())
    return np.array(out, np.float32)


@dataclass(frozen=True)
class Entry:
    digest: str
    ng: bool
    values: np.ndarray | None
    reviewed: bool


PROBES = ("90", "110", "vignette", "defocus_0.8", "defocus_1.6", "motion_5")


def perturb(image: np.ndarray, mode: str) -> np.ndarray:
    if mode in ("90", "110"):
        return np.asarray(cv.convertScaleAbs(image, alpha=int(mode) / 100))
    if mode == "vignette":
        h, w = image.shape[:2]
        xx = np.linspace(-0.5, 0.5, w, dtype=np.float32)[None, :]
        yy = np.linspace(-0.5, 0.5, h, dtype=np.float32)[:, None]
        return np.asarray(image * (1 - 0.2 * (xx**2 + yy**2))[:, :, None], dtype=np.uint8)
    if mode in ("defocus_0.8", "defocus_1.6"):
        return np.asarray(cv.GaussianBlur(image, (11, 11), float(mode.split("_")[1])))
    if mode == "motion_5":
        return np.asarray(cv.blur(image, (5, 1)))
    raise ValueError("Unknown M2 probe")


def images(root: Path, partition: str) -> Iterator[tuple[np.ndarray, bool]]:
    """Yield native, validated RGB frames in the original publisher split order."""
    if partition not in ("Train", "Test"):
        raise ValueError("Unknown M2 partition")
    for label in ("OK", "NG"):
        folder = root / partition / label
        if not folder.is_dir() or not folder.resolve().is_relative_to(root.resolve()):
            raise ValueError("Missing M2 body folder")
        paths = sorted(p for p in folder.iterdir() if p.suffix.lower() == ".bmp")
        if len(paths) != (1000 if partition == "Train" else 500):
            raise ValueError("Incomplete M2 body split")
        for p in paths:
            if p.is_symlink() or not p.is_file() or p.stat().st_size > 8_000_000:
                raise ValueError("Unexpected M2 file")
            with p.open("rb") as stream:
                header = stream.read(26)
            if (
                header[:2] != b"BM"
                or int.from_bytes(header[18:22], "little") != 1024
                or int.from_bytes(header[22:26], "little") != 1280
            ):
                raise ValueError("Expected native M2 camera dimensions")
            bgr = cv.imread(str(p), cv.IMREAD_COLOR)
            if bgr is None or bgr.shape != (1280, 1024, 3):
                raise ValueError("Invalid M2 photo")
            image = cv.cvtColor(bgr, cv.COLOR_BGR2RGB)
            yield image, label == "NG"


def load(root: Path, partition: str, probes: dict[str, list[Entry]] | None = None) -> list[Entry]:
    if partition not in ("Train", "Test"):
        raise ValueError("Unknown M2 partition")
    if probes is not None and partition != "Test":
        raise ValueError("Extra M2 probes are reserved for the test split")
    result = []
    for image, ng in images(root, partition):
        reviewed = False
        try:
            field(image)
        except UnsafeInputError as exc:
            if exc.code != "MODEL_ABSTAINED":
                raise
            reviewed = True
        result.append(
            Entry(
                hashlib.sha256(image.tobytes()).hexdigest(),
                ng,
                contour_features(image),
                reviewed,
            )
        )
        if probes is not None:
            for mode, bucket in probes.items():
                features = contour_features(perturb(image, mode))
                bucket.append(Entry(result[-1].digest, ng, features, reviewed))
    return result


def unique(rows: list[Entry]) -> list[Entry]:
    items: dict[str, Entry] = {}
    for row in rows:
        if row.digest in items and items[row.digest].ng != row.ng:
            raise ValueError("Conflicting M2 labels")
        items[row.digest] = row
    return sorted(items.values(), key=lambda r: r.digest)


def partition_train(rows: list[Entry]) -> tuple[list[Entry], list[Entry]]:
    train: list[Entry] = []
    cal: list[Entry] = []
    pool = unique(rows)
    for defect in (False, True):
        for i, r in enumerate(x for x in pool if x.ng == defect):
            (cal if i % 5 == 0 else train).append(r)
    return train, cal


def fit(rows: list[Entry]) -> Any:
    use = [r for r in rows if r.values is not None]
    if min(sum(r.ng == k for r in use) for k in (True, False)) < 50:
        raise ValueError("Insufficient M2 training support")
    model = cv.ml.RTrees.create()
    model.setMaxDepth(12)
    model.setMinSampleCount(4)
    model.setTermCriteria((cv.TERM_CRITERIA_MAX_ITER, 160, 0.0))
    cv.setRNGSeed(26)
    if not model.train(
        np.stack([r.values for r in use if r.values is not None]),
        cv.ml.ROW_SAMPLE,
        np.array([r.ng for r in use], np.int32),
    ):
        raise ValueError("Could not fit M2 classifier")
    return model


def votes(model: Any, rows: list[Entry]) -> np.ndarray:
    valid = np.array([r.values is not None for r in rows], bool)
    scores = np.full(len(rows), np.nan)
    if valid.any():
        v = model.getVotes(np.stack([r.values for r in rows if r.values is not None]), 0)
        if v[0].tolist() != [0, 1] or not np.all(v[1:].sum(axis=1) == 160):
            raise ValueError("Invalid class votes")
        scores[valid] = v[1:, 1] / 160.0
    return scores


def cutoff(rows: list[Entry], scores: np.ndarray) -> float:
    good = np.array([v for r, v in zip(rows, scores, strict=True) if not r.ng and np.isfinite(v)])
    if len(good) < 50:
        raise ValueError("Not enough usable M2 calibration controls")
    # A strict comparison also handles ties at the threshold.
    return max(0.5, float(np.sort(good)[-(len(good) // 100) - 1]))


def report(rows: list[Entry], scores: np.ndarray, limit: float) -> dict[str, int]:
    stats = Counter({k: 0 for k in ("tp", "fp", "tn", "fn", "review_ng", "review_ok")})
    for r, v in zip(rows, scores, strict=True):
        if not np.isfinite(v):
            key = "review_ng" if r.ng else "review_ok"
        elif v > limit:
            key = "tp" if r.ng else "fp"
        else:
            key = "fn" if r.ng else "tn"
        stats[key] += 1
    stats["automatic"] = sum(stats[k] for k in ("tp", "tn", "fp", "fn"))
    stats["requested"] = len(rows)
    return dict(stats)


def study(root: Path, *, extra: bool = False) -> dict[str, Any]:
    original = load(root, "Train")
    train, cal = partition_train(original)
    model = fit(train)
    control = votes(model, cal)
    limit = cutoff(cal, control)
    probes: dict[str, list[Entry]] = {mode: [] for mode in PROBES} if extra else {}
    test = load(root, "Test", probes)
    unique(original + test)
    seen = {r.digest for r in original}
    separate = [r for r in unique(test) if r.digest not in seen]
    return {
        "dataset": "Prastio & Indrawan (2026), M2 screw defect detection dataset, BODY, V2",
        "doi": "https://doi.org/10.17632/2y6mcsyrpy.2",
        "license": "CC BY 4.0",
        "scope": "Separate supervised camera-specific experiment. No location annotations.",
        "input_shape": [1280, 1024, 3],
        "direct_review_count": sum(r.reviewed for r in test),
        "training_originals": len(original),
        "unique_train": len(train) + len(cal),
        "fit_groups": len(train),
        "fit_usable": sum(r.values is not None for r in train),
        "limit": limit,
        "calibration": report(cal, control, limit),
        "unique_test": len(unique(test)),
        "test_matching_train": sum(r.digest in seen for r in test),
        "publisher_test": report(test, votes(model, test), limit),
        "distinct_test": report(separate, votes(model, separate), limit),
        "probes": {k: report(v, votes(model, v), limit) for k, v in probes.items()},
    }
