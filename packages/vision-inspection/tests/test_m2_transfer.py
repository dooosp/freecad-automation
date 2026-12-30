"""Synthetic checks for the supervised, aggregate-only M2 comparison."""

import hashlib
import json
import runpy
import sys

import numpy as np
import pytest

from manufacturing_vision_studio.experimental import m2_transfer as m
from manufacturing_vision_studio.experimental.m2_body import Entry
from manufacturing_vision_studio.experimental.m2_features import features


def synthetic():
    gray = np.full((530, 424), 242, np.uint8)
    gray[172:355, 191:233] = 66
    for y in range(180, 350, 22):
        gray[y : y + 6, 183:241] = 63
        gray[y + 2 : y + 4, 195:229] = 85
    gray[355:397, 158:266] = 68
    return gray


def test_shoulder_has_independent_signal_without_the_fixture():
    gray = synthetic()
    x = features(gray)
    assert x is not None and x.shape == (292,) and np.isfinite(x).all()
    gray[460:] = 7
    np.testing.assert_array_equal(features(gray), x)
    gray[345:361, 167:176] = 58
    y = features(gray)
    assert y is not None
    np.testing.assert_array_equal(x[:220], y[:220])
    assert not np.array_equal(x[220:], y[220:])
    assert features(gray.astype(float)) is features(gray[:-1]) is None
    assert features(np.full_like(gray, 255)) is None
    gray[345:] = 242
    assert features(gray) is None


def test_control_limits_count_distinct_originals_and_pool_strictly():
    x = np.zeros((9, 200))
    x[:, 0:2] = 0.90
    assert m.grouped_limit(x) == 0.5
    x[0, 2] = 0.80
    assert m.grouped_limit(x) == 0.80
    x = np.zeros_like(x)
    x[0, :6] = 0.72
    assert m.grouped_limit(x) == 0.72
    x[0, 0] = np.nan
    for invalid in (x, x[0], x[:, :12], x[1:], np.full_like(x, 1.1)):
        with pytest.raises(ValueError):
            m.grouped_limit(invalid)


def test_decisions_preserve_exact_review_and_fallback_and_ties():
    old = np.array([np.nan, 0.9, 0.1, 0.6, 0.8, 0.1, 0.85, 0.8])
    new = np.array([1.0, np.nan, np.nan, 0.7, 0.55, 0.9, 0.1, 0.9])
    d = m.decide(old, new, 0.6, 0.55)
    assert d.automatic.tolist() == [False] + [True] * 7
    assert np.flatnonzero(d.fallback).tolist() == [1, 2]
    assert np.flatnonzero(d.current).tolist() == [1, 3, 5, 7]
    labels = np.array([True] * 5 + [False] * 3)
    rows = [Entry(str(i), bool(y), None, True) for i, y in enumerate(labels)]
    result = m.paired(rows, labels, d)
    assert [result[k] for k in ("recovered", "lost", "corrected", "introduced")] == [1, 1, 1, 1]
    for version in ("v26", "v27"):
        assert result[version]["automatic"] == 7 and result[version]["review_ng"] == 1
    again = m.decide(old, old, 0.6, 0.6)
    v = m.stability(labels, [d, again])["v27"]
    assert v["defects_detected_every_time"] == 1
    assert v["normals_alerted_at_least_once"] == 3
    with pytest.raises(ValueError):
        m.decide(old, new[:-1], 0.6, 0.55)


def test_camera_changes_are_deterministic_and_do_not_mutate_inputs():
    rgb = np.random.default_rng(17).integers(2, 242, (101, 96, 3), dtype=np.uint8)
    original = rgb.copy()
    views = [m.camera(rgb, k) for k in m.ALL_VIEWS]
    assert len({x.tobytes() for x in views}) == 13
    assert all(x.shape == rgb.shape and x.dtype == rgb.dtype for x in views)
    np.testing.assert_array_equal(rgb, original)
    np.testing.assert_array_equal(views[-1], m.camera(rgb, "noise_5"))
    gray = synthetic()
    assert len({m.augment(gray, k).tobytes() for k in m.TRAIN_VIEWS}) == 9
    with pytest.raises(ValueError):
        m.camera(rgb, "contrast")
    with pytest.raises(ValueError):
        m.augment(gray, "rising")


def fake(i, training):
    label = bool(i % 2)
    key = f"PRIVATE-{i}"
    row = Entry(key, label, np.full(128, float(label), np.float32), True)
    old = {"original": row} if training else dict.fromkeys(m.ALL_VIEWS, row)
    return m.Frame(old, dict.fromkeys(m.TRAIN_VIEWS if training else m.ALL_VIEWS, row), False)


def test_no_repeat_pixels_within_or_across_splits():
    r = fake(8, False)
    with pytest.raises(ValueError):
        m.index(iter([r, r]), set())
    with pytest.raises(ValueError):
        m.index(iter([r]), {"PRIVATE-8"})


def test_train_then_test_and_no_identifiers_in_output(tmp_path, monkeypatch):
    phases = []

    def source(root, training, workers, views=m.ALL_VIEWS):
        phases.append("train" if training else "test")
        for i in range(1000) if training else range(1000, 1010):
            yield fake(i, training)

    def tracked_fit(rows):
        assert all(int(r.digest.split("-")[1]) < 1000 for r in rows)
        phases.append(len(rows))
        return fit_model(rows)

    fit_model = m.fit
    monkeypatch.setattr(m, "_frames", source)
    monkeypatch.setattr(m, "fit", tracked_fit)
    result = m.study(tmp_path)
    assert phases == ["train", 800, 7200, "test"]
    assert "PRIVATE" not in json.dumps(result, allow_nan=False)
    assert result["development"]["normal_controls"] == 100
    assert len(result["conditions"]) == 13
    assert result["conditions"]["original"]["v27"]["tp"] == 5
    assert result["conditions"]["original"]["v27"]["fp"] == 0


def test_external_inputs_required_and_workers_bounded(monkeypatch, tmp_path):
    for workers in (0, 9):
        with pytest.raises(ValueError):
            m.study(tmp_path, workers)
    with pytest.raises(ValueError):
        m.study(tmp_path)
    monkeypatch.setattr(sys, "argv", ["m2_transfer_study.py", "."])
    with pytest.raises(SystemExit):
        runpy.run_path("scripts/m2_transfer_study.py")["main"]()


def test_combined_views_are_separate_and_preserve_geometry():
    rgb = np.random.default_rng(11).integers(0, 256, (101, 96, 3), dtype=np.uint8)
    assert not set(m.MIXED) & set(m.ALL_VIEWS)
    mixed = [m.camera(rgb, k) for k in m.MIXED]
    assert len({x.tobytes() for x in mixed}) == 6
    assert all(x.shape == rgb.shape and x.dtype == rgb.dtype for x in mixed)


def test_reference_shift_refits_without_any_bright_images(monkeypatch):
    from dataclasses import replace

    source = {f"PRIVATE-{i}": replace(fake(i, True), bright=i >= 1000) for i in range(1010)}
    original = m.develop

    def checked(fitting):
        assert len(fitting) == 1000 and not any(v.bright for v in fitting.values())
        return original(fitting)

    monkeypatch.setattr(m, "develop", checked)
    s = m.reference_shift(source)
    assert s["development"]["train_originals"] == 1000
    assert s["comparison"]["v27"]["requested"] == 10
    with pytest.raises(ValueError):
        m.reference_shift({})


def test_feature_probe_counts_recovered_cases_separately_from_old_hits():
    def item(i, label):
        row = Entry(str(i), label, np.full(292, float(label), np.float32), True)
        return m.Frame({"original": row}, dict.fromkeys(m.TRAIN_VIEWS, row), False)

    class ShoulderVote:
        def getVotes(self, x, flags):
            assert flags == 0
            return np.array([[0, 1]] + [[0, 160] if r[220] else [160, 0] for r in x])

    normal = item(1, False)
    cases = {"2": item(2, True), "3": item(3, True), "4": item(4, False)}
    raw = np.array([0.1, 0.8, np.nan])
    decisions = m.decide(raw, np.ones(3), 0.6, 0.5)
    model = m.Models(None, ShoulderVote(), 0.6, 0.5)
    result = m.feature_probes(
        model, {"1": normal}, [normal.baseline["original"]], cases, decisions, raw
    )
    assert result["recovered_by_old_score_band"] == [1, 0, 0, 0]
    probes = result["normal_median_substitution"]
    assert probes["shoulders"]["alerts_lost"] == 2
    assert probes["shoulders"]["recoveries_lost"] == 1
    assert probes["contours"]["alerts_lost"] == probes["grooves"]["alerts_lost"] == 0


@pytest.mark.parametrize("degrees", [-4.0, 0.0, 3.0])
def test_roll_estimate_ignores_missing_or_conflicting_edges_and_the_part(degrees):
    gray = np.full((1280, 1024), 245, np.uint8)
    assert m.fixture_angle(gray) == 0.0
    x = np.arange(1024) - 511.5
    y = np.arange(1280)[:, None]
    gray[y >= 920 + np.tan(np.deg2rad(degrees - 0.85)) * x] = 60
    assert m.fixture_angle(gray) == pytest.approx(degrees, abs=0.15)
    gray[500:810, 410:615] = 45
    assert m.fixture_angle(gray) == pytest.approx(degrees, abs=0.15)
    gray[825:1020, 110:179] = 245
    gray[1010:, 110:179] = 35
    assert m.fixture_angle(gray) == 0.0


def test_published_pairings_reconcile_with_both_frozen_benchmarks():
    from pathlib import Path

    path = Path("docs/evaluation/results")
    baseline = (path / "vision-m2-v26.json").read_bytes()
    assert hashlib.sha256(baseline).hexdigest() == (
        "262cae6b91a4b63bc4a1ddc20fa4874ff6e60899931e1e4ef7b249f313238925"
    )
    previous = json.loads(baseline)
    public = json.loads((path / "vision-m2.json").read_text(encoding="utf-8"))
    study = public["m2"]
    originals = study["conditions"]["original"]
    assert originals["v26"] == previous["publisher_test"]
    assert [originals[k] for k in ("recovered", "lost", "corrected", "introduced")] == [
        76,
        14,
        19,
        3,
    ]
    assert study["overlap_pixels_exact"] == 0
    assert study["development"]["fit_originals"] == 1600
    assert study["development"]["calibration_originals"] == 400
    assert study["development"]["normals_alerted_at_least_once"] <= 4
    for key, old in previous["probes"].items():
        assert study["conditions"][key]["v26"] == old
    extra = study["follow_up"]
    assert set(study["conditions"]) == set(m.ALL_VIEWS)
    assert set(extra["mixed"]) == set(m.MIXED)
    for name, row in {**study["conditions"], **extra["mixed"]}.items():
        first, second = row["v26"], row["v27"]
        for c in (first, second):
            assert c["tp"] + c["fn"] + c["review_ng"] == c["fp"] + c["tn"] + c["review_ok"] == 500
            assert c["automatic"] == 999 and c["review_ng"] == 1
        assert second["tp"] - first["tp"] == row["recovered"] - row["lost"]
        assert second["fp"] - first["fp"] == row["introduced"] - row["corrected"]
        if name in m.ALL_VIEWS:
            assert second["tp"] > first["tp"] and second["fp"] < first["fp"]
    assert sum(extra["feature_probes"]["recovered_by_old_score_band"]) == originals["recovered"]
    raw = (json.dumps(study, indent=2, allow_nan=False) + "\n").encode()
    assert hashlib.sha256(raw).hexdigest() == public["m2_run_sha256"]
