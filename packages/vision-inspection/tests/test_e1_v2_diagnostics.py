from __future__ import annotations

import copy
import json
from collections import Counter
from dataclasses import replace
from pathlib import Path

import pytest

from manufacturing_vision_studio.e1.diagnostics_v2 import (
    CandidateEvaluationRecord,
    _restore_exact_frozen_bound,
    build_scale_diagnostic_matrix,
    compare_candidates,
    declared_evaluation_seeds,
    implementation_projection_paths,
    load_candidate_selection,
    run_development_trust_audit,
    run_v0_1_baseline_audit,
    select_candidate,
    verify_dependency_guard,
    verify_determinism_evidence,
)
from manufacturing_vision_studio.e1.domain import CadRevision, ViewId
from manufacturing_vision_studio.e1.domain_v2 import EvaluationScope
from manufacturing_vision_studio.e1.generator_v2 import E1V2Generator
from manufacturing_vision_studio.e1.protocol_v2 import load_e1_v2_protocol


def test_scale_matrix_covers_revisions_views_and_preregistered_scales() -> None:
    plans = build_scale_diagnostic_matrix(load_e1_v2_protocol())
    assert len(plans) == 108
    assert [plan.seed for plan in plans] == list(range(800000, 800108))
    evaluation_seeds = declared_evaluation_seeds(load_e1_v2_protocol())
    assert not ({plan.seed for plan in plans} & evaluation_seeds)
    primary = [plan for plan in plans if plan.combination == "scale_only"]
    assert {(p.cad_revision, p.view_id, p.scale_delta) for p in primary} == {
        (revision, view, scale)
        for revision in CadRevision
        for view in ViewId
        for scale in (-0.020, -0.015, -0.010, -0.005, 0.005, 0.010, 0.015, 0.020)
    }


def test_combined_diagnostics_are_endpoint_balanced_and_defects_rotate() -> None:
    plans = build_scale_diagnostic_matrix(load_e1_v2_protocol())
    assert Counter(plan.combination for plan in plans) == {
        "scale_only": 48,
        "scale_translation": 12,
        "scale_rotation": 12,
        "scale_exposure": 12,
        "scale_medium_defect": 12,
        "scale_high_defect": 12,
    }
    for combination in (
        "scale_translation",
        "scale_rotation",
        "scale_exposure",
        "scale_medium_defect",
        "scale_high_defect",
    ):
        block = [plan for plan in plans if plan.combination == combination]
        assert {(p.cad_revision, p.view_id, p.scale_delta) for p in block} == {
            (revision, view, scale)
            for revision in CadRevision
            for view in ViewId
            for scale in (-0.02, 0.02)
        }
    for severity in ("MEDIUM", "HIGH"):
        block = [plan for plan in plans if plan.defect_severity == severity]
        assert Counter(plan.defect_type for plan in block) == {
            "blocked_hole": 2,
            "burr": 2,
            "edge_chip": 2,
            "hole_geometry_deviation": 2,
            "scratch": 2,
            "stain": 2,
        }


def _candidate(candidate_id: str, **overrides: object) -> CandidateEvaluationRecord:
    values: dict[str, object] = {
        "candidate_id": candidate_id,
        "determinism_verified": True,
        "dependency_guard_passed": True,
        "work_cap_passed": True,
        "development_gates_passed": True,
        "medium_high_defect_recall": 1.0,
        "trust_verified": True,
        "v0_1_regression_verified": True,
        "maximum_diagnostic_truth_recall_drop": 0.0,
        "diagnostic_median_dice_drop": 0.0,
        "development_nuisance_false_positives": 0,
        "medium_high_defect_false_negatives": 0,
        "affected_feature_mapping_errors": 0,
        "positive_case_median_dice": 1.0,
        "median_post_normalization_objective": 0.0,
        "worst_case_candidate_pixels": 1,
    }
    values.update(overrides)
    return CandidateEvaluationRecord(**values)  # type: ignore[arg-type]


def test_selection_rejects_work_cap_or_gate_failure_before_ranking() -> None:
    record = select_candidate(
        [
            _candidate("A", work_cap_passed=False),
            _candidate("B", development_nuisance_false_positives=1),
        ]
    )
    assert record.selected_candidate_id == "B"
    assert record.candidates[0].rejection_reasons == ("WORK_CAP_EXCEEDED",)


def test_selection_tie_prefers_candidate_a_and_runtime_is_not_ranked() -> None:
    record = select_candidate(
        [
            _candidate("B", runtime_p95_ns=1),
            _candidate("A", runtime_p95_ns=10**18),
        ]
    )
    assert record.selected_candidate_id == "A"


def test_implementation_projection_is_sorted_duplicate_free_and_cycle_free() -> None:
    paths = implementation_projection_paths()
    assert paths == tuple(sorted(set(paths)))
    assert "src/manufacturing_vision_studio/e1/policy_v2.py" in paths
    assert "src/manufacturing_vision_studio/e1/model.py" in paths
    assert "src/manufacturing_vision_studio/model.py" in paths
    assert "schemas/e1-candidate-selection.v2.json" in paths
    assert "configs/evaluation/e1-v2-candidate-selection.json" not in paths
    assert not any(path.startswith("tests/") for path in paths)


def test_projection_binds_every_history_integrity_input_and_executable_gate() -> None:
    paths = set(implementation_projection_paths())
    assert {
        "configs/evaluation/e1-v1-history-integrity.json",
        "schemas/e1-case-manifest.v1.json",
        "schemas/e1-evaluation-result.v1.json",
        "schemas/e1-threshold-lock.v1.json",
        "docs/evaluation/results/e1-mini-v0.2.0-hold.json",
        "docs/evaluation/results/e1-full-v0.2.0-hold.json",
        "docs/releases/v0.2.0/E1_HOLD.md",
        "docs/releases/v0.1.0/evidence-bundle.zip",
        "docs/evaluation/results/v0.1.0-synthetic.json",
        "src/manufacturing_vision_studio/e1/baseline.py",
        "src/manufacturing_vision_studio/e1/trust_boundaries.py",
    } <= paths


def test_dependency_guard_fails_when_one_required_binding_is_absent() -> None:
    paths = implementation_projection_paths()
    incomplete = tuple((path, "0" * 64) for path in paths[1:])
    evidence = verify_dependency_guard(incomplete)
    assert evidence["passed"] is False
    assert paths[0] in evidence["missing_paths"]


def test_determinism_requires_two_complete_case_projections() -> None:
    one_run = (({"case_id": "case-001", "result_sha256": "a" * 64},),)
    evidence = verify_determinism_evidence(one_run, expected_case_ids=("case-001",))
    assert evidence == {
        "passed": False,
        "protocol": "two_complete_ordered_result_projections_v2",
        "run_count": 1,
        "expected_case_count": 1,
        "reason": "TWO_COMPLETE_RUNS_REQUIRED",
        "projection_sha256": [],
    }


def test_bound_recovery_requires_flag_and_one_unique_8_decimal_match() -> None:
    lower = 1 / 1.02
    restored, evidence = _restore_exact_frozen_bound(
        0.98039216,
        boundary_flag=True,
        bounds=(lower, 1 / 0.98),
        identifiers=("lower", "upper"),
        representations=("1/1.02", "1/0.98"),
    )
    assert restored == lower
    assert evidence is not None
    assert evidence["bound_identifier"] == "lower"
    unchanged, absent = _restore_exact_frozen_bound(
        0.98039216,
        boundary_flag=False,
        bounds=(lower, 1 / 0.98),
        identifiers=("lower", "upper"),
        representations=("1/1.02", "1/0.98"),
    )
    assert unchanged == 0.98039216
    assert absent is None
    with pytest.raises(ValueError, match="unique frozen bound"):
        _restore_exact_frozen_bound(
            1.0,
            boundary_flag=True,
            bounds=(1.000000001, 1.000000002),
            identifiers=("lower", "upper"),
            representations=("lower", "upper"),
        )


def test_development_trust_audit_runs_real_fail_closed_handlers(tmp_path) -> None:
    generator = E1V2Generator()
    plans = generator.plan_cases(EvaluationScope.DEVELOPMENT)
    report = run_development_trust_audit(plans, tmp_path / "trust")
    assert report["scenario_count"] == 6
    assert report["publication_count"] == 0
    assert report["all_passed"] is True
    assert [item["actual_error_code"] for item in report["results"]] == [
        "REVISION_MISMATCH",
        "SCHEMA_INVALID",
        "SCHEMA_INVALID",
        "MISSING_REFERENCE",
        "IMAGE_DECODE_FAILED",
        "UNSAFE_PATH",
    ]


@pytest.mark.parametrize("variable", ["MVS_DATA_DIR", "MVS_SCHEMA_DIR"])
def test_baseline_audit_rejects_path_overrides(monkeypatch, variable) -> None:
    monkeypatch.setenv(variable, "/tmp/untrusted-audit-override")
    with pytest.raises(ValueError, match="rejects environment overrides"):
        run_v0_1_baseline_audit()


@pytest.mark.parametrize(
    "mutation",
    ["reimport_rate", "check", "reordered_paths", "missing_path", "extra_path"],
)
def test_explicit_baseline_verification_requires_the_complete_exact_report(mutation) -> None:
    import manufacturing_vision_studio.e1.diagnostics_v2 as diagnostics

    document = json.loads(Path("configs/evaluation/e1-v2-candidate-selection.json").read_text())
    baseline = copy.deepcopy(document["audit_evidence"]["current_audits"]["baseline"])
    if mutation == "reimport_rate":
        baseline["bundle_verify_reimport_rate"] = 0.0
    elif mutation == "check":
        baseline["checks"][0]["passed"] = False
    elif mutation == "reordered_paths":
        baseline["input_bindings"] = list(reversed(baseline["input_bindings"]))
    elif mutation == "missing_path":
        baseline["input_bindings"] = baseline["input_bindings"][:-1]
    else:
        baseline["input_bindings"].append(
            {"path": "configs/evaluation/e1-v2.json", "sha256": "0" * 64}
        )

    with pytest.raises(ValueError, match="current baseline audit changed"):
        diagnostics._verify_current_baseline_audit(baseline)


@pytest.mark.parametrize("variable", ["MVS_DATA_DIR", "MVS_SCHEMA_DIR"])
def test_explicit_baseline_verification_enforces_environment_boundary(
    monkeypatch: pytest.MonkeyPatch,
    variable: str,
) -> None:
    import manufacturing_vision_studio.e1.diagnostics_v2 as diagnostics

    document = json.loads(Path("configs/evaluation/e1-v2-candidate-selection.json").read_text())
    baseline = document["audit_evidence"]["current_audits"]["baseline"]
    monkeypatch.setenv(variable, "/tmp/untrusted-audit-override")
    with pytest.raises(ValueError, match="rejects environment overrides"):
        diagnostics._verify_current_baseline_audit(baseline)


def test_unverified_selection_status_cannot_be_forged_with_replace() -> None:
    import manufacturing_vision_studio.e1.diagnostics_v2 as diagnostics

    record = select_candidate([_candidate("A"), _candidate("B")])

    with pytest.raises(TypeError, match="audit_verification_status"):
        replace(record, audit_verification_status="VERIFIED")
    with pytest.raises(TypeError, match="audit_verification_status"):
        diagnostics.CandidateSelectionRecord(
            selected_candidate_id=record.selected_candidate_id,
            candidates=record.candidates,
            outcome=record.outcome,
            audit_verification_status="VERIFIED",
        )
    with pytest.raises(TypeError, match="audit_evidence_status"):
        replace(record, audit_evidence_status="VERIFIED")
    with pytest.raises(AttributeError):
        object.__setattr__(record, "audit_evidence_status", "VERIFIED")

    assert record.audit_evidence_status == "UNVERIFIED"
    assert record.audit_verification_status == "UNVERIFIED"


def test_selection_record_freezes_source_evidence_and_defensively_exports() -> None:
    source = {
        "current_audits": {
            "baseline": {
                "bundle_verify_reimport_rate": 1.0,
                "checks": [{"name": "fixture", "passed": True}],
            }
        }
    }
    record = replace(
        select_candidate([_candidate("A"), _candidate("B")]),
        audit_evidence=source,
        record_sha256="1" * 64,
    )
    frozen_audits = record.audit_evidence["current_audits"]
    frozen_baseline = frozen_audits["baseline"]
    frozen_checks = frozen_baseline["checks"]
    outcome = record.outcome
    candidates = record.candidates

    assert record.audit_evidence is not source
    assert frozen_audits is not source["current_audits"]
    assert frozen_baseline is not source["current_audits"]["baseline"]
    assert frozen_checks is not source["current_audits"]["baseline"]["checks"]

    source["current_audits"]["baseline"]["bundle_verify_reimport_rate"] = 0.0
    source["current_audits"]["baseline"]["checks"][0]["passed"] = False
    source["current_audits"]["baseline"]["checks"].append(
        {"name": "late-alias", "passed": False}
    )
    assert frozen_baseline["bundle_verify_reimport_rate"] == 1.0
    assert frozen_checks == ({"name": "fixture", "passed": True},)

    with pytest.raises(TypeError):
        record.audit_evidence["current_audits"] = {}
    with pytest.raises(TypeError):
        frozen_baseline["bundle_verify_reimport_rate"] = 0.0
    with pytest.raises(TypeError):
        frozen_checks[0]["passed"] = False
    with pytest.raises(AttributeError):
        frozen_checks.append({"name": "direct-mutation", "passed": False})

    first = record.as_record()
    second = record.as_record()
    first_evidence = first["audit_evidence"]
    second_evidence = second["audit_evidence"]
    assert isinstance(first_evidence, dict)
    assert isinstance(second_evidence, dict)
    assert first_evidence is not second_evidence
    assert first_evidence["current_audits"] is not second_evidence["current_audits"]
    first_baseline = first_evidence["current_audits"]["baseline"]
    first_checks = first_baseline["checks"]
    first_baseline["bundle_verify_reimport_rate"] = 0.0
    first_checks[0]["passed"] = False
    first_checks.append({"name": "export-only", "passed": False})

    fresh = record.as_record()
    assert fresh["audit_evidence"]["current_audits"]["baseline"] == {
        "bundle_verify_reimport_rate": 1.0,
        "checks": [{"name": "fixture", "passed": True}],
    }
    assert record.record_sha256 == "1" * 64
    assert record.outcome == outcome
    assert record.candidates == candidates
    assert record.audit_verification_status == "UNVERIFIED"


def test_selection_record_freeze_is_ordered_and_rejects_non_json_values() -> None:
    evidence = {
        "z-last-by-name": [1, {"nested": True}],
        "a-first-by-name": {"value": None},
    }
    first = replace(
        select_candidate([_candidate("A"), _candidate("B")]),
        audit_evidence=evidence,
    )
    second = replace(
        select_candidate([_candidate("A"), _candidate("B")]),
        audit_evidence=copy.deepcopy(evidence),
    )

    assert first.audit_evidence == second.audit_evidence
    assert tuple(first.audit_evidence) == ("z-last-by-name", "a-first-by-name")
    assert first.as_record()["audit_evidence"] == evidence

    for invalid in (object(), {"set-is-not-json"}, float("nan"), float("inf")):
        with pytest.raises(TypeError, match="JSON-compatible"):
            replace(first, audit_evidence={"invalid": invalid})
    with pytest.raises(TypeError, match="string keys"):
        replace(first, audit_evidence={"invalid": {1: "not-a-json-key"}})


def test_explicit_verification_has_no_forgeable_persistent_status(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import manufacturing_vision_studio.e1.diagnostics_v2 as diagnostics

    unverified = replace(
        select_candidate([_candidate("A"), _candidate("B")]),
        audit_evidence={"current_audits": {"baseline": {"bundle_verify_reimport_rate": 1.0}}},
        record_sha256="2" * 64,
    )
    monkeypatch.setattr(diagnostics, "load_candidate_selection", lambda _path: unverified)
    monkeypatch.setattr(
        diagnostics,
        "_verify_selection_audit_evidence",
        lambda *_args, **_kwargs: None,
    )
    before = unverified.as_record()
    result = diagnostics.verify_candidate_selection_audit(
        "configs/evaluation/e1-v2-candidate-selection.json"
    )

    assert result is None
    assert "VerifiedCandidateSelectionAudit" not in vars(diagnostics)
    assert "_VERIFIED_AUDIT_CAPABILITY" not in vars(diagnostics)
    assert unverified.audit_evidence_status == "UNVERIFIED"
    assert unverified.audit_verification_status == "UNVERIFIED"
    assert unverified.as_record() == before


def test_selection_loader_rejects_oversized_file_before_json_allocation(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    import manufacturing_vision_studio.e1.diagnostics_v2 as diagnostics

    path = tmp_path / "oversized-selection.json"
    path.write_bytes(b" " * (diagnostics._MAX_SELECTION_FILE_BYTES + 1))

    def unexpected_json(*_args: object, **_kwargs: object) -> None:
        raise AssertionError("oversized selection reached JSON parsing")

    monkeypatch.setattr(diagnostics, "_canonical_json_object", unexpected_json)
    with pytest.raises(ValueError, match="file-size cap"):
        load_candidate_selection(path)


def test_embedded_payload_rejects_encoded_overflow_before_decode_or_decompress(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import manufacturing_vision_studio.e1.diagnostics_v2 as diagnostics

    def unexpected_allocation(*_args: object, **_kwargs: object) -> None:
        raise AssertionError("oversized payload reached decoder or decompressor")

    monkeypatch.setattr(diagnostics.base64, "b64decode", unexpected_allocation)
    monkeypatch.setattr(diagnostics.zlib, "decompressobj", unexpected_allocation)
    envelope = {
        "encoding_protocol": "rfc1950_zlib_level_9_then_rfc4648_base64_v1",
        "uncompressed_bytes": 1,
        "compressed_bytes": diagnostics._MAX_EMBEDDED_COMPRESSED_BYTES,
        "uncompressed_sha256": "0" * 64,
        "compressed_sha256": "0" * 64,
        "payload_base64": "A" * (diagnostics._MAX_EMBEDDED_BASE64_LENGTH + 1),
    }
    with pytest.raises(ValueError, match="encoded-length cap"):
        diagnostics._decode_embedded_candidate_artifact(
            envelope,
            expected_sha256="0" * 64,
        )


def test_embedded_payload_omits_unverified_runtime_version_provenance() -> None:
    import manufacturing_vision_studio.e1.diagnostics_v2 as diagnostics

    envelope = diagnostics._encode_embedded_candidate_artifact({"candidate": "fixture"})
    assert "zlib_runtime_version" not in envelope


def test_comparison_plans_only_explicit_development_and_separate_diagnostic(
    monkeypatch, tmp_path
) -> None:
    import manufacturing_vision_studio.e1.diagnostics_v2 as diagnostics

    planned: list[object] = []

    class FakeGenerator:
        def __init__(self, protocol) -> None:
            self.protocol = protocol

        def plan_cases(self, scope):
            planned.append(scope)
            return ("development-case",)

    monkeypatch.setattr(diagnostics, "E1V2Generator", FakeGenerator)
    monkeypatch.setattr(diagnostics, "build_scale_diagnostic_matrix", lambda _protocol: ())
    monkeypatch.setattr(
        diagnostics,
        "run_development_trust_audit",
        lambda *_args: {"all_passed": True, "results": []},
    )
    monkeypatch.setattr(
        diagnostics,
        "run_v0_1_baseline_audit",
        lambda: {"v0_1_regression": True},
    )
    monkeypatch.setattr(diagnostics, "_build_fresh_comparison_audit", lambda *_args, **_kwargs: {})
    monkeypatch.setattr(
        diagnostics,
        "_evaluate_candidate",
        lambda candidate_id, **_kwargs: _candidate(candidate_id),
    )
    record = compare_candidates(tmp_path, protocol=load_e1_v2_protocol())
    assert [str(item) for item in planned] == ["development"]
    assert record.selected_candidate_id == "A"
    assert (tmp_path / "e1-v2-candidate-selection.json").is_file()
