from __future__ import annotations

import ast
import json
import shutil
from pathlib import Path

import pytest

from manufacturing_vision_studio.canonical import sha256_bytes
from manufacturing_vision_studio.e1 import protocol_v2
from manufacturing_vision_studio.e1.diagnostics_v2 import (
    implementation_projection,
    implementation_projection_paths,
    load_candidate_selection,
    verify_dependency_guard,
)
from manufacturing_vision_studio.e1.policy_v2 import DEFAULT_SELECTION_PATH

FROZEN_SELECTION_PATH = Path("configs/evaluation/e1-v2-candidate-selection.json")
CURRENT_DEPENDENCIES = (
    "pyproject.toml",
    "uv.lock",
    "schemas/v1/freecad-export-adapter-manifest.schema.json",
    "schemas/v1.1/analysis-result.schema.json",
    "schemas/v1.1/evaluation-report.schema.json",
    "schemas/v1.1/evidence-bundle-manifest.schema.json",
    "src/manufacturing_vision_studio/__init__.py",
    "src/manufacturing_vision_studio/e1/__init__.py",
    "src/manufacturing_vision_studio/cad_binding.py",
    "src/manufacturing_vision_studio/adapters.py",
)


@pytest.fixture
def isolated_projection(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    root = protocol_v2.PROJECT_ROOT
    for relative in set(implementation_projection_paths()) | set(CURRENT_DEPENDENCIES):
        destination = tmp_path / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(root / relative, destination)
    monkeypatch.setattr(protocol_v2, "PROJECT_ROOT", tmp_path)
    return tmp_path


@pytest.mark.parametrize("relative", CURRENT_DEPENDENCIES)
@pytest.mark.parametrize("operation", ("change", "remove"))
def test_current_dependency_change_is_refused(
    isolated_projection: Path, relative: str, operation: str,
) -> None:
    captured = implementation_projection()
    assert verify_dependency_guard(captured)["passed"] is True
    path = isolated_projection / relative
    if operation == "change":
        path.write_bytes(path.read_bytes() + b"\n")
    else:
        path.unlink()

    report = verify_dependency_guard(captured)

    assert report["passed"] is False
    assert relative in report["mismatched_paths"]


@pytest.mark.parametrize("relative", CURRENT_DEPENDENCIES)
def test_current_projection_cannot_omit_an_unavailable_dependency(
    isolated_projection: Path, relative: str,
) -> None:
    (isolated_projection / relative).unlink()
    with pytest.raises(ValueError, match="implementation projection dependency is missing"):
        implementation_projection()


def test_current_projection_covers_local_imports_and_package_initializers() -> None:
    root = protocol_v2.PROJECT_ROOT
    paths = set(implementation_projection_paths())
    missing: set[str] = set()
    for relative in paths:
        if not relative.endswith(".py"):
            continue
        tree = ast.parse((root / relative).read_bytes())
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                modules = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom) and not node.level and node.module:
                modules = [node.module, *(f"{node.module}.{a.name}" for a in node.names)]
            elif isinstance(node, ast.Assign) and any(
                isinstance(target, ast.Name) and target.id == "_LAZY_EXPORTS"
                for target in node.targets
            ):
                modules = [value[0] for value in ast.literal_eval(node.value).values()]
            else:
                continue
            for module in modules:
                if not module.startswith("manufacturing_vision_studio"):
                    continue
                parts = module.split(".")
                source = "src/" + "/".join(parts) + ".py"
                if (root / source).is_file() and source not in paths:
                    missing.add(source)
                for count in range(1, len(parts) + 1):
                    initializer = "src/" + "/".join(parts[:count]) + "/__init__.py"
                    if (root / initializer).is_file() and initializer not in paths:
                        missing.add(initializer)
    assert missing == set()


def test_current_selection_preserves_frozen_evidence_and_historical_hold() -> None:
    frozen_bytes = FROZEN_SELECTION_PATH.read_bytes()
    frozen = json.loads(frozen_bytes)
    current = load_candidate_selection(DEFAULT_SELECTION_PATH).as_record()
    assert sha256_bytes(frozen_bytes) == (
        "92d3a2f86645a4d0fc33cfc39b769c6d2c4234383c7f132e803c449c7a66f2f3"
    )
    assert DEFAULT_SELECTION_PATH.resolve() != FROZEN_SELECTION_PATH.resolve()
    assert current["outcome"] == "HOLD"
    assert current["selected_candidate_id"] is None
    assert current["audit_evidence_status"] == "UNVERIFIED"
    assert current["candidates"] == frozen["candidates"]
    current_evidence = current["audit_evidence"]
    frozen_evidence = frozen["audit_evidence"]
    for name in ("comparison_inputs", "candidate_evidence", "execution_dependency_guard"):
        assert current_evidence[name] == frozen_evidence[name]
    for name in ("baseline", "trust", "history"):
        assert current_evidence["current_audits"][name] == frozen_evidence["current_audits"][name]
    for name, value in frozen_evidence["provenance"].items():
        if name != "current_audit_projection_sha256":
            assert current_evidence["provenance"][name] == value
    assert set(CURRENT_DEPENDENCIES) <= {
        row["path"] for row in current["implementation_projection"]
    }
    with pytest.raises(ValueError, match="implementation projection changed"):
        load_candidate_selection(FROZEN_SELECTION_PATH)
