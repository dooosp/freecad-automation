#!/usr/bin/env python3
"""Unit tests for A6 external STEP benchmark runner, denominator accounting, and Markdown rendering."""

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
SOURCES_MD = ROOT / "benchmarks" / "external-step" / "SOURCES.md"

sys.path.insert(0, str(SCRIPTS))

import benchmark_external_step as bench  # noqa: E402


class TestBenchmarkExternalStep(unittest.TestCase):
    def test_count_summary_never_combines_bounds_or_assemblies_with_exact_checks(self):
        def row(name, status="pass", solids=1):
            return {
                "observed": {"valid": True, "geometry": {"solids": solids}},
                "evaluation": {"criteria": [{"criterion": name, "status": status}]},
            }
        summary = bench._hole_counts([
            row("hole_axes_exact"), row("hole_axes_exact", "fail"), row("hole_axes_min"),
            row("solid_count"), row("hole_axes_min", solids=2), {"observed": {"valid": False}},
        ])
        self.assertEqual(summary, {"exact_checked": 2, "exact_passed": 1,
                                   "minimum_checked": 1, "minimum_passed": 1, "unverified": 1})

    def test_cli_help_matches_documented_options(self):
        proc = subprocess.run(
            [sys.executable, str(SCRIPTS / "benchmark_external_step.py"), "--help"],
            capture_output=True,
            text=True,
            cwd=str(ROOT),
            timeout=15,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        for flag in ("--input-dir", "--output-dir", "--sources-md", "--process", "--timeout", "--render-only"):
            self.assertIn(flag, proc.stdout)

    def test_sources_md_has_at_least_12_unique_external_models(self):
        gt = bench.load_ground_truth_from_sources(SOURCES_MD)
        models = gt["models"]
        self.assertGreaterEqual(len(models), 12)
        self.assertTrue(gt["frozen_before_engine_run"])
        ids = [m["id"] for m in models]
        shas = [m["sha256"] for m in models]
        self.assertEqual(len(ids), len(set(ids)), "Duplicate model IDs in SOURCES.md")
        self.assertEqual(len(shas), len(set(shas)), "Duplicate model SHA-256 hashes in SOURCES.md")
        for m in models:
            self.assertRegex(m["sha256"], r"^[a-f0-9]{64}$", f"Invalid SHA-256 length for {m['id']}")
        hard_count = sum(1 for m in models if m.get("is_hard_geometry"))
        self.assertGreaterEqual(hard_count, 3)

    def test_worker_extracts_nested_features_and_dfm_rules_on_real_fixture(self):
        fc_bin = bench._resolve_freecad_bin()
        if not fc_bin:
            self.skipTest("FreeCADCmd unavailable")
        fixture = ROOT / "tests" / "fixtures" / "imports" / "machined_hole_pattern.step"
        obs = bench.run_model_in_subprocess(fc_bin, fixture, process="machining", timeout_sec=60)
        self.assertTrue(obs["valid"], obs)
        self.assertGreater(obs["features"]["coaxial_hole_axes"], 0)
        self.assertGreater(obs["features"]["cylinder_hole_segments"], 0)
        self.assertIn(obs["dfm"]["confidence"], ("high", "medium", "low"))
        self.assertIsInstance(obs["dfm"]["unverified_reasons"], list)
        self.assertIsInstance(obs["dfm"]["structural_unverified_geometry"], bool)
        self.assertGreater(obs["geometry"]["dominant_plane_gap_mm"], 0)

    def test_evaluator_keeps_failures_and_separates_verdicts(self):
        expected = {
            "solid_count": 1,
            "hole_axes_exact": 4,
            "hole_axes_tol": 0,
            "bolt_pattern_count_exact": 1,
            "bolt_pattern_expected_holes": 4,
            "has_fillets": True,
            "fillets_min": 2,
            "has_chamfers": False,
            "part_type_constraint": "not_shaft",
            "expected_unverified_geometry": False,
        }
        good_obs = {
            "valid": True,
            "geometry": {"faces": 20, "solids": 1, "surface_types": {}},
            "features": {
                "part_type": "housing",
                "coaxial_hole_axes": 4,
                "cylinder_hole_segments": 4,
                "ambiguous_cylinders": 0,
                "bolt_pattern_count": 1,
                "bolt_patterns": [{"count": 4, "pcd_mm": 44.0}],
                "fillet_count": 4,
                "chamfer_count": 0,
            },
            "dfm": {"success": True, "score": 85, "unverified_geometry": False, "unverified_reasons": []},
        }
        res_ok = bench.evaluate_model_against_ground_truth(expected, good_obs)
        self.assertEqual(res_ok["verdict"], "match")
        self.assertEqual(res_ok["failed_count"], 0)
        bad_dfm = dict(good_obs, dfm={"success": False})
        self.assertEqual(bench.evaluate_model_against_ground_truth(expected, bad_dfm)["verdict"], "fail")
        missing = bench.evaluate_model_against_ground_truth(dict(expected, wall_thickness_mm=3), good_obs)
        self.assertIn("wall_thickness_mm", missing["unverified_criteria"])
        self.assertEqual(missing["verdict"], "partial")
        web = dict(good_obs, geometry=dict(good_obs["geometry"], dominant_plane_gap_mm=3.05))
        for target, verdict in [(3, "match"), (10000, "partial")]:
            result = bench.evaluate_model_against_ground_truth(dict(expected, wall_thickness_mm=target), web)
            self.assertEqual(result["verdict"], verdict)
            self.assertNotIn("wall_thickness_mm", result["unverified_criteria"])
        bad_pitch = bench.evaluate_model_against_ground_truth(dict(expected, bolt_pattern_pcd_mm=52), good_obs)
        self.assertEqual(bad_pitch["verdict"], "partial")
        self.assertEqual(bad_pitch["failed_count"], 1)

        partial_obs = json.loads(json.dumps(good_obs))
        partial_obs["features"]["coaxial_hole_axes"] = 3
        res_partial = bench.evaluate_model_against_ground_truth(expected, partial_obs)
        self.assertEqual(res_partial["verdict"], "partial")
        self.assertEqual(res_partial["failed_count"], 1)

        timeout_obs = {"valid": False, "error_code": "TIMEOUT", "error": "timed out"}
        res_fail = bench.evaluate_model_against_ground_truth(expected, timeout_obs)
        self.assertEqual(res_fail["verdict"], "fail")

    def test_render_benchmark_markdown_from_results_json(self):
        fake_results = {
            "schema_version": "1.0",
            "generated_at": "2026-12-18T00:00:00Z",
            "git_head_sha": "deadbeef",
            "freecad_bin": "freecadcmd",
            "process": "machining",
            "timeout_sec": 120,
            "ground_truth_sources_sha256": "a" * 64,
            "summary": {
                "total_registered": 2,
                "hard_geometry_count": 1,
                "completed_valid_runs": 1,
                "exact_match_count": 1,
                "exact_match_rate": 0.5,
                "exact_match_rate_pct": 50.0,
                "partial_count": 0,
                "fail_count": 1,
                "unverified_count": 0,
                "timeout_count": 1,
                "acquisition_error_count": 0,
                "criteria_checked": 3,
                "criteria_passed": 3,
                "criteria_pass_rate_pct": 100.0,
                "models_with_design_dfm_findings": 1,
                "models_with_unverified_geometry_warning": 0,
                "total_elapsed_ms": 1500.0,
            },
            "observed_limitations": [
                {
                    "category": "Execution / STEP validity failures",
                    "models": ["m2"],
                    "observation": "Timeout observed.",
                }
            ],
            "models": [
                {
                    "id": "m1",
                    "category": "bracket",
                    "is_hard_geometry": False,
                    "observed": {
                        "valid": True,
                        "elapsed_ms": 500.0,
                        "geometry": {"faces": 12, "solids": 1},
                        "features": {
                            "coaxial_hole_axes": 2,
                            "cylinder_hole_segments": 2,
                            "bolt_patterns": [],
                            "fillet_count": 0,
                            "chamfer_count": 0,
                            "part_type": "block",
                        },
                        "dfm": {
                            "score": 80,
                            "confidence": "high",
                            "unverified_geometry": False,
                            "unverified_reasons": [],
                            "summary": {"errors": 1, "warnings": 0},
                            "rules": {},
                        },
                    },
                    "evaluation": {"verdict": "match", "passed_count": 3, "checked_count": 3, "mismatches": []},
                },
                {
                    "id": "m2",
                    "category": "gear",
                    "is_hard_geometry": True,
                    "observed": {"valid": False, "elapsed_ms": 1000.0, "error_code": "TIMEOUT"},
                    "evaluation": {"verdict": "fail", "passed_count": 0, "checked_count": 0, "mismatches": ["TIMEOUT"]},
                },
            ],
        }
        md = bench.render_benchmark_markdown(fake_results)
        self.assertIn("1 / 2 (50.0%)", md)
        self.assertIn("`m1`", md)
        self.assertIn("`m2`", md)
        self.assertIn("TIMEOUT", md)

        with tempfile.TemporaryDirectory() as td:
            p_json = Path(td) / "results.json"
            p_json.write_text(json.dumps(fake_results), encoding="utf-8")
            proc = subprocess.run(
                [sys.executable, str(SCRIPTS / "benchmark_external_step.py"), "--output-dir", td, "--render-only"],
                capture_output=True,
                text=True,
                cwd=str(ROOT),
                timeout=15,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertTrue((Path(td) / "BENCHMARK.md").is_file())


if __name__ == "__main__":
    unittest.main(verbosity=2)
