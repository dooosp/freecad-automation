#!/usr/bin/env python3
"""External STEP 12+ Geometry Benchmark Runner & Markdown Report Generator (A6).

Evaluates real external STEP models in isolated FreeCADCmd subprocesses:
  1. Geometry validity (`step_feature_detector.validate_step_shape`)
  2. Feature extraction (`step_feature_detector.analyze_step` + coaxial hole axes)
  3. Standalone 3D B-Rep DFM (`brep_dfm.run_brep_dfm`)

Scores each model against the frozen pre-run manual ground truth embedded in
`benchmarks/external-step/SOURCES.md`, writes `results.json`, and generates
`BENCHMARK.md` strictly from `results.json`.
"""

import argparse
from datetime import datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import re
import subprocess
import sys
import time

SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parent
DEFAULT_SOURCES_MD = REPO_ROOT / "benchmarks" / "external-step" / "SOURCES.md"
DEFAULT_OUTPUT_DIR = REPO_ROOT / "benchmarks" / "external-step"

sys.path.insert(0, str(SCRIPT_DIR))


def _resolve_freecad_bin():
    disable_defaults = os.environ.get("FCAD_DISABLE_DEFAULT_FREECAD_PATHS") == "1"
    for key in ("FREECAD_BIN", "FREECAD_CMD"):
        val = os.environ.get(key)
        if val:
            if os.access(val, os.X_OK):
                return val
            if disable_defaults:
                return None
    if disable_defaults:
        return None
    mac_default = "/Applications/FreeCAD.app/Contents/Resources/bin/freecadcmd"
    if os.access(mac_default, os.X_OK):
        return mac_default
    return None


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def load_ground_truth_from_sources(sources_md_path):
    """Extract the frozen JSON manifest from the fenced ```json block in SOURCES.md."""
    text = Path(sources_md_path).read_text(encoding="utf-8")
    blocks = re.findall(r"```json\s*\n(.*?)\n```", text, flags=re.DOTALL)
    if not blocks:
        raise ValueError(f"No fenced ```json ground-truth block found in {sources_md_path}")
    data = json.loads(blocks[-1])
    models = data.get("models")
    if not isinstance(models, list) or not models:
        raise ValueError(f"Ground-truth JSON in {sources_md_path} must contain a non-empty 'models' list")
    return {
        "sources_md_sha256": sha256_file(sources_md_path),
        "schema_version": data.get("schema_version", "1.0"),
        "frozen_before_engine_run": bool(data.get("frozen_before_engine_run", False)),
        "models": models,
    }


def _extract_marker_json(stdout_text, marker="__BENCH_RESULT__:"):
    for line in reversed((stdout_text or "").splitlines()):
        pos = line.find(marker)
        if pos != -1:
            return json.loads(line[pos + len(marker) :])
    return None


def _dominant_plane_gap(shape):
    """Normal separation of the two largest opposing planar faces of a single web.

    This dimension is only scored for a drawing that identifies this datum pair.
    It is independent of a hole-to-wall DFM-01 measurement.
    """
    import Part

    if len(shape.Solids) != 1:
        return None
    planes = sorted((f for f in shape.Faces if type(f.Surface).__name__ == "Plane"),
                    key=lambda f: f.Area, reverse=True)
    if len(planes) < 2:
        return None
    a, b = planes[:2]
    normal = a.normalAt(0, 0)
    if normal.dot(b.normalAt(0, 0)) > -0.999999:
        return None
    thickness = (a.CenterOfMass - b.CenterOfMass).dot(normal)
    if thickness <= 0:
        return None
    # A tolerant STEP trim can have vertices off the supporting plane. Measure
    # normal thickness through the interior, not the nearest two edge points.
    u0, u1, v0, v1 = b.ParameterRange
    fractions = (0.5, 0.25, 0.75, 0.15, 0.85)
    for fu in fractions:
        for fv in fractions:
            p = b.valueAt(u0 + fu * (u1-u0), v0 + fv * (v1-v0))
            q = p + normal * thickness
            if not b.isInside(p, 1e-5, False) or not a.isInside(q, 1e-5, False):
                continue
            through_material = Part.makeLine(p, q).common(shape.Solids[0]).Length
            if abs(through_material - thickness) <= 1e-4:
                return round(thickness, 5)
    return None


def _run_single_model_worker(filepath, process="machining"):
    """Worker body executed inside FreeCADCmd for one STEP file."""
    from _bootstrap import init_freecad

    init_freecad()
    import FreeCAD  # type: ignore
    import Part  # type: ignore

    import brep_dfm
    import step_diff
    import step_feature_detector as sfd

    t0 = time.perf_counter()
    try:
        shape = Part.read(filepath)
    except Exception as exc:
        return {
            "stage": "read",
            "valid": False,
            "error_code": sfd.INVALID_STEP_GEOMETRY,
            "error": f"Part.read failed: {exc}",
            "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 2),
        }

    val_err = sfd.validate_step_shape(shape, filepath)
    if val_err is not None:
        return {
            "stage": "validate",
            "valid": False,
            "error_code": val_err.get("code", sfd.INVALID_STEP_GEOMETRY),
            "error": val_err.get("error", "Invalid STEP shape"),
            "details": val_err.get("details"),
            "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 2),
        }

    t_feat_start = time.perf_counter()
    feat = sfd.analyze_shape(shape, filepath)
    feat_ms = round((time.perf_counter() - t_feat_start) * 1000.0, 2)
    if not feat.get("success", False):
        return {
            "stage": "features",
            "valid": False,
            "error_code": feat.get("code", "FEATURE_DETECTION_ERROR"),
            "error": feat.get("error", "analyze_step failed"),
            "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 2),
            "feature_ms": feat_ms,
        }

    # Extract nested features dict returned by step_feature_detector.analyze_step()
    feat_body = feat.get("features") or {}
    cylinders = feat_body.get("cylinders") or []
    faces = list(shape.Faces)
    confirmed_holes = [c for c in cylinders if c.get("is_hole")]
    coaxial_units = step_diff._build_coaxial_feature_units(confirmed_holes, faces, "hole_axis")

    t_dfm_start = time.perf_counter()
    dfm = brep_dfm.run_brep_dfm_on_shape(
        shape,
        {"manufacturing": {"process": process}},
        source_path=filepath,
        analysis_source="step_brep",
        _features=feat_body,
    )
    dfm_ms = round((time.perf_counter() - t_dfm_start) * 1000.0, 2)
    try:
        plane_gap = _dominant_plane_gap(shape)
    except (Part.OCCError, ValueError, RuntimeError):
        plane_gap = None
    total_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    if dfm.get("success") is not True:
        return {"stage": "dfm", "valid": False, "error_code": dfm.get("code", "DFM_FAILED"),
                "error": dfm.get("error", "DFM did not complete"), "elapsed_ms": total_ms,
                "feature_ms": feat_ms, "dfm_ms": dfm_ms}

    dfm_rules = {}
    for code in ("DFM-01", "DFM-02", "DFM-03", "DFM-04", "DFM-05", "DFM-06"):
        rule_checks = [
            c for c in dfm.get("checks", [])
            if (c.get("code") or c.get("rule_id") or c.get("rule_code")) == code
        ]
        errs = sum(1 for c in rule_checks if c.get("severity") == "error")
        warns = sum(1 for c in rule_checks if c.get("severity") == "warning")
        infos = sum(1 for c in rule_checks if c.get("severity") == "info")
        vals = [c.get("actual_value") for c in rule_checks if isinstance(c.get("actual_value"), (int, float))]
        dfm_rules[code] = {
            "count": len(rule_checks),
            "errors": errs,
            "warnings": warns,
            "info": infos,
            "min_measured": round(min(vals), 3) if vals else None,
            "max_measured": round(max(vals), 3) if vals else None,
        }

    raw_unverified = dfm.get("unverified_geometry") or []
    if isinstance(raw_unverified, list):
        unverified_reasons = [
            (item.get("reason") if isinstance(item, dict) else str(item))
            for item in raw_unverified
        ]
    else:
        unverified_reasons = []
    structural_reasons = [
        r for r in unverified_reasons
        if r in ("multiple_solids", "excessive_freeform_surfaces", "ambiguous_cylinder_classification")
    ]
    unverified_flag = bool(unverified_reasons)
    structural_unverified_flag = bool(structural_reasons)

    bb = shape.BoundBox
    bolt_circles = feat_body.get("bolt_circles") or []
    fillets = feat_body.get("fillets") or []
    chamfers = feat_body.get("chamfers") or []
    ambiguous_cyls = [c for c in cylinders if not c.get("classification_verified")]
    merged_split_cyls = [c for c in cylinders if int(c.get("merged_face_count", 1)) > 1]
    partial_cyls = [c for c in cylinders if c.get("is_partial")]

    return {
        "stage": "complete",
        "valid": True,
        "elapsed_ms": total_ms,
        "feature_ms": feat_ms,
        "dfm_ms": dfm_ms,
        "geometry": {
            "dominant_plane_gap_mm": plane_gap,
            "faces": len(faces),
            "solids": len(shape.Solids),
            "volume_mm3": round(float(shape.Volume), 3),
            "bbox_mm": [round(float(bb.XLength), 3), round(float(bb.YLength), 3), round(float(bb.ZLength), 3)],
            "surface_types": feat_body.get("surface_types") or {},
            "length_unit": step_diff._detect_step_length_unit(filepath),
        },
        "features": {
            "part_type": feat.get("part_type"),
            "component_bolt_patterns": [
                {"solid_index": bp["solid_index"], "count": bp["count"], "pcd_mm": bp["pcd"]}
                for bp in feat_body.get("component_bolt_circles", [])
            ],
            "total_cylinders": len(cylinders),
            "cylinder_hole_segments": len(confirmed_holes),
            "coaxial_hole_axes": len(coaxial_units),
            "ambiguous_cylinders": len(ambiguous_cyls),
            "merged_split_cylinders": len(merged_split_cyls),
            "partial_cylinders": len(partial_cyls),
            "bolt_pattern_count": len(bolt_circles),
            "bolt_patterns": [
                {
                    "count": bp.get("count"),
                    "pcd_mm": bp.get("pcd"),
                    "hole_diameter_mm": bp.get("hole_diameter"),
                    "axis": bp.get("axis"),
                    "residual_max_mm": bp.get("residual_max_mm"),
                }
                for bp in bolt_circles
            ],
            "central_bore": feat_body.get("central_bore"),
            "fillet_count": len(fillets),
            "chamfer_count": len(chamfers),
            "hole_wall_pair_count": len(feat_body.get("hole_wall_pairs") or []),
        },
        "dfm": {
            "success": bool(dfm.get("success", False)),
            "score": dfm.get("score"),
            "confidence": dfm.get("overall_confidence"),
            "unverified_geometry": unverified_flag,
            "structural_unverified_geometry": structural_unverified_flag,
            "unverified_reasons": unverified_reasons,
            "structural_unverified_reasons": structural_reasons,
            "summary": dfm.get("summary", {}),
            "rules": dfm_rules,
        },
    }


def run_model_in_subprocess(freecad_bin, filepath, process="machining", timeout_sec=120):
    """Execute one external STEP model in an isolated FreeCADCmd subprocess with timeout."""
    t0 = time.perf_counter()
    env = dict(os.environ)
    env["FCAD_BENCH_WORKER_FILE"] = str(filepath)
    env["FCAD_BENCH_WORKER_PROCESS"] = str(process)
    try:
        proc = subprocess.run(
            [freecad_bin, str(Path(__file__).resolve())],
            capture_output=True,
            text=True,
            timeout=timeout_sec,
            env=env,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return {
            "stage": "timeout",
            "valid": False,
            "error_code": "TIMEOUT",
            "error": f"Model timed out after {timeout_sec}s",
            "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 2),
        }
    except Exception as exc:
        return {
            "stage": "spawn_error",
            "valid": False,
            "error_code": "SUBPROCESS_ERROR",
            "error": f"Failed to spawn FreeCADCmd: {exc}",
            "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 2),
        }

    parsed = _extract_marker_json(proc.stdout)
    if isinstance(parsed, dict):
        parsed["wall_clock_ms"] = round((time.perf_counter() - t0) * 1000.0, 2)
        return parsed

    return {
        "stage": "runtime_error",
        "valid": False,
        "error_code": "RUNTIME_OUTPUT_MISSING",
        "error": f"FreeCADCmd exited with code {proc.returncode} without benchmark payload",
        "details": (proc.stderr or proc.stdout or "")[-1500:],
        "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 2),
    }


def evaluate_model_against_ground_truth(expected, observed):
    """Compare observed benchmark metrics against frozen pre-run manual ground truth.

    Returns dict with per-criterion outcomes, overall verdict ('match'|'partial'|'fail'|'unverified'),
    and explicit mismatch explanations. Null criteria are recorded as 'unverified'.
    """
    if not observed.get("valid", False) or (observed.get("dfm") or {}).get("success") is not True:
        reason = (f"{observed.get('error_code')}: {observed.get('error')}"
                  if not observed.get("valid") else "DFM_FAILED: no successful DFM result")
        return {
            "verdict": "fail",
            "checked_count": 0,
            "passed_count": 0,
            "failed_count": 1,
            "unverified_criteria": [],
            "criteria": [
                {
                    "criterion": "step_validity_and_execution",
                    "status": "fail",
                    "expected": "valid STEP geometry and completed analysis",
                    "observed": reason,
                }
            ],
            "mismatches": [reason],
        }

    geom = observed["geometry"]
    feat = observed["features"]
    dfm = observed["dfm"]

    criteria = []
    unverified = []

    def record(name, status, exp_val, obs_val, note=None):
        entry = {
            "criterion": name,
            "status": status,
            "expected": exp_val,
            "observed": obs_val,
        }
        if note:
            entry["note"] = note
        criteria.append(entry)

    # 1) Solid count
    if expected.get("solid_count") is not None:
        ok = geom["solids"] == int(expected["solid_count"])
        record("solid_count", "pass" if ok else "fail", expected["solid_count"], geom["solids"])
    else:
        unverified.append("solid_count")

    # 2) Coaxial hole axes (exact or lower bound)
    obs_axes = feat["coaxial_hole_axes"]
    if expected.get("hole_axes_exact") is not None:
        tol = int(expected.get("hole_axes_tol") or 0)
        exp_h = int(expected["hole_axes_exact"])
        ok = abs(obs_axes - exp_h) <= tol
        record(
            "hole_axes_exact",
            "pass" if ok else "fail",
            f"{exp_h} (±{tol})",
            obs_axes,
            note=f"cylinder_hole_segments={feat['cylinder_hole_segments']}, ambiguous_cyls={feat['ambiguous_cylinders']}",
        )
    elif expected.get("hole_axes_min") is not None and int(expected["hole_axes_min"]) > 0:
        exp_min = int(expected["hole_axes_min"])
        ok = obs_axes >= exp_min
        record(
            "hole_axes_min",
            "pass" if ok else "fail",
            f">= {exp_min}",
            obs_axes,
            note=f"cylinder_hole_segments={feat['cylinder_hole_segments']}",
        )
    else:
        unverified.append("hole_axes")

    # 3) Bolt patterns (exact or lower bound + expected hole count on pattern)
    obs_bp_cnt = feat["bolt_pattern_count"]
    obs_bp_counts = sorted([int(bp.get("count", 0)) for bp in feat.get("bolt_patterns", [])], reverse=True)
    if expected.get("bolt_pattern_count_exact") is not None:
        exp_bp = int(expected["bolt_pattern_count_exact"])
        ok = obs_bp_cnt == exp_bp
        record("bolt_pattern_count", "pass" if ok else "fail", exp_bp, obs_bp_cnt)
    elif expected.get("bolt_pattern_count_min") is not None:
        exp_bp_min = int(expected["bolt_pattern_count_min"])
        ok = obs_bp_cnt >= exp_bp_min
        record("bolt_pattern_count_min", "pass" if ok else "fail", f">= {exp_bp_min}", obs_bp_cnt)
    else:
        unverified.append("bolt_pattern_count")

    if expected.get("bolt_pattern_expected_holes") is not None:
        exp_n = int(expected["bolt_pattern_expected_holes"])
        ok = exp_n in obs_bp_counts
        record("bolt_pattern_hole_count", "pass" if ok else "fail", f"pattern with {exp_n} holes", obs_bp_counts)

    if expected.get("bolt_pattern_pcd_mm") is not None:
        pitch = float(expected["bolt_pattern_pcd_mm"])
        tol = max(1.0, pitch * 0.02)
        count = expected.get("bolt_pattern_expected_holes")
        pitches = [bp["pcd_mm"] for bp in feat.get("bolt_patterns", [])
                   if (count is None or bp.get("count") == count) and bp.get("pcd_mm") is not None]
        ok = any(abs(value - pitch) <= tol for value in pitches)
        record("bolt_pattern_pcd_mm", "pass" if ok else "fail", f"{pitch} ± {tol:g}", pitches)

    # 4) Fillets
    obs_fil = feat["fillet_count"]
    if expected.get("has_fillets") is True:
        min_f = int(expected.get("fillets_min") or 1)
        ok = obs_fil >= min_f
        record("fillets", "pass" if ok else "fail", f">= {min_f}", obs_fil)
    elif expected.get("has_fillets") is False:
        ok = obs_fil == 0
        record("fillets", "pass" if ok else "fail", 0, obs_fil)
    else:
        unverified.append("fillets")

    # 5) Chamfers
    obs_ch = feat["chamfer_count"]
    if expected.get("has_chamfers") is True:
        min_c = int(expected.get("chamfers_min") or 1)
        ok = obs_ch >= min_c
        record("chamfers", "pass" if ok else "fail", f">= {min_c}", obs_ch)
    elif expected.get("has_chamfers") is False:
        ok = obs_ch == 0
        record("chamfers", "pass" if ok else "fail", 0, obs_ch)
    else:
        unverified.append("chamfers")

    # 6) Part type constraint
    pt_con = expected.get("part_type_constraint")
    obs_pt = feat.get("part_type")
    if pt_con == "shaft":
        ok = obs_pt == "shaft"
        record("part_type", "pass" if ok else "fail", "shaft", obs_pt)
    elif pt_con == "not_shaft":
        ok = obs_pt != "shaft"
        record("part_type", "pass" if ok else "fail", "!= shaft", obs_pt)
    else:
        unverified.append("part_type")

    # 7) Structural unverified geometry / confidence honesty (multi-solid / dominant freeform must not score 100;
    # note: 'access_axis_unspecified' is expected whenever --access-axis is omitted and is tracked separately).
    exp_unv = expected.get("expected_unverified_geometry")
    struct_unv = bool(dfm.get("structural_unverified_geometry"))
    struct_reasons = dfm.get("structural_unverified_reasons") or []
    if exp_unv is True:
        ok = struct_unv and (dfm.get("score") is None or dfm.get("score") < 100)
        record(
            "unverified_geometry_guard",
            "pass" if ok else "fail",
            "structural_unverified=true & score<100",
            f"structural_unverified={struct_unv}, score={dfm.get('score')}, reasons={struct_reasons}",
        )
    elif exp_unv is False:
        ok = not struct_unv
        record(
            "unverified_geometry_guard",
            "pass" if ok else "fail",
            "structural_unverified=false",
            f"structural_unverified={struct_unv}, reasons={struct_reasons}",
        )
    else:
        unverified.append("unverified_geometry_guard")

    wall = expected.get("wall_thickness_mm")
    gap = geom.get("dominant_plane_gap_mm")
    if wall is None or gap is None or not math.isfinite(gap):
        unverified.append("wall_thickness_mm")
    else:
        ok = abs(gap - wall) <= 0.25
        record("wall_thickness_mm", "pass" if ok else "fail", f"{wall} ± 0.25", gap,
               note="Opposing broad planar faces, independent of hole-edge clearance")

    passed = [c for c in criteria if c["status"] == "pass"]
    failed = [c for c in criteria if c["status"] == "fail"]

    if not criteria:
        verdict = "unverified"
    elif wall is not None and "wall_thickness_mm" in unverified:
        verdict = "partial" if passed else "fail"
    elif len(failed) == 0:
        verdict = "match"
    elif len(passed) > 0:
        verdict = "partial"
    else:
        verdict = "fail"

    mismatches = [
        f"{c['criterion']}: expected {c['expected']}, observed {c['observed']}"
        for c in failed
    ]
    if wall is not None and "wall_thickness_mm" in unverified:
        mismatches.append("wall_thickness_mm: reference present but opposing planes not verified")

    return {
        "verdict": verdict,
        "checked_count": len(criteria),
        "passed_count": len(passed),
        "failed_count": len(failed),
        "unverified_criteria": unverified,
        "criteria": criteria,
        "mismatches": mismatches,
    }


def _hole_counts(rows):
    """Separate exact counts, lower bounds and missing labels on completed single solids."""
    counts = {"exact_checked": 0, "exact_passed": 0, "minimum_checked": 0, "minimum_passed": 0, "unverified": 0}
    for row in rows:
        obs = row["observed"]
        if not obs.get("valid") or obs["geometry"]["solids"] != 1:
            continue
        criteria = {c["criterion"]: c["status"] for c in row["evaluation"].get("criteria", [])}
        for name, key in (("hole_axes_exact", "exact"), ("hole_axes_min", "minimum")):
            if name in criteria:
                counts[key + "_checked"] += 1
                counts[key + "_passed"] += int(criteria[name] == "pass")
                break
        else:
            counts["unverified"] += 1
    return counts


def render_benchmark_markdown(results):
    """Generate BENCHMARK.md strictly from results.json."""
    summary = results["summary"]
    counts = _hole_counts(results["models"])
    lines = [
        "# External STEP benchmark",
        "",
        "A match means all scored criteria passed. Some labels are lower bounds or exclusions. "
        "The results do not establish manufacturing acceptance or DFM accuracy. "
        "See [source files and reference revisions](SOURCES.md) before comparing runs.",
        "",
        "Run from the repository root with the verified source models in `STEP_DIR`.",
        "",
        "```sh",
        f'python3 scripts/benchmark_external_step.py --input-dir "$STEP_DIR" --timeout {results["timeout_sec"]} --process {results["process"]}',
        "```",
        "",
        f"- **Generated UTC**: `{results['generated_at']}`",
        f"- **Code HEAD SHA**: `{results.get('git_head_sha') or 'unknown'}`",
        f"- **Ground Truth Source**: `benchmarks/external-step/SOURCES.md` (`sha256: {results['ground_truth_sources_sha256']}`)",
        f"- **Process Profile**: `{results['process']}`",
        f"- **FreeCAD Runtime**: `{results.get('freecad_bin') or 'unavailable'}`",
        "",
        "## Headline Results (Denominator = All Pre-Registered External Models)",
        "",
        "| Metric | Value |",
        "|---|---|",
        f"| Pre-registered unique external models (denominator) | **{summary['total_registered']}** (hard geometries: {summary['hard_geometry_count']}) |",
        f"| Valid & completed FreeCAD runs | {summary['completed_valid_runs']} / {summary['total_registered']} |",
        f"| **All scored criteria met (`match`)** | **{summary['exact_match_count']} / {summary['total_registered']} ({summary['exact_match_rate_pct']:.1f}%)** |",
        f"| Partial Match (`partial`) | {summary['partial_count']} |",
        f"| Algorithm / Execution Failure (`fail`) | {summary['fail_count']} (timeouts: {summary['timeout_count']}, missing/sha mismatch: {summary['acquisition_error_count']}) |",
        f"| Unverified (`unverified`) | {summary['unverified_count']} |",
        f"| Criteria passed on completed runs, excluding unverified labels | {summary['criteria_passed']} / {summary['criteria_checked']} ({summary['criteria_pass_rate_pct']:.1f}%) |",
        f"| Models with DFM rule alerts | {summary['models_with_design_dfm_findings']} |",
        f"| Models with structural confidence warnings | {summary['models_with_unverified_geometry_warning']} |",
        f"| Sum of per-model elapsed times | {summary['total_elapsed_ms']:.0f} ms |",
        "",
        "## Hole axes on completed single solids",
        "",
        f"- Exact reference counts matched on {counts['exact_passed']} of {counts['exact_checked']} models.",
        f"- Minimum counts met on {counts['minimum_passed']} of {counts['minimum_checked']} models.",
        f"- No count reference was available for {counts['unverified']} models.",
        "",
        "## Per-Model Geometry, Feature, DFM & Ground-Truth Comparison",
        "",
        "| Model ID | Category | Faces | Solids | Time (ms) | Holes (Axes / Cyl) | Bolt Patterns | Fillets | Chamfers | Part Type | DFM Score / Err / Warn | Unverified Geom | Manual Criteria (Pass/Check) | Verdict | Observed Mismatches / Notes |",
        "|---|---|---:|---:|---:|---|---|---:|---:|---|---|---|---|---|---|",
    ]

    for row in results["models"]:
        obs = row["observed"]
        ev = row["evaluation"]
        if obs.get("valid"):
            g = obs["geometry"]
            f = obs["features"]
            d = obs["dfm"]
            bp_str = (
                ", ".join(f"{bp['count']}×PCD {bp['pcd_mm']}" for bp in f.get("bolt_patterns", []))
                if f.get("bolt_patterns")
                else "0"
            )
            dfm_sum = d.get("summary") or {}
            local = f.get("component_bolt_patterns", [])
            if local:
                bp_str += f" global, {len(local)} component patterns"
            dfm_str = f"{d.get('score')} / E:{dfm_sum.get('errors', 0)} / W:{dfm_sum.get('warnings', 0)}"
            struct_reasons = d.get("structural_unverified_reasons") or []
            all_reasons = d.get("unverified_reasons") or []
            unv_str = (
                f"structural: {', '.join(struct_reasons)}"
                if struct_reasons
                else (f"axis-only ({', '.join(all_reasons)})" if all_reasons else "no")
            )
            hole_str = f"{f['coaxial_hole_axes']} / {f['cylinder_hole_segments']}"
            faces_s = str(g["faces"])
            solids_s = str(g["solids"])
            fil_s = str(f["fillet_count"])
            ch_s = str(f["chamfer_count"])
            pt_s = str(f.get("part_type"))
        else:
            faces_s = solids_s = hole_str = bp_str = fil_s = ch_s = pt_s = "-"
            dfm_str = obs.get("error_code", "ERR")
            unv_str = "-"

        crit_str = f"{ev['passed_count']}/{ev['checked_count']}"
        note_str = "; ".join(ev["mismatches"]) if ev["mismatches"] else "all checked manual criteria matched"
        for criterion in ev.get("criteria", []):
            if criterion["criterion"] == "wall_thickness_mm":
                note_str += f"; planar web {criterion['observed']} mm (reference {criterion['expected']})"
        if ev.get("unverified_criteria"):
            note_str += "; unscored: " + ", ".join(ev["unverified_criteria"])
        lines.append(
            f"| `{row['id']}` | {row['category']}{' ★' if row['is_hard_geometry'] else ''} | {faces_s} | {solids_s} | "
            f"{obs.get('wall_clock_ms', obs.get('elapsed_ms', 0)):.0f} | {hole_str} | {bp_str} | {fil_s} | {ch_s} | {pt_s} | "
            f"{dfm_str} | {unv_str} | {crit_str} | **{ev['verdict']}** | {note_str} |"
        )

    lines.extend([
        "",
        "## Per-Rule B-Rep DFM Measurements (DFM-01 through DFM-06)",
        "",
        "| Model ID | DFM-01 (Wall) | DFM-02 (Edge) | DFM-03 (Spacing) | DFM-04 (Sharp Corner) | DFM-05 (L/D) | DFM-06 (Step/Undercut) | Confidence |",
        "|---|---|---|---|---|---|---|---|",
    ])
    for row in results["models"]:
        obs = row["observed"]
        if not obs.get("valid"):
            lines.append(f"| `{row['id']}` | - | - | - | - | - | - | `{obs.get('error_code')}` |")
            continue
        rules = obs["dfm"].get("rules") or {}

        def fmt_rule(code):
            r = rules.get(code) or {}
            cnt = r.get("count", 0)
            if cnt == 0:
                return "0"
            parts = []
            if r.get("errors"):
                parts.append(f"E:{r['errors']}")
            if r.get("warnings"):
                parts.append(f"W:{r['warnings']}")
            if r.get("info"):
                parts.append(f"I:{r['info']}")
            if r.get("min_measured") is not None:
                parts.append(f"min={r['min_measured']}")
            return f"{cnt} ({', '.join(parts)})"

        lines.append(
            f"| `{row['id']}` | {fmt_rule('DFM-01')} | {fmt_rule('DFM-02')} | {fmt_rule('DFM-03')} | "
            f"{fmt_rule('DFM-04')} | {fmt_rule('DFM-05')} | {fmt_rule('DFM-06')} | `{obs['dfm'].get('confidence')}` |"
        )

    lines.extend([
        "",
        "## Observed Limitations & Separation of Findings (Evidence-Only)",
        "",
        "### 1. Design DFM Findings vs Confidence Warnings vs Algorithm Mismatches",
        f"- DFM rules raised alerts on {summary['models_with_design_dfm_findings']} models. Their individual thresholds have not been independently validated against shop measurements.",
        f"- Structural confidence warnings on {summary['models_with_unverified_geometry_warning']} models cover assemblies, freeform surfaces or ambiguous cylinders. Missing access axes are reported separately.",
        f"- **Observed algorithm / criterion mismatches** ({summary['partial_count'] + summary['fail_count']} models with partial or failed verdicts):",
    ])

    limitations = results.get("observed_limitations") or []
    if limitations:
        for item in limitations:
            lines.append(f"  - **{item['category']}** (`{', '.join(item['models'])}`): {item['observation']}")
    else:
        lines.append("  - None recorded in this run (re-verify ground-truth independence and hard-sample coverage).")

    lines.append("")
    return "\n".join(lines)


def summarize_observed_limitations(model_rows):
    """Derive strictly evidence-backed limitation bullets from actual benchmark rows."""
    buckets = {
        "hole_detection_mismatch": [],
        "bolt_pattern_mismatch": [],
        "fillet_chamfer_mismatch": [],
        "part_type_mismatch": [],
        "reference_mismatch": [],
        "multi_solid_assembly": [],
        "freeform_surfaces": [],
        "split_or_ambiguous_cylinders": [],
        "execution_or_validity_failure": [],
    }
    for row in model_rows:
        mid = row["id"]
        obs = row["observed"]
        ev = row["evaluation"]
        if not obs.get("valid"):
            buckets["execution_or_validity_failure"].append(f"{mid} ({obs.get('error_code')})")
            continue
        geom = obs["geometry"]
        feat = obs["features"]
        dfm = obs["dfm"]
        if geom["solids"] > 1:
            buckets["multi_solid_assembly"].append(f"{mid} ({geom['solids']} solids)")
        bspline_cnt = int((geom.get("surface_types") or {}).get("BSplineSurface", 0))
        if bspline_cnt > 0:
            buckets["freeform_surfaces"].append(f"{mid} ({bspline_cnt}/{geom['faces']} BSpline)")
        if feat.get("ambiguous_cylinders", 0) > 0 or feat.get("merged_split_cylinders", 0) > 0:
            buckets["split_or_ambiguous_cylinders"].append(
                f"{mid} (split={feat['merged_split_cylinders']}, ambig={feat['ambiguous_cylinders']})"
            )
        for c in ev.get("criteria", []):
            if c["status"] != "fail":
                continue
            cname = c["criterion"]
            detail = f"{mid}: exp {c['expected']} vs obs {c['observed']}"
            if "bolt" in cname:
                buckets["bolt_pattern_mismatch"].append(detail)
            elif "hole" in cname:
                buckets["hole_detection_mismatch"].append(detail)
            elif cname in ("fillets", "chamfers"):
                buckets["fillet_chamfer_mismatch"].append(detail)
            elif cname == "part_type":
                buckets["part_type_mismatch"].append(detail)
            else:
                buckets["reference_mismatch"].append(detail)

    out = []
    specs = [
        ("reference_mismatch", "Dimensional or confidence discrepancy", "A measured value or confidence flag differed from the reference."),
        ("execution_or_validity_failure", "Execution / STEP validity failures", "Failed to read, validate, or complete within timeout."),
        ("hole_detection_mismatch", "Hole count / coaxial grouping discrepancy", "Observed coaxial hole axis counts differed from manual drawing/FSI references (e.g., split/intersecting cross-drilled holes, countersunk/notched cutouts, or toroidal bores)."),
        ("bolt_pattern_mismatch", "Circular bolt-pattern detection discrepancy", "Circular bolt-pattern count or hole count differed from drawing ground truth (e.g., multi-axis inclined flanges, partial/occluded circles, or incidental co-radial holes)."),
        ("fillet_chamfer_mismatch", "Fillet / chamfer classification discrepancy", "G1 fillet or narrow chamfer counts differed from drawing/FSI callouts (e.g., conical countersinks/tapers, embossed/gear bevels, or tiny tooling radii)."),
        ("part_type_mismatch", "Part-type heuristic discrepancy", "Geometric part-type heuristic disagreed with manual part class."),
        ("multi_solid_assembly", "Multi-solid assemblies", "B-Rep DFM explicitly downgrades confidence (`unverified_geometry`) rather than treating multi-body assemblies as single machinable solids."),
        ("freeform_surfaces", "Freeform BSpline surfaces", "Models containing BSpline surfaces (cast housings, NURBS linkrods, involute gear teeth) exceed pure analytic cylinder/plane coverage."),
        ("split_or_ambiguous_cylinders", "Split seams and ambiguous cylindrical faces", "External CAD exports frequently split full cylinders across seams or cross-drill intersections, requiring merge/probe verification and occasionally leaving ambiguous faces."),
    ]
    for key, label, desc in specs:
        items = buckets[key]
        if items:
            out.append({
                "category": label,
                "models": list(dict.fromkeys(x.split(":")[0].split(" (")[0] for x in items)),
                "observation": f"{desc} Observed: {'; '.join(items)}.",
            })
    return out


def _current_git_sha():
    try:
        proc = subprocess.run(
            ["git", "-C", str(REPO_ROOT), "rev-parse", "HEAD"],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
        if proc.returncode == 0:
            return proc.stdout.strip()
    except Exception:
        pass
    return None


def run_benchmark(input_dir, output_dir, sources_md=DEFAULT_SOURCES_MD, process="machining", timeout_sec=120):
    gt = load_ground_truth_from_sources(sources_md)
    freecad_bin = _resolve_freecad_bin()
    if not freecad_bin:
        raise RuntimeError("FreeCADCmd binary not found (set FREECAD_BIN or install FreeCAD).")

    input_path = Path(input_dir)
    out_path = Path(output_dir)
    out_path.mkdir(parents=True, exist_ok=True)

    model_rows = []
    for spec in gt["models"]:
        fpath = input_path / spec["filename"]
        if not fpath.is_file():
            observed = {
                "stage": "acquisition",
                "valid": False,
                "error_code": "MISSING_FILE",
                "error": f"Registered STEP file missing in {input_path}: {spec['filename']}",
                "elapsed_ms": 0.0,
            }
            actual_sha = None
        else:
            actual_sha = sha256_file(fpath)
            if spec.get("sha256") and actual_sha != spec["sha256"]:
                observed = {
                    "stage": "acquisition",
                    "valid": False,
                    "error_code": "SHA256_MISMATCH",
                    "error": f"SHA-256 mismatch: expected {spec['sha256']}, got {actual_sha}",
                    "elapsed_ms": 0.0,
                }
            else:
                observed = run_model_in_subprocess(
                    freecad_bin,
                    fpath,
                    process=process,
                    timeout_sec=timeout_sec,
                )

        evaluation = evaluate_model_against_ground_truth(spec["expected"], observed)
        print(f"{spec['id']}: {evaluation['verdict']} ({observed.get('elapsed_ms', 0):.0f} ms)", flush=True)
        model_rows.append({
            "id": spec["id"],
            "filename": spec["filename"],
            "expected_sha256": spec.get("sha256"),
            "observed_sha256": actual_sha,
            "category": spec["category"],
            "is_hard_geometry": bool(spec.get("is_hard_geometry", False)),
            "ground_truth_source": spec.get("ground_truth_source"),
            "manual_notes": spec.get("notes"),
            "expected": spec["expected"],
            "observed": observed,
            "evaluation": evaluation,
        })

    total = len(model_rows)
    match_cnt = sum(1 for r in model_rows if r["evaluation"]["verdict"] == "match")
    partial_cnt = sum(1 for r in model_rows if r["evaluation"]["verdict"] == "partial")
    fail_cnt = sum(1 for r in model_rows if r["evaluation"]["verdict"] == "fail")
    unv_cnt = sum(1 for r in model_rows if r["evaluation"]["verdict"] == "unverified")
    timeout_cnt = sum(1 for r in model_rows if r["observed"].get("error_code") == "TIMEOUT")
    acq_err_cnt = sum(
        1 for r in model_rows if r["observed"].get("error_code") in ("MISSING_FILE", "SHA256_MISMATCH")
    )
    completed_valid = sum(1 for r in model_rows if r["observed"].get("valid"))
    crit_checked = sum(r["evaluation"]["checked_count"] for r in model_rows)
    crit_passed = sum(r["evaluation"]["passed_count"] for r in model_rows)
    design_dfm_models = sum(
        1
        for r in model_rows
        if r["observed"].get("valid")
        and (
            (r["observed"]["dfm"].get("summary") or {}).get("errors", 0) > 0
            or (r["observed"]["dfm"].get("summary") or {}).get("warnings", 0) > 0
        )
    )
    unv_geom_models = sum(
        1
        for r in model_rows
        if r["observed"].get("valid") and r["observed"]["dfm"].get("structural_unverified_geometry")
    )
    total_ms = round(sum(float(r["observed"].get("wall_clock_ms", r["observed"].get("elapsed_ms", 0.0))) for r in model_rows), 2)

    results = {
        "schema_version": "1.1",
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "git_head_sha": _current_git_sha(),
        "freecad_bin": os.path.basename(freecad_bin),
        "process": process,
        "timeout_sec": timeout_sec,
        "ground_truth_sources_sha256": gt["sources_md_sha256"],
        "summary": {
            "completed_single_solid_hole_counts": _hole_counts(model_rows),
            "total_registered": total,
            "hard_geometry_count": sum(1 for r in model_rows if r["is_hard_geometry"]),
            "completed_valid_runs": completed_valid,
            "exact_match_count": match_cnt,
            "exact_match_rate": round(match_cnt / total, 4) if total else 0.0,
            "exact_match_rate_pct": round((match_cnt / total) * 100.0, 1) if total else 0.0,
            "partial_count": partial_cnt,
            "fail_count": fail_cnt,
            "unverified_count": unv_cnt,
            "timeout_count": timeout_cnt,
            "acquisition_error_count": acq_err_cnt,
            "criteria_checked": crit_checked,
            "criteria_passed": crit_passed,
            "criteria_pass_rate_pct": round((crit_passed / crit_checked) * 100.0, 1) if crit_checked else 0.0,
            "models_with_design_dfm_findings": design_dfm_models,
            "models_with_unverified_geometry_warning": unv_geom_models,
            "total_elapsed_ms": total_ms,
        },
        "observed_limitations": summarize_observed_limitations(model_rows),
        "models": model_rows,
    }

    results_json_path = out_path / "results.json"
    benchmark_md_path = out_path / "BENCHMARK.md"
    results_json_path.write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
    benchmark_md_path.write_text(render_benchmark_markdown(results), encoding="utf-8")
    return results, results_json_path, benchmark_md_path


def build_arg_parser():
    parser = argparse.ArgumentParser(
        description=(
            "Run FreeCAD B-Rep validity, feature extraction, and DFM benchmarks "
            "on registered external STEP models and generate results.json + BENCHMARK.md."
        )
    )
    parser.add_argument(
        "--input-dir",
        required=False,
        help="Directory containing the downloaded external STEP files registered in SOURCES.md.",
    )
    parser.add_argument(
        "--output-dir",
        default=str(DEFAULT_OUTPUT_DIR),
        help="Output directory where results.json and BENCHMARK.md will be written (default: benchmarks/external-step).",
    )
    parser.add_argument(
        "--sources-md",
        default=str(DEFAULT_SOURCES_MD),
        help="Path to SOURCES.md containing the frozen pre-run manual ground-truth JSON block.",
    )
    parser.add_argument(
        "--process",
        default="machining",
        choices=["machining", "casting", "sheet_metal", "3d_printing"],
        help="DFM manufacturing process profile (default: machining).",
    )
    parser.add_argument(
        "--timeout",
        type=int,
        default=120,
        help="Per-model FreeCADCmd timeout in seconds (default: 120).",
    )
    parser.add_argument(
        "--render-only",
        action="store_true",
        help="Regenerate BENCHMARK.md from an existing results.json in --output-dir without re-running FreeCAD.",
    )
    return parser


def main(argv=None):
    # Subprocess worker mode invoked inside FreeCADCmd
    worker_file = os.environ.get("FCAD_BENCH_WORKER_FILE")
    if worker_file:
        worker_process = os.environ.get("FCAD_BENCH_WORKER_PROCESS", "machining")
        payload = _run_single_model_worker(worker_file, process=worker_process)
        sys.stdout.write("\n__BENCH_RESULT__:" + json.dumps(payload) + "\n")
        sys.stdout.flush()
        return 0

    parser = build_arg_parser()
    args = parser.parse_args(argv)

    if args.render_only:
        out_path = Path(args.output_dir)
        results_json_path = out_path / "results.json"
        results = json.loads(results_json_path.read_text(encoding="utf-8"))
        md_path = out_path / "BENCHMARK.md"
        md_path.write_text(render_benchmark_markdown(results), encoding="utf-8")
        print(f"Rendered {md_path} from {results_json_path}")
        return 0

    if not args.input_dir:
        parser.error("--input-dir is required unless --render-only is set")

    results, json_path, md_path = run_benchmark(
        input_dir=args.input_dir,
        output_dir=args.output_dir,
        sources_md=args.sources_md,
        process=args.process,
        timeout_sec=args.timeout,
    )
    s = results["summary"]
    print(f"External STEP Benchmark complete: {s['completed_valid_runs']}/{s['total_registered']} valid")
    print(f"  All scored criteria met: {s['exact_match_count']}/{s['total_registered']} ({s['exact_match_rate_pct']:.1f}%)")
    print(f"  Partial: {s['partial_count']}, Fail: {s['fail_count']}, Unverified: {s['unverified_count']}")
    print(f"  Results JSON: {json_path}")
    print(f"  Markdown report: {md_path}")
    return 0


# FreeCADCmd executes scripts under their stem name, not __main__.
if __name__ == "__main__" or (
    len(sys.argv) > 1
    and os.path.realpath(sys.argv[1]) == os.path.realpath(__file__)
):
    sys.exit(main())
