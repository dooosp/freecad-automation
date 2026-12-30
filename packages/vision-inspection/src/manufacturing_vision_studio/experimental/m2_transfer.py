"""Paired regression on the M2 BODY camera. No changes to the square-input pipeline."""

from __future__ import annotations

import hashlib
from collections.abc import Iterator
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from itertools import islice
from multiprocessing import get_context
from pathlib import Path
from typing import Any

import cv2 as cv
import numpy as np

from .m2_body import (
    PROBES,
    Entry,
    contour_features,
    cutoff,
    fit,
    images,
    partition_train,
    perturb,
    report,
    votes,
)
from .m2_features import features

TRAIN_VIEWS = (
    "original",
    "contrast",
    "power",
    "light",
    "shade",
    "focus",
    "soft",
    "motion",
    "sharpen",
)
EXTRA = ("gamma_0.8", "gamma_1.2", "rising", "falling", "vertical_5", "noise_5")
ALL_VIEWS = ("original", *PROBES, *EXTRA)
MIXED = ("dim_soft", "bright_motion", "roll_gamma", "warm_jpeg", "negative_soft", "positive_warm")


def _power(image: np.ndarray, exponent: float) -> np.ndarray:
    lut = np.rint((np.arange(256) / 255) ** exponent * 255).astype(np.uint8)
    return np.asarray(cv.LUT(image, lut))


def augment(gray: np.ndarray, mode: str) -> np.ndarray:
    """Training and control views only, applied to the search window."""
    if mode == "original":
        return gray
    if mode == "contrast":
        return np.asarray(
            np.clip((gray.astype(np.float32) - 115) * 1.36 + 115, 0, 255).astype(np.uint8)
        )
    if mode == "power":
        return _power(gray, 1.35)
    if mode in ("light", "shade"):
        return np.asarray(cv.convertScaleAbs(gray, alpha=1.13 if mode == "light" else 0.88))
    if mode == "focus":
        return np.asarray(cv.GaussianBlur(gray, (11, 11), 1.6))
    if mode == "soft":
        return np.asarray(cv.GaussianBlur(gray, (7, 7), 0.8))
    if mode == "motion":
        return np.asarray(cv.blur(gray, (5, 1)))
    if mode == "sharpen":
        return np.asarray(cv.addWeighted(gray, 1.75, cv.GaussianBlur(gray, (5, 5), 1.0), -0.75, 0))
    raise ValueError("Unknown M2 training view")


def camera(rgb: np.ndarray, mode: str) -> np.ndarray:
    """Apply the same native RGB perturbation to both versions, before cropping."""
    if mode == "original":
        return rgb
    if mode in PROBES:
        return perturb(rgb, mode)
    if mode in ("gamma_0.8", "gamma_1.2"):
        return _power(rgb, float(mode.split("_")[1]))
    if mode in ("rising", "falling"):
        gain = np.linspace(0.85, 1.15, rgb.shape[1])
        if mode == "falling":
            gain = gain[::-1]
        return (rgb * gain[None, :, None]).clip(0, 255).astype(np.uint8)
    if mode == "vertical_5":
        return np.asarray(cv.blur(rgb, (1, 5)))
    if mode == "noise_5":
        # One reproducible monochrome sensor pattern shared across frames.
        noise = np.random.default_rng(27).normal(0, 5, (*rgb.shape[:2], 1))
        return np.clip(rgb + noise, 0, 255).astype(np.uint8)
    if mode == "dim_soft":
        return np.asarray(cv.GaussianBlur(perturb(rgb, "90"), (11, 11), 1.2))
    if mode == "bright_motion":
        return perturb(perturb(rgb, "110"), "motion_5")
    if mode in ("roll_gamma", "negative_soft", "positive_warm"):
        height, width = rgb.shape[:2]
        angle = {"roll_gamma": 3.0, "negative_soft": -4.0, "positive_warm": 2.5}[mode]
        matrix = cv.getRotationMatrix2D(((width - 1) / 2, (height - 1) / 2), angle, 1.0)
        view = cv.warpAffine(rgb, matrix, (width, height), borderMode=cv.BORDER_REPLICATE)
        if mode == "roll_gamma":
            return _power(view, 1.05)
        if mode == "negative_soft":
            return perturb(view, "defocus_0.8")
        return camera(view, "warm_jpeg")
    if mode == "warm_jpeg":
        warm = np.clip(rgb * np.array([1.08, 1.0, 0.91], np.float32), 0, 255).astype(np.uint8)
        ok, data = cv.imencode(
            ".jpg", cv.cvtColor(warm, cv.COLOR_RGB2BGR), [cv.IMWRITE_JPEG_QUALITY, 70]
        )
        if not ok:
            raise ValueError("Camera compression failed")
        decoded = cv.imdecode(data, cv.IMREAD_COLOR)
        if decoded is None or decoded.shape != rgb.shape:
            raise ValueError("Unexpected camera decompression result")
        return np.asarray(cv.cvtColor(decoded, cv.COLOR_BGR2RGB))
    raise ValueError("Unknown M2 camera view")


def grouped_limit(normal: np.ndarray) -> float:
    """Limit both false calls across views and distinct controls ever alerted."""
    if (
        normal.ndim != 2
        or normal.shape[0] != len(TRAIN_VIEWS)
        or normal.shape[1] < 100
        or not np.isfinite(normal).all()
        or normal.min() < 0
        or normal.max() > 1
    ):
        raise ValueError("Incomplete M2 normal controls")
    maximum = normal.max(axis=0)
    pooled = np.sort(normal.ravel())[-1 - normal.size // 100]
    distinct = np.sort(maximum)[-1 - len(maximum) // 50]
    return max(0.5, float(pooled), float(distinct))


@dataclass(frozen=True)
class Frame:
    baseline: dict[str, Entry]
    candidate: dict[str, Entry]
    bright: bool


def fixture_angle(gray: np.ndarray) -> float:
    """Estimate small camera roll only if six fixture profiles agree.

    The native fixture is slightly sloped. Its lower edge, far below the
    screw, is used only as a geometric reference. Its pixels, slope and
    confidence are never passed to the classifier.
    """
    columns = np.array([144, 272, 400, 624, 752, 880])
    levels = []
    for x in columns:
        profile = gray[815:1065, x - 30 : x + 30].mean(axis=1)
        smooth = np.convolve(profile, np.ones(5) / 5, mode="valid")
        drops = smooth[:-25] - smooth[25:]
        if drops.max() < 30:
            return 0.0
        levels.append(int(drops.argmax()))
    y = np.asarray(levels)
    slopes = (y[3:, None] - y[None, :3]) / (columns[3:, None] - columns[None, :3])
    angles = np.rad2deg(np.arctan(slopes))
    if np.std(angles) > 0.75:
        return 0.0
    delta = float(np.median(angles)) + 0.85
    return delta if 1.5 <= abs(delta) <= 6.0 else 0.0


def _window(frame: np.ndarray) -> np.ndarray:
    gray = cv.cvtColor(frame, cv.COLOR_RGB2GRAY)
    angle = fixture_angle(gray)
    if angle:
        matrix = cv.getRotationMatrix2D((511.5, 639.5), angle, 1.0)
        gray = cv.warpAffine(gray, matrix, (1024, 1280), borderMode=cv.BORDER_REPLICATE)
    return np.asarray(gray[320:850, 300:724])


def _encode(item: tuple[np.ndarray, bool], *, training: bool, views: tuple[str, ...]) -> Frame:
    raw, ng = item
    digest = hashlib.sha256(raw.tobytes()).hexdigest()
    # The reviewed flag in Entry describes the incompatible square-input route.
    old = {}
    new = {}
    for mode in ("original",) if training else views:
        rgb = camera(raw, mode)
        old[mode] = Entry(digest, ng, contour_features(rgb), True)
        if training:
            gray = _window(rgb)
            for view in TRAIN_VIEWS:
                new[view] = Entry(digest, ng, features(augment(gray, view)), True)
        else:
            new[mode] = Entry(digest, ng, features(_window(rgb)), True)
    bright = bool(np.mean(raw[40:460, 100:-100, 0] >= 250) > 0.95)
    return Frame(old, new, bright)


def _worker() -> None:
    cv.setNumThreads(1)


def _frames(
    root: Path, training: bool, workers: int, views: tuple[str, ...] = ALL_VIEWS
) -> Iterator[Frame]:
    from functools import partial

    encode = partial(_encode, training=training, views=views)
    stream = images(root, "Train" if training else "Test")
    if workers == 1:
        yield from map(encode, stream)
        return
    # Bound pending full-resolution frames even on Python versions without buffersize.
    with ProcessPoolExecutor(workers, mp_context=get_context("spawn"), initializer=_worker) as pool:
        while batch := list(islice(stream, 3 * workers)):
            yield from pool.map(encode, batch)


def index(frames: Iterator[Frame], exclude: set[str]) -> dict[str, Frame]:
    result = {}
    for frame in frames:
        key = frame.baseline["original"].digest
        if key in result or key in exclude:
            raise ValueError("Repeated M2 pixels within or across partitions")
        result[key] = frame
    return result


@dataclass(frozen=True)
class Models:
    previous: Any
    current: Any
    old_limit: float
    limit: float


def develop(source: dict[str, Frame]) -> tuple[Models, dict[str, Any], list[Entry]]:
    train, cal = partition_train([v.baseline["original"] for v in source.values()])
    previous = fit(train)
    legacy = votes(previous, cal)
    old_limit = cutoff(cal, legacy)
    # Partition once by original, then expand each side in fixed view-major order.
    expanded = [source[r.digest].candidate[mode] for mode in TRAIN_VIEWS for r in train]
    model = fit(expanded)
    scores = np.stack(
        [votes(model, [source[r.digest].candidate[mode] for r in cal]) for mode in TRAIN_VIEWS]
    )
    good = np.array([not r.ng for r in cal])
    limit = grouped_limit(scores[:, good])
    hits = scores > limit
    development = {
        "train_originals": len(source),
        "fit_originals": len(train),
        "fit_views": len(expanded),
        "usable_fit_views": sum(r.values is not None for r in expanded),
        "calibration_originals": len(cal),
        "normal_controls": int(good.sum()),
        "unscored_calibration_views": int((~np.isfinite(scores)).sum()),
        "normal_alerts": int(hits[:, good].sum()),
        "normals_alerted_at_least_once": int(hits[:, good].any(axis=0).sum()),
        "defects_detected_every_time": int(hits[:, ~good].all(axis=0).sum()),
        "v26_calibration": report(cal, legacy, old_limit),
        "v26_limit": old_limit,
        "v27_limit": limit,
        "views": list(TRAIN_VIEWS),
        "bright_reference_frames": sum(row.bright for row in source.values()),
    }
    return Models(previous, model, old_limit, limit), development, train


@dataclass(frozen=True)
class Decisions:
    previous: np.ndarray
    current: np.ndarray
    automatic: np.ndarray
    fallback: np.ndarray


def decide(old: np.ndarray, new: np.ndarray, old_limit: float, limit: float) -> Decisions:
    """Only upgrade measured cases. An old abstention can never become a pass."""
    if old.shape != new.shape or old.ndim != 1:
        raise ValueError("Unpaired M2 scores")
    measured = np.isfinite(old)
    fallback = measured & ~np.isfinite(new)
    before = old > old_limit
    after = measured & np.where(fallback, before, new > limit)
    return Decisions(before & measured, after, measured, fallback)


def paired(rows: list[Entry], labels: np.ndarray, d: Decisions) -> dict[str, Any]:
    prev, now, auto = d.previous, d.current, d.automatic

    def totals(flags: np.ndarray) -> dict[str, int]:
        return report(rows, np.where(auto, flags.astype(float), np.nan), 0.5)

    return {
        "v26": totals(prev),
        "v27": totals(now),
        "recovered": int((~prev & now & labels).sum()),
        "lost": int((prev & ~now & labels).sum()),
        "corrected": int((prev & ~now & ~labels).sum()),
        "introduced": int((~prev & now & ~labels).sum()),
        "fallback": int(d.fallback.sum()),
    }


def reference_shift(source: dict[str, Frame]) -> dict[str, Any]:
    """Re-fit on lower reference levels and evaluate the remaining Train photos.

    Reference brightness is a proxy. The camera exposure metadata and physical
    part identities are unknown. This never changes the publisher-test models.
    """
    fitting = {k: v for k, v in source.items() if not v.bright}
    target = [v for v in source.values() if v.bright]
    if not target:
        raise ValueError("Missing bright-reference group")
    models, development, _ = develop(fitting)
    rows = [v.baseline["original"] for v in target]
    old = votes(models.previous, rows)
    new = votes(models.current, [v.candidate["original"] for v in target])
    decisions = decide(old, new, models.old_limit, models.limit)
    return {
        "development": development,
        "comparison": paired(rows, np.array([r.ng for r in rows]), decisions),
    }


def study(root: Path, workers: int = 1, *, extended: bool = False) -> dict[str, Any]:
    if not 1 <= workers <= 8:
        raise ValueError("Expected 1 to 8 workers")
    source = index(_frames(root, True, workers), set())
    models, development, train = develop(source)
    views = (*ALL_VIEWS, *MIXED) if extended else ALL_VIEWS
    test = index(_frames(root, False, workers, views), set(source))
    rows = [v.baseline["original"] for v in test.values()]
    labels = np.array([r.ng for r in rows])
    modes = {}
    results = []
    for mode in views:
        old = votes(models.previous, [v.baseline[mode] for v in test.values()])
        new = votes(models.current, [v.candidate[mode] for v in test.values()])
        d = decide(old, new, models.old_limit, models.limit)
        modes[mode] = paired(rows, labels, d)
        results.append(d)
        if mode == "original":
            original = old
    output: dict[str, Any] = {
        "protocol": "m2-transfer-2.7.0",
        "source": "Prastio & Indrawan (2026), M2 screw defect detection dataset, BODY V2",
        "doi": "https://doi.org/10.17632/2y6mcsyrpy.2",
        "license": "CC BY 4.0",
        "scope": "Supervised camera-specific regression on reused photos. Image labels only.",
        "opencv": cv.__version__,
        "numpy": np.__version__,
        "development": development,
        "unique_test": len(test),
        "overlap_pixels_exact": 0,
        "bright_reference_frames": sum(row.bright for row in test.values()),
        "conditions": {k: modes[k] for k in ALL_VIEWS},
        "stability": stability(labels, results[: len(ALL_VIEWS)]),
        "diagnosis": diagnose(train, models, rows, original),
    }
    if extended:
        output["follow_up"] = {
            "mixed": {k: modes[k] for k in MIXED},
            "all_views": stability(labels, results),
            "train_only_reference_shift": reference_shift(source),
        }
        output["follow_up"]["feature_probes"] = feature_probes(
            models, source, train, test, results[0], original
        )
    return output


def feature_probes(
    models: Models,
    source: dict[str, Frame],
    train: list[Entry],
    test: dict[str, Frame],
    decisions: Decisions,
    old: np.ndarray,
) -> dict[str, Any]:
    """Post-fit dependence tests. Replaced vectors need not be physically plausible."""
    normal = [source[r.digest].candidate[v].values for v in TRAIN_VIEWS for r in train if not r.ng]
    reference = np.median(np.stack([x for x in normal if x is not None]), axis=0)
    originals = [v.candidate["original"] for v in test.values()]
    labels = np.array([r.ng for r in originals])
    misses = labels & decisions.automatic & ~decisions.previous
    recovered = misses & decisions.current
    bins = np.searchsorted([0.2, 0.4, 0.5, 0.6], old[recovered])
    groups = {}
    for name, region in (
        ("contours", slice(0, 136)),
        ("grooves", slice(136, 220)),
        ("shoulders", slice(220, 281)),
        ("tip_and_ratios", slice(281, 292)),
    ):
        changed = []
        for r in originals:
            x = None if r.values is None else r.values.copy()
            if x is not None:
                x[region] = reference[region]
            changed.append(Entry(r.digest, r.ng, x, r.reviewed))
        score = votes(models.current, changed)
        now = decide(old, score, models.old_limit, models.limit).current
        removed = decisions.current & ~now
        added = ~decisions.current & now
        groups[name] = {
            "recoveries_lost": int((recovered & removed).sum()),
            "alerts_lost": int((labels & removed).sum()),
            "new_alerts": int((labels & added).sum()),
            "cleared_fp": int((~labels & removed).sum()),
            "introduced_fp": int((~labels & added).sum()),
        }
    return {
        "recovered_by_old_score_band": np.bincount(bins, minlength=4).tolist(),
        "normal_median_substitution": groups,
    }


def stability(labels: np.ndarray, decisions: list[Decisions]) -> dict[str, Any]:
    """Count each original once across all views. Reviews do not count as hits."""
    out = {}
    for name, flags in (
        ("v26", [d.previous for d in decisions]),
        ("v27", [d.current for d in decisions]),
    ):
        matrix = np.stack(flags)
        out[name] = {
            "defects_detected_every_time": int(matrix[:, labels].all(axis=0).sum()),
            "normals_alerted_at_least_once": int(matrix[:, ~labels].any(axis=0).sum()),
            "defects_never_detected": int((~matrix[:, labels].any(axis=0)).sum()),
        }
    return out


def diagnose(
    train: list[Entry], models: Models, rows: list[Entry], scores: np.ndarray
) -> dict[str, Any]:
    """Counterfactuals are post-fit diagnostics. They never contribute to scoring."""
    labels = np.array([r.ng for r in rows])
    positives = scores > models.old_limit
    negative = scores <= models.old_limit
    fn, fp, tp, tn = labels & negative, ~labels & positives, labels & positives, ~labels & negative
    normal = np.stack([r.values for r in train if not r.ng and r.values is not None])
    low, high = np.percentile(normal[:, :80], [1, 99], axis=0)
    midpoint = np.median(normal, axis=0)
    shape = np.stack([r.values[:80] if r.values is not None else np.full(80, np.nan) for r in rows])
    outside = ((shape < low) | (shape > high)).sum(axis=1) > 4
    tests = {}
    for name, region in (("sides_and_center", slice(20, 80)), ("core_gradients", slice(80, None))):
        changed = []
        for r in rows:
            x = None if r.values is None else r.values.copy()
            if x is not None:
                x[region] = midpoint[region]
            changed.append(Entry(r.digest, r.ng, x, r.reviewed))
        estimates = votes(models.previous, changed)
        tests[name] = {
            "cleared_fp": int((fp & (estimates <= models.old_limit)).sum()),
            "lost_tp": int((tp & (estimates <= models.old_limit)).sum()),
            "recovered_fn": int((fn & (estimates > models.old_limit)).sum()),
        }
    return {
        "fn_up_to_20_40_50_60_votes_percent": np.bincount(
            np.searchsorted([0.2, 0.4, 0.5, 0.6], scores[fn]), minlength=4
        ).tolist(),
        "fp_up_to_80_percent": int((fp & (scores <= 0.8)).sum()),
        "over_four_extreme_shape_features": {
            label: int((outside & mask).sum())
            for label, mask in (("fn", fn), ("tp", tp), ("fp", fp), ("tn", tn))
        },
        "normal_median_substitution": tests,
        "old_cutoffs": {str(v): report(rows, scores, v) for v in (0.5, 0.6, 0.65)},
    }
