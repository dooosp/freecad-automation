"""Candidate audit contracts that require the original source bytes and Git identities."""

from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from manufacturing_vision_studio.canonical import canonical_json_bytes, canonical_json_hash
from manufacturing_vision_studio.e1.diagnostics_v2 import (
    build_scale_diagnostic_matrix,
    load_candidate_selection,
    verify_candidate_selection_audit,
    write_candidate_selection,
)
from manufacturing_vision_studio.e1.policy_v2 import E1V2InferencePolicy
from manufacturing_vision_studio.e1.protocol_v2 import load_e1_v2_protocol


def _write_rehashed_selection(tmp_path: Path, name: str, document: dict) -> Path:
    selfless = {key: value for key, value in document.items() if key != "record_sha256"}
    document["record_sha256"] = canonical_json_hash(selfless)
    path = tmp_path / name
    path.write_bytes(canonical_json_bytes(document) + b"\n")
    return path


@pytest.mark.parametrize(
    "mutation",
    ["reimport_rate", "check", "reordered_paths", "missing_and_extra_path"],
)
def test_explicit_verifier_rejects_rehashed_baseline_tampering(
    tmp_path: Path,
    mutation: str,
) -> None:
    document = json.loads(Path("configs/evaluation/e1-v2-candidate-selection.json").read_text())
    baseline = document["audit_evidence"]["current_audits"]["baseline"]
    if mutation == "reimport_rate":
        baseline["bundle_verify_reimport_rate"] = 0.0
    elif mutation == "check":
        baseline["checks"][0]["passed"] = False
    elif mutation == "reordered_paths":
        baseline["input_bindings"] = list(reversed(baseline["input_bindings"]))
    else:
        baseline["input_bindings"][-1] = {
            "path": "configs/evaluation/e1-v2.json",
            "sha256": "0" * 64,
        }
    path = _write_rehashed_selection(tmp_path, f"baseline-{mutation}.json", document)

    assert load_candidate_selection(path).audit_verification_status == "UNVERIFIED"
    with pytest.raises(ValueError, match="current baseline audit changed"):
        verify_candidate_selection_audit(path)


@pytest.mark.parametrize("variable", ["MVS_DATA_DIR", "MVS_SCHEMA_DIR"])
def test_pure_load_ignores_but_explicit_verifier_rejects_baseline_path_overrides(
    monkeypatch: pytest.MonkeyPatch,
    variable: str,
) -> None:
    path = "configs/evaluation/e1-v2-candidate-selection.json"
    monkeypatch.setenv(variable, "/tmp/untrusted-audit-override")
    assert load_candidate_selection(path).audit_verification_status == "UNVERIFIED"
    with pytest.raises(ValueError, match="rejects environment overrides"):
        verify_candidate_selection_audit(path)


@pytest.mark.parametrize("mutation", ["compensating_components", "foreground_iou"])
def test_explicit_replay_verification_reconstructs_every_geometry_field(mutation) -> None:
    import manufacturing_vision_studio.e1.diagnostics_v2 as diagnostics

    protocol = load_e1_v2_protocol()
    plan = build_scale_diagnostic_matrix(protocol)[0]
    inference, _truth, _truth_bytes = diagnostics._render_diagnostic(plan, protocol)
    selection = load_candidate_selection(
        "configs/evaluation/e1-v2-candidate-selection.json"
    ).as_record()
    evidence = selection["audit_evidence"]
    provenance = evidence["provenance"]
    artifact = diagnostics._decode_embedded_candidate_artifact(
        provenance["embedded_candidate_artifacts"]["A"],
        expected_sha256=provenance["candidate_artifact_sha256"]["A"],
    )
    trace = artifact["diagnostics"][0]["inference_trace"]
    recorded = copy.deepcopy(evidence["candidate_evidence"]["A"]["diagnostic_geometry"][0])
    if mutation == "compensating_components":
        objective = recorded["replayed_objective_before"]
        recorded["silhouette_xor_rate_before"] += 0.001
        recorded["normalized_edge_mae_before"] = (
            objective - 0.70 * recorded["silhouette_xor_rate_before"]
        ) / 0.30
    else:
        recorded["foreground_iou_before"] += 0.001

    with pytest.raises(ValueError, match="diagnostic replay evidence changed"):
        diagnostics._verify_recorded_diagnostic_geometry(
            inference,
            trace,
            recorded,
            diagnostic_id=plan.diagnostic_id,
            silhouette_cache={},
        )


@pytest.mark.parametrize("mutation", ["compensating_components", "foreground_iou"])
def test_explicit_verifier_rejects_rehashed_replay_tampering(
    tmp_path: Path,
    mutation: str,
) -> None:
    document = json.loads(Path("configs/evaluation/e1-v2-candidate-selection.json").read_text())
    recorded = document["audit_evidence"]["candidate_evidence"]["A"]["diagnostic_geometry"][0]
    if mutation == "compensating_components":
        objective = recorded["replayed_objective_before"]
        recorded["silhouette_xor_rate_before"] += 0.001
        recorded["normalized_edge_mae_before"] = (
            objective - 0.70 * recorded["silhouette_xor_rate_before"]
        ) / 0.30
    else:
        recorded["foreground_iou_before"] += 0.001
    path = _write_rehashed_selection(tmp_path, f"replay-{mutation}.json", document)

    assert load_candidate_selection(path).audit_verification_status == "UNVERIFIED"
    with pytest.raises(ValueError, match="diagnostic replay evidence changed"):
        verify_candidate_selection_audit(path)


def test_explicit_verification_preserves_selection_bytes_and_marks_runtime_verified() -> None:
    path = "configs/evaluation/e1-v2-candidate-selection.json"
    loaded = load_candidate_selection(path)
    assert loaded.audit_evidence_status == "UNVERIFIED"
    assert loaded.audit_verification_status == "UNVERIFIED"

    assert verify_candidate_selection_audit(path) is None
    record = load_candidate_selection(path)
    assert record.audit_evidence_status == "UNVERIFIED"
    assert record.audit_verification_status == "UNVERIFIED"
    assert record == loaded
    assert record.as_record() == loaded.as_record()
    assert record.record_sha256 == loaded.record_sha256
    assert record.candidates == loaded.candidates
    assert record.selected_candidate_id == loaded.selected_candidate_id
    assert record.outcome == loaded.outcome
    serialized = record.as_record()
    evidence = serialized["audit_evidence"]
    assert isinstance(evidence, dict)
    assert evidence["provenance"]["comparison_rerun"] is False
    assert evidence["provenance"]["original_record_sha256"] == (
        "f2a257a731d991ceba74f791e24a15e983fd806734af2ea973fc5808daab7280"
    )
    assert evidence["provenance"]["repository_snapshot_containing_execution_projection"] == (
        "8d636717a1b04267933b214a3121acfb93182e46"
    )
    assert evidence["provenance"]["candidate_artifact_sha256"] == {
        "A": "ed8c0331759500d78cb69805af8678b4214398120b8ec5ad7389e2360f344c84",
        "B": "983c8e6dc47e62f78b3c55e701a091c96d603a9ea7334e6e7098392ff97ae029",
    }
    assert len(evidence["comparison_inputs"]["development"]) == 120
    assert len(evidence["comparison_inputs"]["diagnostic"]) == 108
    for candidate_id in ("A", "B"):
        audit = evidence["candidate_evidence"][candidate_id]
        assert audit["benchmark"]["samples"] == 108
        assert audit["operation_counts"]["total_candidate_pixels_evaluated"] > 0
        assert len(audit["diagnostic_geometry"]) == 108
        assert {
            "silhouette_xor_rate_before",
            "silhouette_xor_rate_after",
            "normalized_edge_mae_before",
            "normalized_edge_mae_after",
        } <= set(audit["diagnostic_geometry"][0])
    restored = evidence["candidate_evidence"]["B"]["diagnostic_geometry"][7]
    assert restored["derivation"] == "recorded_transform_with_exact_frozen_bound_restoration"
    assert restored["bound_restorations"] == [
        {
            "serialized_value": 0.98039216,
            "restored_exact_value": 1 / 1.02,
            "restored_exact_representation": "1/1.02",
            "bound_identifier": "correction_scale_bounds.lower",
            "configuration_path": "configs/evaluation/e1-v2.json",
            "configuration_sha256": (
                "1cb3f58c6b743d48aa1f2fd8e294d899dcf3e1a8c9022646d011b8c2b657ae68"
            ),
        }
    ]
    for candidate in record.candidates:
        assert candidate.determinism_verified is False
        assert candidate.dependency_guard_passed is False
        assert candidate.trust_verified is False
        assert candidate.v0_1_regression_verified is False
        assert candidate.rejection_reasons[:3] == (
            "DETERMINISM_NOT_VERIFIED",
            "DEPENDENCY_GUARD_FAILED",
            "V0_1_REGRESSION_NOT_VERIFIED",
        )


def test_selection_loader_recomputes_hash_projection_and_semantics(tmp_path) -> None:
    checked = load_candidate_selection("configs/evaluation/e1-v2-candidate-selection.json")
    path = tmp_path / "selection.json"
    write_candidate_selection(path, checked)
    loaded = load_candidate_selection(path)
    assert loaded == checked
    assert loaded.selected_candidate_id is None
    assert loaded.outcome == "HOLD"
    assert loaded.record_sha256
    assert loaded.implementation_projection_sha256


def test_selection_loader_is_runtime_pure_and_marks_audit_unverified(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import manufacturing_vision_studio.e1.diagnostics_v2 as diagnostics

    def unexpected_audit(*_args: object, **_kwargs: object) -> None:
        raise AssertionError("pure selection loading entered explicit audit verification")

    monkeypatch.setattr(diagnostics, "_git_snapshot_blob", unexpected_audit)
    monkeypatch.setattr(diagnostics.subprocess, "run", unexpected_audit)
    monkeypatch.setattr(diagnostics.tempfile, "TemporaryDirectory", unexpected_audit)
    monkeypatch.setattr(diagnostics, "run_development_trust_audit", unexpected_audit)
    monkeypatch.setattr(diagnostics, "run_v0_1_baseline_audit", unexpected_audit)
    monkeypatch.setattr(diagnostics, "verify_e1_v1_history", unexpected_audit)
    monkeypatch.setattr(diagnostics, "_recorded_objective_components", unexpected_audit)
    monkeypatch.setattr(diagnostics, "_validate_comparison_input_evidence", unexpected_audit)
    monkeypatch.setattr(diagnostics.E1V2Generator, "plan_cases", unexpected_audit)

    record = load_candidate_selection("configs/evaluation/e1-v2-candidate-selection.json")
    assert record.audit_verification_status == "UNVERIFIED"


def test_selection_loader_rejects_runtime_independent_semantic_tampering(tmp_path) -> None:
    import json

    path = tmp_path / "selection.json"
    document = json.loads(Path("configs/evaluation/e1-v2-candidate-selection.json").read_text())
    document["selected_candidate_id"] = "B"
    selfless = {key: value for key, value in document.items() if key != "record_sha256"}
    document["record_sha256"] = canonical_json_hash(selfless)
    path.write_bytes(canonical_json_bytes(document) + b"\n")
    with pytest.raises(ValueError, match="semantic ranking"):
        load_candidate_selection(path)


def test_selection_loader_rejects_embedded_artifact_tampering(tmp_path) -> None:
    import json

    document = json.loads(Path("configs/evaluation/e1-v2-candidate-selection.json").read_text())
    envelope = document["audit_evidence"]["provenance"]["embedded_candidate_artifacts"]["A"]
    payload = envelope["payload_base64"]
    envelope["payload_base64"] = ("A" if payload[0] != "A" else "B") + payload[1:]
    selfless = {key: value for key, value in document.items() if key != "record_sha256"}
    document["record_sha256"] = canonical_json_hash(selfless)
    path = tmp_path / "embedded-tamper.json"
    path.write_bytes(canonical_json_bytes(document) + b"\n")
    with pytest.raises(ValueError, match="compressed binding"):
        load_candidate_selection(path)


def test_selection_loader_recomputes_operation_count_evidence(tmp_path) -> None:
    import json

    document = json.loads(Path("configs/evaluation/e1-v2-candidate-selection.json").read_text())
    counts = document["audit_evidence"]["candidate_evidence"]["A"]["operation_counts"]
    counts["total_candidate_pixels_evaluated"] += 1
    selfless = {key: value for key, value in document.items() if key != "record_sha256"}
    document["record_sha256"] = canonical_json_hash(selfless)
    path = tmp_path / "operation-tamper.json"
    path.write_bytes(canonical_json_bytes(document) + b"\n")
    with pytest.raises(ValueError, match="operation-count"):
        load_candidate_selection(path)


def test_selection_loader_recomputes_current_trust_audit(tmp_path) -> None:
    import json

    document = json.loads(Path("configs/evaluation/e1-v2-candidate-selection.json").read_text())
    trust = document["audit_evidence"]["current_audits"]["trust"]
    trust["results"][0]["actual_error_code"] = "FAKE_CODE"
    selfless = {key: value for key, value in document.items() if key != "record_sha256"}
    document["record_sha256"] = canonical_json_hash(selfless)
    path = tmp_path / "trust-tamper.json"
    path.write_bytes(canonical_json_bytes(document) + b"\n")
    assert load_candidate_selection(path).audit_verification_status == "UNVERIFIED"
    with pytest.raises(ValueError, match="current trust audit changed"):
        verify_candidate_selection_audit(path)


def test_selection_loader_recomputes_current_history_audit(tmp_path) -> None:
    import json

    document = json.loads(Path("configs/evaluation/e1-v2-candidate-selection.json").read_text())
    history = document["audit_evidence"]["current_audits"]["history"]
    history["artifact_count"] += 1
    selfless = {key: value for key, value in document.items() if key != "record_sha256"}
    document["record_sha256"] = canonical_json_hash(selfless)
    path = tmp_path / "history-tamper.json"
    path.write_bytes(canonical_json_bytes(document) + b"\n")
    assert load_candidate_selection(path).audit_verification_status == "UNVERIFIED"
    with pytest.raises(ValueError, match="current history audit changed"):
        verify_candidate_selection_audit(path)


def test_default_policy_selection_loading_does_not_enter_explicit_audit(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import manufacturing_vision_studio.e1.diagnostics_v2 as diagnostics

    def unexpected_audit(*_args: object, **_kwargs: object) -> None:
        raise AssertionError("runtime policy entered explicit audit verification")

    monkeypatch.setattr(diagnostics, "_git_snapshot_blob", unexpected_audit)
    monkeypatch.setattr(diagnostics.subprocess, "run", unexpected_audit)
    monkeypatch.setattr(diagnostics.tempfile, "TemporaryDirectory", unexpected_audit)
    monkeypatch.setattr(diagnostics, "run_development_trust_audit", unexpected_audit)
    monkeypatch.setattr(diagnostics, "run_v0_1_baseline_audit", unexpected_audit)
    monkeypatch.setattr(diagnostics, "verify_e1_v1_history", unexpected_audit)
    monkeypatch.setattr(diagnostics, "_recorded_objective_components", unexpected_audit)
    monkeypatch.setattr(diagnostics, "_validate_comparison_input_evidence", unexpected_audit)
    monkeypatch.setattr(diagnostics.E1V2Generator, "plan_cases", unexpected_audit)

    with pytest.raises(ValueError, match="candidate selection is HOLD"):
        E1V2InferencePolicy()
