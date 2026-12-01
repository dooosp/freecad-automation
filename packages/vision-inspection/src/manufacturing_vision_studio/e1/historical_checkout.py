"""Reconstruct the original E1 study from the containing repository's Git objects."""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

PACKAGE = Path(__file__).resolve().parents[3]
SOURCE_COMMIT = "932fd7c283514cc3a11415281a9357c665a686c6"
STUDY_BASE = "9fd6d0c600206083fde4fafc874e0226b5df60b3"
TAG_OBJECT = "67bd8af8d6bfdbcb5ff2654fd37b797dc7c75f3d"
TAG_FILE = "docs/evaluation/history/vision-v0.1.0.tag"
HISTORY = "configs/evaluation/e1-v1-history-integrity.json"


def git(root: Path, *args: str, payload: bytes | None = None) -> bytes:
    environment = {
        "PATH": os.defpath,
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_NO_REPLACE_OBJECTS": "1",
        "GIT_NO_LAZY_FETCH": "1",
        "GIT_ALLOW_PROTOCOL": "",
        "GIT_TERMINAL_PROMPT": "0",
        "LC_ALL": "C",
    }
    process = subprocess.run(
        ["git", "-c", "core.hooksPath=" + os.devnull, "-C", str(root), *args],
        input=payload,
        capture_output=True,
        env=environment,
    )
    if process.returncode:
        raise ValueError(f"git {args[0]} failed: {os.fsdecode(process.stderr).strip()}")
    return process.stdout


def verify_imported_evidence(package: Path, checkout: Path) -> None:
    """Bind the evidence shipped in FreeCAD to the pinned original tree before replay."""
    inventory = json.loads((checkout / HISTORY).read_bytes())
    paths = {entry["path"] for entry in inventory["artifacts"]}
    for pattern in (
        "configs/evaluation/*.json",
        "schemas/e1-*.json",
        "docs/evaluation/negative-results/*.txt",
    ):
        paths.update(p.relative_to(checkout).as_posix() for p in checkout.glob(pattern))
    for relative in sorted(paths):
        imported = package / relative
        original = checkout / relative
        if (
            imported.resolve() != package.resolve() / relative
            or not imported.is_file()
            or imported.stat().st_size != original.stat().st_size
            or imported.read_bytes() != original.read_bytes()
        ):
            raise ValueError(f"imported historical evidence differs from original: {relative}")


def prepare_checkout(destination: Path, *, package: Path = PACKAGE) -> None:
    """Create a new independent historical repository, never modifying the source refs."""
    try:
        git(package, "merge-base", "--is-ancestor", SOURCE_COMMIT, "HEAD")
    except ValueError as exc:
        raise ValueError(f"E1 replay requires full local history with {SOURCE_COMMIT}") from exc
    destination.mkdir(mode=0o700, parents=True, exist_ok=False)
    git(destination, "init", "--quiet", "--template=")
    # Pack only the objects reachable from this source commit. A local clone or
    # repack using alternates can also copy unrelated histories from a shared pack.
    pack = git(
        package,
        "pack-objects",
        "--stdout",
        "--revs",
        "--no-use-bitmap-index",
        payload=(SOURCE_COMMIT + "\n").encode("ascii"),
    )
    git(destination, "index-pack", "--stdin", payload=pack)
    # The upstream annotated tag is not a commit ancestor. Authenticate its original
    # Git serialization before installing its name in this private repository only.
    tag = (
        git(
            destination,
            "hash-object",
            "-w",
            "-t",
            "tag",
            "--stdin",
            payload=(package / TAG_FILE).read_bytes(),
        )
        .decode()
        .strip()
    )
    if tag != TAG_OBJECT:
        raise ValueError("original annotated Vision tag object changed")
    git(destination, "update-ref", "refs/tags/v0.1.0", TAG_OBJECT)
    git(destination, "update-ref", "refs/heads/codex/e1-v2-scale-feature-remediation", STUDY_BASE)
    git(destination, "checkout", "--quiet", "--detach", SOURCE_COMMIT)
    verify_imported_evidence(package, destination)


def frozen_python(
    checkout: Path, target: str | Path, *args: str
) -> subprocess.CompletedProcess[str]:
    """Import from the original checkout with the caller's locked Python environment."""
    bootstrap = """\
import runpy
import sys
from pathlib import Path

sys.path.insert(0, str(Path.cwd() / 'src'))
target = sys.argv.pop(1)
sys.argv[0] = target
if Path(target).is_absolute():
    runpy.run_path(target, run_name='__main__')
else:
    runpy.run_module(target, run_name='__main__', alter_sys=True)
"""
    return subprocess.run(
        [sys.executable, "-I", "-c", bootstrap, str(target), *args],
        cwd=checkout,
        text=True,
        check=False,
    )


def verify_snapshot(*, restore_inputs: bool) -> int:
    root = Path.cwd().resolve()
    if git(root, "rev-parse", "HEAD").decode().strip() != SOURCE_COMMIT or git(
        root, "status", "--porcelain", "--untracked-files=all"
    ):
        raise ValueError("historical verification requires the clean pinned source commit")

    from manufacturing_vision_studio.canonical import canonical_json_bytes, sha256_bytes
    from manufacturing_vision_studio.e1.diagnostics_v2 import (
        _decode_embedded_candidate_artifact,
        load_candidate_selection,
        verify_candidate_selection_audit,
    )
    from manufacturing_vision_studio.e1.protocol_v2 import PROJECT_ROOT
    from manufacturing_vision_studio.e1.study_protocol_v2 import load_study_protocol_v2
    from manufacturing_vision_studio.e1.study_retention_v2 import verify_historical_hold

    if root != PROJECT_ROOT:
        raise ValueError("historical verifier did not load its own implementation")
    protocol = load_study_protocol_v2()
    history = verify_historical_hold(protocol)
    path = Path("configs/evaluation/e1-v2-candidate-selection.json")
    selection = load_candidate_selection(path)
    verify_candidate_selection_audit(path)
    if restore_inputs:
        evidence = selection.as_record()["audit_evidence"]
        if not isinstance(evidence, dict):
            raise ValueError("missing candidate audit evidence")
        provenance = evidence["provenance"]
        target = Path("data/e1-v2-development")
        target.mkdir(parents=True, exist_ok=False)
        for candidate in ("A", "B"):
            expected = protocol.source_hashes[f"candidate_{candidate.lower()}_raw_sha256"]
            document = _decode_embedded_candidate_artifact(
                provenance["embedded_candidate_artifacts"][candidate],
                expected_sha256=expected,
            )
            payload = canonical_json_bytes(document) + b"\n"
            if sha256_bytes(payload) != expected:
                raise ValueError(f"retained candidate {candidate} differs from its original bytes")
            (target / f"candidate-{candidate.lower()}.json").write_bytes(payload)
    full = json.loads(Path("docs/evaluation/results/e1-full-v0.2.0-hold.json").read_bytes())
    if (
        full["verdict"],
        full["evaluation_status"],
        full["test"]["executed"],
        full["test"]["inference_case_count"],
    ) != ("HOLD", "CALIBRATION_HOLD", False, 0):
        raise ValueError("retained full-profile result changed")
    print(
        json.dumps(
            {
                "source_commit": SOURCE_COMMIT,
                "selection": history.as_record(),
                "full_status": full["evaluation_status"],
                "full_test_cases": full["test"]["inference_case_count"],
                "phase0_inputs_restored": restore_inputs,
            },
            sort_keys=True,
        )
    )
    return 0


def main() -> int:
    if sys.argv[1:] in (["--verify-snapshot"], ["--restore-inputs"]):
        return verify_snapshot(restore_inputs=sys.argv[1] == "--restore-inputs")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--prepare",
        type=Path,
        metavar="NEW_DIRECTORY",
        help="keep a standalone checkout and restore the verified Phase 0 inputs",
    )
    args = parser.parse_args()
    # This driver is outside the historical tree. The worker imports only its
    # original package, after the isolated interpreter has selected its src/.
    try:
        destination = args.prepare
        if destination is not None:
            destination = destination.absolute()
            if os.path.lexists(destination):
                raise FileExistsError(f"destination already exists: {destination}")
            destination.parent.mkdir(parents=True, exist_ok=True)
        staging_parent = destination.parent if destination is not None else None
        with tempfile.TemporaryDirectory(prefix="mvs-e1-", dir=staging_parent) as temp:
            checkout = Path(temp) / "source"
            prepare_checkout(checkout)
            mode = "--restore-inputs" if destination is not None else "--verify-snapshot"
            status = frozen_python(checkout, Path(__file__).resolve(), mode).returncode
            if status == 0 and destination is not None:
                # Reserve the name only after verification. POSIX rename then
                # publishes the whole checkout over our own empty directory.
                destination.mkdir(mode=0o700)
                checkout.rename(destination)
            return status
    except (OSError, ValueError) as exc:
        parser.exit(1, f"E1 history unavailable: {exc}\n")


if __name__ == "__main__":
    raise SystemExit(main())
