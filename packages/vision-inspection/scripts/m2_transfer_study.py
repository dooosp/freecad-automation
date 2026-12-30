"""Fit both M2 BODY models locally and print aggregate paired results only."""

import argparse
import json
from pathlib import Path

from manufacturing_vision_studio.experimental.m2_transfer import study


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("body", type=Path, help="External BODY directory with Train and Test")
    parser.add_argument("--workers", type=int, default=1, choices=range(1, 9))
    parser.add_argument(
        "--extended",
        action="store_true",
        help="Add six mixed transformations and a separate Train-only brightness split",
    )
    args = parser.parse_args()
    if args.body.resolve().is_relative_to(Path(__file__).resolve().parents[3]):
        parser.error("Keep publisher data outside this repository")
    try:
        result = study(args.body, args.workers, extended=args.extended)
        print(json.dumps(result, indent=2, allow_nan=False))
    except (ValueError, OSError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
