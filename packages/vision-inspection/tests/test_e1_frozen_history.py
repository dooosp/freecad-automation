import shutil
from pathlib import Path

import pytest

from manufacturing_vision_studio.e1.historical_checkout import (
    HISTORY,
    PACKAGE,
    SOURCE_COMMIT,
    TAG_OBJECT,
    frozen_python,
    git,
    prepare_checkout,
    verify_imported_evidence,
    verify_snapshot,
)


def test_original_candidate_audit_contracts(frozen_e1_checkout: Path) -> None:
    # The live CAD registry is a different implementation. Run every original
    # positive and tamper case using the code whose bytes the selection attests.
    cases = Path(__file__).with_name("e1_frozen_candidate_cases.py").resolve()
    assert (
        frozen_python(frozen_e1_checkout, "pytest", "--noconftest", "-q", str(cases)).returncode
        == 0
    )


def test_original_history_is_independent_of_checkout_location(frozen_e1_checkout: Path) -> None:
    assert git(frozen_e1_checkout, "rev-parse", "HEAD").decode().strip() == SOURCE_COMMIT
    assert git(frozen_e1_checkout, "rev-parse", "v0.1.0^{tag}").decode().strip() == TAG_OBJECT
    assert not (frozen_e1_checkout / ".git/objects/info/alternates").exists()
    assert git(frozen_e1_checkout, "remote") == b""
    reachable = git(frozen_e1_checkout, "rev-list", "--objects", "--no-object-names", SOURCE_COMMIT)
    stored = git(
        frozen_e1_checkout, "cat-file", "--batch-all-objects", "--batch-check=%(objectname)"
    )
    assert set(stored.splitlines()) == set(reachable.splitlines()) | {TAG_OBJECT.encode()}


def test_replay_refuses_altered_imported_protocol(tmp_path: Path, frozen_e1_checkout: Path) -> None:
    for directory in ("configs", "schemas", "docs/evaluation", "docs/releases"):
        shutil.copytree(PACKAGE / directory, tmp_path / directory)
    inventory = tmp_path / HISTORY
    inventory.write_bytes(inventory.read_bytes() + b"\n")
    with pytest.raises(ValueError, match=HISTORY):
        verify_imported_evidence(tmp_path, frozen_e1_checkout)


def test_replay_requires_reachable_original_commit_and_fresh_directory(tmp_path: Path) -> None:
    git(tmp_path, "init", "--quiet", "--template=")
    with pytest.raises(ValueError, match="requires full local history"):
        prepare_checkout(tmp_path / "missing", package=tmp_path)
    assert not (tmp_path / "missing").exists()
    with pytest.raises(FileExistsError):
        prepare_checkout(tmp_path)


def test_replay_rejects_modified_frozen_source_before_importing_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    checkout = tmp_path / "source"
    prepare_checkout(checkout)
    modified = checkout / "src/manufacturing_vision_studio/e1/study_runner_v2.py"
    modified.write_bytes(modified.read_bytes() + b"\n")
    monkeypatch.chdir(checkout)
    with pytest.raises(ValueError, match="clean pinned source commit"):
        verify_snapshot(restore_inputs=False)
