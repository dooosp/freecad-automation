"""Encode the silhouette, recurring grooves and end geometry of upright M2 screws.

All lengths refer to the native BODY camera. The fixture and background do not
supply classifier inputs. The side margins provide local light references.
"""

from __future__ import annotations

from functools import lru_cache

import cv2 as cv
import numpy as np


def _summary(values: np.ndarray) -> list[float]:
    return [*np.percentile(values, [2, 10, 25, 50, 75, 90, 98]).tolist(), float(values.std())]


@lru_cache(maxsize=128)
def _waves(length: int) -> np.ndarray:
    # Sample fundamental periods at quarter-pixel increments.
    return np.asarray(np.exp(2j * np.pi * np.arange(length)[:, None] / np.arange(15.0, 31.0, 0.25)))


def _locate(gray: np.ndarray) -> tuple[np.ndarray, np.ndarray, int, int] | None:
    y, x = np.nonzero(gray[:410, 80:-80] < 135)
    if x.size < 1500:
        return None
    cx = int(np.median(x)) + 80
    top = int(np.percentile(y, 1))
    if cx < 100 or cx > 324 or top < 20 or top + 260 > len(gray):
        return None
    patch = gray[top - 18 : top + 260, cx - 100 : cx + 100].astype(np.float32)
    bg = np.median(np.hstack((patch[:, :17], patch[:, -17:])), axis=1)
    dark = np.percentile(patch[28:164, 80:120], 8)
    norm = (patch - dark) / np.maximum(bg[:, None] - dark, 40)
    mask = cv.morphologyEx(
        (norm < 0.61).astype(np.uint8), cv.MORPH_CLOSE, np.ones((3, 5), np.uint8)
    )
    widths = mask[:, 22:-22].sum(axis=1)
    heads = np.flatnonzero(widths[144:248] > 70)
    tips = np.flatnonzero(widths[:50] > 10)
    if not heads.size or not tips.size:
        return None
    head = 144 + int(heads[0])
    tip = int(tips[0])
    if head - tip < 122:
        return None
    return norm, mask, tip, head


def _repeats(contours: list[np.ndarray]) -> tuple[int, list[float]]:
    # Estimate one common pitch, using a median so local damage cannot dominate.
    costs = np.array(
        [[np.median(np.abs(h[k:] - h[:-k])) for k in range(16, 29)] for h in contours]
    ).sum(axis=0)
    pitch = int(costs.argmin() + 16)
    shape: list[float] = []
    period: list[float] = []
    for h in contours:
        delta = np.abs(h[pitch:] - h[:-pitch])
        amp = np.abs((h - h.mean()) @ _waves(len(h))) / len(h)
        period.extend(
            [
                amp.max(),
                amp.max() / (amp.mean() + 0.01),
                h.std(),
                delta.max(),
                np.percentile(delta, 93),
                delta.mean(),
            ]
        )
        template = np.array([np.median(h[j::pitch]) for j in range(pitch)])
        residual = h - template[np.arange(len(h)) % pitch]
        steps = np.abs(np.diff(h))
        shape.extend(_summary(residual) + _summary(delta) + _summary(steps))
        shape.extend([np.abs(residual).max(), steps.max(), np.ptp(h), delta.std()])
    return pitch, period + shape


def _grooves(zone: np.ndarray, pitch: int) -> list[float]:
    g = cv.GaussianBlur(zone, (3, 3), 0.75)
    gx = cv.Sobel(g, cv.CV_32F, 1, 0)
    gy = cv.Sobel(g, cv.CV_32F, 0, 1)
    orient = np.arctan2(gy, gx) % np.pi
    mag = np.hypot(gx, gy)
    features: list[float] = []
    rows = np.arange(len(zone))
    for seg in (rows, *np.array_split(rows, 3)):
        hist = np.histogram(orient[seg], bins=12, range=(0, np.pi), weights=mag[seg])[0]
        features.extend(hist / (hist.sum() + 1e-6))
    for arr in (g, gx, gy, mag):
        scale = arr.std() + 0.01
        candidates = [
            np.mean(np.abs(arr[p:] - arr[:-p]), axis=1) / scale for p in range(pitch - 2, pitch + 3)
        ]
        best = min(candidates, key=lambda errors: float(errors.mean()))
        features.extend([*_summary(best), float(best.max())])
    return features


def _ends(mask: np.ndarray, tip: int, head: int, width: float) -> list[float] | None:
    band = mask[head : head + 30, 15:185]
    valid = band.sum(axis=1) > 35
    if valid.sum() < 10:
        return None
    left = np.argmax(band[valid], axis=1) + 15
    right = 184 - np.argmax(band[valid, ::-1], axis=1)
    widths = right - left
    center = (right + left) * 0.5
    scale = 108 / np.median(widths)
    shape = [
        widths.max() * scale,
        widths.std() * scale,
        np.ptp(center) * scale,
        np.abs(np.diff(center)).max() * scale,
        np.abs(np.diff(widths)).max() * scale,
    ]
    for arr in (
        widths * scale,
        (center - center.mean()) * scale,
        np.median(left) - left,
        right - np.median(right),
    ):
        shape.extend([*_summary(arr), np.abs(np.diff(arr)).max(), np.ptp(arr)])
    # Measure overhang and bumps at both shoulders.
    boundary = np.argmax(mask[head - 30 : head + 20], axis=0)
    for sign in (-1, 1):
        cols = np.rint(np.median(center) + sign * np.arange(33, 49) / scale).astype(int)
        shape.extend(_summary(boundary[np.clip(cols, 1, 198)] - 30))
    end = mask[tip : tip + 12, 42:158]
    cap_width = 115 - np.argmax(end[:, ::-1], axis=1) - np.argmax(end, axis=1)
    cap = np.clip(cap_width * (53 / width), 0, 90)
    return [*shape, *_summary(cap), cap.max(), (head - tip) / width, widths.mean() / width]


def features(gray: np.ndarray) -> np.ndarray | None:
    """Encode only the fixed 530 by 424 gray search window from a native frame."""
    if gray.shape != (530, 424) or gray.dtype != np.uint8:
        return None
    part = _locate(gray)
    if part is None:
        return None
    norm, mask, tip, head = part
    body = slice(tip + 8, head - 12)
    roi = mask[body, 40:160]
    ok = roi.sum(axis=1) > 8
    rows = np.arange(len(ok))
    if ok.sum() < 100:
        return None
    left = np.interp(rows, rows[ok], np.argmax(roi[ok], axis=1)) + 40
    right = 159 - np.interp(rows, rows[ok], np.argmax(roi[ok, ::-1], axis=1))
    middle = (right + left) / 2
    axis = np.polyval(np.polyfit(rows, middle, 1), rows)
    width = float(np.median(right - left))
    if not 25 <= width <= 90:
        return None
    ends = _ends(mask, tip, head, width)
    if ends is None:
        return None
    scale = 53 / width
    pitch, repeats = _repeats(
        [
            (axis - left) * scale,
            (right - axis) * scale,
            (right - left) * scale,
            (middle - axis) * scale,
        ]
    )
    cols = np.rint(axis[:, None] + np.arange(-19, 20)[None, :] / scale).astype(int)
    zone = np.clip(norm[body][rows[:, None], np.clip(cols, 0, 199)], 0, 1)
    values = np.asarray([*repeats, *_grooves(zone, pitch), *ends], np.float32)
    return values if np.isfinite(values).all() else None
