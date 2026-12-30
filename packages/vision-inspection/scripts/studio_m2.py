"""Fit Studio's local M2 models or check the saved models against BODY V2."""

import argparse
import json
import os
from collections import Counter
from pathlib import Path
from typing import Any

from manufacturing_vision_studio.canonical import canonical_json_hash, sha256_bytes
from manufacturing_vision_studio.errors import UnsafeInputError
from manufacturing_vision_studio.experimental import m2_studio
from manufacturing_vision_studio.experimental.m2_body import images

PACKAGE = Path(__file__).resolve().parents[1]
# Same digest convention as Train, used only by the explicit test replay.
TEST_SHA256 = "bf58b8be62f7660975331892ae749ef44dc99d4faa42c1be19543184a72786ab"


def verify(body: Path, data_dir: Path) -> dict[str, Any]:
    models, digest = m2_studio.load(data_dir)
    results = PACKAGE / "docs/evaluation/results"
    study = json.loads((results / "vision-m2.json").read_bytes())["m2"]
    risk = json.loads((results / "review-risk.json").read_bytes())["rows"]
    original = study["conditions"]["original"]
    policy = next(row for row in risk if row["condition"] == "original")
    fingerprints = []
    counts: Counter[str] = Counter()
    for rgb, ng in images(body, "Test"):
        fingerprints.append((sha256_bytes(rgb.tobytes()), ng))
        reply = m2_studio.compare(rgb, models)
        route = reply["route"]
        counts["fallback"] += int(reply["fallback"])
        if route in ("needs_review", "second_look"):
            counts["review"] += 1
        if route == "no_alert" and ng:
            counts["remaining"] += 1
        if route == "needs_review":
            counts["review_ng" if ng else "review_ok"] += 1
            continue
        old = reply["v26_votes"] > reply["v26_cutoff"]
        new = route == "alert"
        if old and not new:
            counts["lost" if ng else "corrected"] += 1
        if new and not old:
            counts["recovered" if ng else "introduced"] += 1
        if new:
            counts["tp" if ng else "fp"] += 1
        else:
            counts["fn" if ng else "tn"] += 1
    if canonical_json_hash(sorted(fingerprints)) != TEST_SHA256:
        raise ValueError("Test pixels or class labels differ from M2 BODY V2")
    expected = {
        **{k: original[k] for k in ("fallback", "lost", "corrected", "recovered", "introduced")},
        **{k: original["v27"][k] for k in ("tp", "fp", "fn", "tn", "review_ng", "review_ok")},
        **{k: policy[k] for k in ("review", "remaining")},
    }
    if any(counts[k] != value for k, value in expected.items()):
        raise ValueError(f"Saved model comparison differs from reference: {dict(counts)}")
    return {
        "protocol": m2_studio.PROTOCOL,
        "configuration_sha256": digest,
        "test_sha256": TEST_SHA256,
        "test_photos": len(fingerprints),
        "matches_published_pairs": True,
        "v27": {key: counts[key] for key in ("tp", "fp", "fn", "tn", "review_ng", "review_ok")},
        "paired": {
            k: counts[k] for k in ("fallback", "lost", "corrected", "recovered", "introduced")
        },
        "second_look_simulation": {k: counts[k] for k in ("review", "remaining")},
        "physical_evidence": False,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["prepare", "verify"])
    parser.add_argument("body", type=Path, help="External M2 BODY V2 folder")
    parser.add_argument(
        "--workers", type=int, default=4, choices=range(1, 9), help="Preparation only"
    )
    args = parser.parse_args()
    if args.body.resolve().is_relative_to(PACKAGE.parents[1]):
        parser.error("Keep publisher data outside the FreeCAD repository")
    data_dir = Path(os.environ.get("MVS_DATA_DIR") or PACKAGE / "data")
    try:
        result = (
            m2_studio.prepare(args.body, data_dir, args.workers)
            if args.action == "prepare"
            else verify(args.body, data_dir)
        )
        print(json.dumps(result, indent=2, allow_nan=False))
    except (ValueError, OSError, UnsafeInputError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
