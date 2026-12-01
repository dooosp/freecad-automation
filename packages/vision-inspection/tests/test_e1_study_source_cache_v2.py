from __future__ import annotations

import ast
import os
from collections.abc import Iterator
from dataclasses import fields, is_dataclass, replace
from enum import Enum
from pathlib import Path
from types import MappingProxyType

import pytest
from test_e1_study_dependency_guard_v2 import FEATURE_MAPPING_PATH, _complete_repo, _git

from manufacturing_vision_studio.e1 import study_retention_v2 as retention
from manufacturing_vision_studio.e1.study_protocol_v2 import load_study_protocol_v2


@pytest.fixture(autouse=True)
def clear_source_cache() -> Iterator[None]:
    # The conditional lets the behavioral reuse test expose the uncached baseline.
    cache = getattr(retention, "_cached_analyze_projected_source", None)
    if cache is not None:
        cache.cache_clear()
    yield
    if cache is not None:
        cache.cache_clear()


def test_identical_scan_reuses_analysis_and_matches_cold_report(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    protocol = load_study_protocol_v2()
    repo = _complete_repo(tmp_path, protocol)
    original = retention._SourceFlowAnalyzer.analyze
    analyzed: list[str] = []

    def count_analysis(
        analyzer: retention._SourceFlowAnalyzer, tree: ast.Module,
    ) -> retention._ModuleFlowResult:
        analyzed.append(analyzer.source_module)
        return original(analyzer, tree)

    monkeypatch.setattr(retention._SourceFlowAnalyzer, "analyze", count_analysis)
    cold = retention.scan_study_dependencies(protocol, repo_root=repo)
    cold_modules = tuple(analyzed)
    assert cold_modules
    warm = retention.scan_study_dependencies(protocol, repo_root=repo)
    assert tuple(analyzed) == cold_modules
    assert warm == cold
    retention._cached_analyze_projected_source.cache_clear()
    repeated_cold = retention.scan_study_dependencies(protocol, repo_root=repo)
    assert tuple(analyzed) == cold_modules + cold_modules
    assert repeated_cold == warm


def test_same_length_same_mtime_source_mutation_still_fails_closed(tmp_path: Path) -> None:
    protocol = load_study_protocol_v2()
    repo = _complete_repo(tmp_path, protocol)
    path = repo / FEATURE_MAPPING_PATH
    original = path.read_bytes()
    safe = b"\ndef cached_guard_probe():\n    value = 1\n    return value\n"
    forbidden = b"\ndef cached_guard_probe():\n    return eval('1')\n"
    forbidden += b" " * (len(safe) - len(forbidden))
    assert len(safe) == len(forbidden)
    path.write_bytes(original + safe)
    retention.scan_study_dependencies(protocol, repo_root=repo)
    metadata = path.stat()
    path.write_bytes(original + forbidden)
    os.utime(path, ns=(metadata.st_atime_ns, metadata.st_mtime_ns))
    assert path.stat().st_size == metadata.st_size
    assert path.stat().st_mtime_ns == metadata.st_mtime_ns
    for _ in range(2):
        with pytest.raises(retention.StudyRetentionError, match="executable-code"):
            retention.scan_study_dependencies(protocol, repo_root=repo)


def test_known_module_context_changes_resolution_of_identical_bytes() -> None:
    source = b"from manufacturing_vision_studio.e1 import cache_probe\n"
    known = frozenset({
        "manufacturing_vision_studio", "manufacturing_vision_studio.e1",
        "manufacturing_vision_studio.e1.domain",
    })
    missing = retention._analyze_projected_source(
        source, "probe.py", "cache_probe", known, known,
    )
    assert missing.facts.closure_errors
    target = "manufacturing_vision_studio.e1.cache_probe"
    resolved = retention._analyze_projected_source(
        source, "probe.py", "cache_probe", known | {target}, known,
    )
    assert not resolved.facts.closure_errors
    assert target in {reference.target for reference in resolved.facts.references}


def test_projected_module_context_rechecks_identical_initializer_bytes() -> None:
    protocol = load_study_protocol_v2()
    projected = frozenset(retention._projected_modules(protocol.implementation_projection_paths()))
    filename = "src/manufacturing_vision_studio/__init__.py"
    source = (retention.PROJECT_ROOT / filename).read_bytes()
    accepted = retention._analyze_projected_source(
        source, filename, "manufacturing_vision_studio", projected, projected,
    )
    assert not accepted.facts.closure_errors
    with pytest.raises(retention.StudyRetentionError, match="lazy target is not projected"):
        retention._analyze_projected_source(
            source, filename, "manufacturing_vision_studio", projected,
            projected - {"manufacturing_vision_studio.registry"},
        )


def test_source_module_context_changes_diagnostics_for_identical_bytes() -> None:
    source = b"eval('1')\n"
    first = retention._analyze_projected_source(
        source, "probe.py", "cache_probe.first", frozenset(), frozenset(),
    )
    second = retention._analyze_projected_source(
        source, "probe.py", "cache_probe.second", frozenset(), frozenset(),
    )
    assert first.facts.closure_errors != second.facts.closure_errors
    assert all("cache_probe.first:" in error for error in first.facts.closure_errors)
    assert all("cache_probe.second:" in error for error in second.facts.closure_errors)


def test_relative_filename_context_reaches_parser_on_cache_miss(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    original = ast.parse
    filenames: list[str] = []

    def record_parse(source: bytes, *, filename: str) -> ast.Module:
        filenames.append(filename)
        return original(source, filename=filename)

    monkeypatch.setattr(retention.ast, "parse", record_parse)
    source = b"VALUE = 1\n"
    for filename in ("first.py", "first.py", "second.py"):
        retention._analyze_projected_source(
            source, filename, "cache_probe", frozenset(), frozenset(),
        )
    assert filenames == ["first.py", "second.py"]


@pytest.mark.parametrize("mutation", ["remove", "untrack"])
def test_warm_analysis_does_not_bypass_file_membership_checks(
    tmp_path: Path, mutation: str,
) -> None:
    protocol = load_study_protocol_v2()
    repo = _complete_repo(tmp_path, protocol)
    retention.scan_study_dependencies(protocol, repo_root=repo)
    if mutation == "remove":
        (repo / FEATURE_MAPPING_PATH).unlink()
        expected = "missing projected paths"
    else:
        _git(repo, "rm", "--cached", FEATURE_MAPPING_PATH.as_posix())
        expected = "untracked projected paths"
    with pytest.raises(retention.StudyRetentionError, match=expected):
        retention.scan_study_dependencies(protocol, repo_root=repo)


def test_warm_analysis_rebuilds_non_python_projection_digest(tmp_path: Path) -> None:
    protocol = load_study_protocol_v2()
    repo = _complete_repo(tmp_path, protocol)
    cold = retention.scan_study_dependencies(protocol, repo_root=repo)
    path = repo / "pyproject.toml"
    path.write_bytes(path.read_bytes() + b"\n")
    warm = retention.scan_study_dependencies(protocol, repo_root=repo)
    assert cold.edges == warm.edges
    assert cold.direct_import_allowlist == warm.direct_import_allowlist
    assert cold.projection_sha256 != warm.projection_sha256


def test_warm_analysis_reruns_direct_allowlist_authorization(tmp_path: Path) -> None:
    protocol = load_study_protocol_v2()
    repo = _complete_repo(tmp_path, protocol)
    retention.scan_study_dependencies(protocol, repo_root=repo)
    allowlist = dict(protocol.direct_import_allowlist())
    allowlist["study_inference_v2"] = ()
    changed = replace(protocol, _direct_import_allowlist=MappingProxyType(allowlist))
    with pytest.raises(retention.StudyRetentionError, match="direct import allowlist mismatch"):
        retention.scan_study_dependencies(changed, repo_root=repo)


def test_cache_evicts_old_results_without_changing_analysis() -> None:
    source = b"VALUE = 1\n"
    first = retention._analyze_projected_source(
        source, "probe.py", "cache_probe.0", frozenset(), frozenset(),
    )
    for index in range(1, 65):
        retention._analyze_projected_source(
            source, "probe.py", f"cache_probe.{index}", frozenset(), frozenset(),
        )
    cache = retention._cached_analyze_projected_source
    assert cache.cache_info().maxsize == 64
    assert cache.cache_info().currsize == 64
    repeated = retention._analyze_projected_source(
        source, "probe.py", "cache_probe.0", frozenset(), frozenset(),
    )
    assert repeated == first
    assert repeated is not first
    assert cache.cache_info().currsize == 64


@pytest.mark.parametrize("extra_bytes", [0, 1])
def test_payload_admission_boundary_preserves_results(extra_bytes: int) -> None:
    source = b"VALUE = 1\n#"
    source += b" " * (512 * 1024 + extra_bytes - len(source))
    first = retention._analyze_projected_source(
        source, "probe.py", "cache_probe", frozenset(), frozenset(),
    )
    repeated = retention._analyze_projected_source(
        source, "probe.py", "cache_probe", frozenset(), frozenset(),
    )
    assert repeated == first
    if extra_bytes:
        assert repeated is not first
        assert retention._cached_analyze_projected_source.cache_info().currsize == 0
    else:
        assert repeated is first
        assert retention._cached_analyze_projected_source.cache_info().currsize == 1


@pytest.mark.parametrize("context", ["known", "projected"])
def test_oversized_module_context_bypasses_cache_with_identical_analysis(context: str) -> None:
    source = b"VALUE = 1\n"
    oversized = frozenset(f"manufacturing_vision_studio.cache_probe_{i}" for i in range(257))
    known = oversized if context == "known" else frozenset()
    projected = oversized if context == "projected" else frozenset()
    expected = retention._analyze_projected_source_uncached(
        source, "probe.py", "cache_probe", known, projected,
    )
    first = retention._analyze_projected_source(
        source, "probe.py", "cache_probe", known, projected,
    )
    repeated = retention._analyze_projected_source(
        source, "probe.py", "cache_probe", known, projected,
    )
    assert repeated == first == expected
    assert repeated is not first
    assert retention._cached_analyze_projected_source.cache_info().currsize == 0


def test_cached_result_contains_only_immutable_ast_free_values() -> None:
    result = retention._analyze_projected_source(
        b"VALUE = 1\ndef probe():\n    return VALUE\n", "probe.py", "cache_probe",
        frozenset(), frozenset(),
    )

    def verify_immutable(value: object) -> None:
        assert not isinstance(value, (ast.AST, retention._SourceFlowAnalyzer, dict, list, set))
        if is_dataclass(value):
            assert type(value).__dataclass_params__.frozen
            for member in fields(value):
                verify_immutable(getattr(value, member.name))
        elif isinstance(value, (tuple, frozenset)):
            for member in value:
                verify_immutable(member)
        else:
            assert value is None or isinstance(value, (str, int, float, bool, Enum))

    verify_immutable(result)
