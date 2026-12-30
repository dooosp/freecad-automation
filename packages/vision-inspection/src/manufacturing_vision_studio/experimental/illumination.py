"""Square-camera input check used by the original M2 v2.6 transfer experiment."""

from __future__ import annotations

import numpy as np

from ..errors import UnsafeInputError


def reject(reason: str) -> UnsafeInputError:
    return UnsafeInputError(reason, code="MODEL_ABSTAINED", details={"route": "needs_review"})


def field(image: np.ndarray) -> tuple[float, float, float]:
    if image.dtype != np.uint8 or image.ndim != 3 or image.shape[2] != 3:
        raise reject("Expected an 8-bit product image")
    h, w = image.shape[:2]
    if min(h, w) < 96 or h != w:
        raise reject("Expected square inspection input")
    edge = w // 8
    g = image[:, :, 0]
    boxes = (g[:edge, :edge], g[:edge, -edge:], g[-edge:, :edge], g[-edge:, -edge:])
    levels = np.median(np.stack(boxes), axis=(1, 2))
    if levels.min() <= 0 or levels.max() >= 255:
        raise reject("Clipped background reference")
    a, b, c, d = levels
    # The patch centers span seven eighths of the field of view.
    return (
        float(np.median(np.stack(boxes))),
        float((b + d - a - c) * 4 / 7),
        float((c + d - a - b) * 4 / 7),
    )
