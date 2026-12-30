"""Only synthetic data is needed to check the external camera experiment."""

import runpy
import sys

import numpy as np
import pytest

from manufacturing_vision_studio.experimental.m2_body import (
    Entry,
    contour_features,
    cutoff,
    fit,
    load,
    partition_train,
    report,
    unique,
    votes,
)


def entry(i, label=False):
    return Entry(str(i), label, np.array([float(label), float(i % 7)], np.float32), True)


def test_camera_roi_is_required_and_ignores_the_fixture():
    image = np.full((1280, 1024, 3), 240, np.uint8)
    assert contour_features(image) is None
    assert contour_features(image[:1024]) is None
    image[556:754, 488:536] = 50
    for y in range(560, 720, 22):
        image[y : y + 5, 480:544] = 80
    v = contour_features(image)
    assert v is not None and np.isfinite(v).all()
    image[850:] = 0
    np.testing.assert_array_equal(v, contour_features(image))


def test_calibration_is_grouped_order_invariant_and_blind_to_duplicates():
    rows = [entry(i, i % 2 == 0) for i in range(100)]
    a, b = partition_train([*rows, rows[0]])
    c, d = partition_train(rows[::-1])
    assert len(a) == 80 and len(b) == 20
    assert [x.digest for x in a + b] == [x.digest for x in c + d]
    assert not {x.digest for x in a} & {x.digest for x in b}
    with pytest.raises(ValueError):
        unique([entry(4), entry(4, True)])


def test_false_alarm_budget_and_review_accounting():
    rows = [entry(i) for i in range(200)]
    values = np.linspace(0, 1, 200)
    limit = cutoff(rows, values)
    assert int((values > limit).sum()) == 2
    assert cutoff(rows, np.full(200, 0.2)) == 0.5
    with pytest.raises(ValueError):
        cutoff(rows[:3], values[:3])
    result = report([entry(0), entry(1, True), entry(2, True)], np.array([np.nan, 0.6, 0.5]), 0.5)
    assert result["review_ok"] == result["tp"] == result["fn"] == 1
    assert result["automatic"] == 2 and result["requested"] == 3


def test_class_votes_are_deterministic_and_skip_unsupported_views():
    train = [entry(i, i % 2 == 0) for i in range(200)]
    test = [entry(501, False), entry(502, True), Entry("unseen", True, None, True)]
    a = votes(fit(train), test)
    b = votes(fit(train), test)
    np.testing.assert_array_equal(a, b)
    assert a[0] < 0.5 < a[1] and np.isnan(a[2])
    with pytest.raises(ValueError):
        fit(train[:4])


def test_external_inputs_only(tmp_path, monkeypatch):
    for part in ("Train", "Test", "arbitrary"):
        with pytest.raises(ValueError):
            load(tmp_path, part)
    monkeypatch.setattr(sys, "argv", ["m2_body_study.py", "."])
    with pytest.raises(SystemExit):
        runpy.run_path("scripts/m2_body_study.py")["main"]()


def test_m2_extra_probes_cannot_touch_training(tmp_path):
    from manufacturing_vision_studio.experimental.m2_body import PROBES, perturb

    with pytest.raises(ValueError, match="test split"):
        load(tmp_path, "Train", {})
    raw = np.random.default_rng(5).integers(0, 256, (220, 140, 3), dtype=np.uint8)
    images = [perturb(raw, k) for k in PROBES]
    assert len({a.tobytes() for a in images}) == 6
    assert all(a.dtype == raw.dtype and a.shape == raw.shape for a in images)
    with pytest.raises(ValueError):
        perturb(raw, "extra")
