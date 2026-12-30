"""Evaluate original M2 BODY files locally. Print aggregates only."""

import argparse
import json
from pathlib import Path

from manufacturing_vision_studio.experimental.m2_body import study


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("body", type=Path, help="External BODY directory containing Train and Test")
    parser.add_argument(
        "--extra", action="store_true", help="Also assess six simulated camera changes"
    )
    args = parser.parse_args()
    if args.body.resolve().is_relative_to(Path(__file__).resolve().parents[3]):
        parser.error("Use the publisher's original data outside this repository")
    try:
        print(json.dumps(study(args.body, extra=args.extra), indent=2, allow_nan=False))
    except (OSError, ValueError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
