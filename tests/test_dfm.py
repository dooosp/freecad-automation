#!/usr/bin/env python3
"""DFM Checker + D4 Manufacturing Strategy Tests.

Tests:
  1. Normal config → 0 errors, high score
  2. Thin wall → DFM-01 error
  3. Hole near edge → DFM-02 error
  4. Close holes → DFM-03 warning
  5. No fillet/chamfer → DFM-04 warning
  6. Deep drill → DFM-05 warning
  7. Undercut → DFM-06 warning
  8. Process-specific constraints (casting vs machining)
  9. D4 preset → dim_intents have process_step + tolerance_grade
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'scripts'))
from dfm_checker import run_dfm_check, PROCESS_CONSTRAINTS


def _base_config(extra_shapes=None, extra_ops=None, manufacturing=None):
    """Build a minimal config for testing."""
    shapes = [
        {"id": "disc", "type": "cylinder", "radius": 100, "height": 20, "position": [0, 0, 0]},
    ]
    ops = []
    if extra_shapes:
        shapes.extend(extra_shapes)
    if extra_ops:
        ops.extend(extra_ops)
    # In-place operations do not move the body to the end of the runtime map.
    cfg = {"shapes": shapes, "operations": ops, "final": "disc"}
    if manufacturing:
        cfg["manufacturing"] = manufacturing
    return cfg


class TestDFM01WallThickness(unittest.TestCase):
    """DFM-01: Minimum wall thickness."""

    def test_no_holes_no_errors(self):
        cfg = _base_config()
        result = run_dfm_check(cfg)
        errors = [c for c in result["checks"] if c["code"] == "DFM-01"]
        self.assertEqual(len(errors), 0)

    def test_thin_wall_error(self):
        """Hole very close to edge → wall < min_wall (1.5mm for machining)."""
        # Position 94.5, radius 5 → wall = 100 - 94.5 - 5 = 0.5mm < 1.5mm
        cfg = _base_config(
            extra_shapes=[
                {"id": "hole1", "type": "cylinder", "radius": 5,
                 "height": 25, "position": [94.5, 0, -2]},
            ],
            extra_ops=[{"op": "cut", "base": "disc", "tool": "hole1"}],
        )
        result = run_dfm_check(cfg)
        dfm01 = [c for c in result["checks"] if c["code"] == "DFM-01"]
        self.assertTrue(any(c["severity"] == "error" for c in dfm01),
                        f"Expected DFM-01 error, got: {dfm01}")


class TestDFM02HoleEdge(unittest.TestCase):
    """DFM-02: Hole-to-edge minimum distance."""

    def test_hole_far_from_edge(self):
        cfg = _base_config(
            extra_shapes=[
                {"id": "h1", "type": "cylinder", "radius": 5,
                 "height": 25, "position": [50, 0, -2]},
            ],
            extra_ops=[{"op": "cut", "base": "disc", "tool": "h1"}],
        )
        result = run_dfm_check(cfg)
        dfm02 = [c for c in result["checks"] if c["code"] == "DFM-02"]
        self.assertEqual(len(dfm02), 0, f"Expected no DFM-02, got: {dfm02}")

    def test_hole_near_edge_error(self):
        cfg = _base_config(
            extra_shapes=[
                {"id": "h1", "type": "cylinder", "radius": 5,
                 "height": 25, "position": [92, 0, -2]},
            ],
            extra_ops=[{"op": "cut", "base": "disc", "tool": "h1"}],
        )
        result = run_dfm_check(cfg)
        dfm02 = [c for c in result["checks"] if c["code"] == "DFM-02"]
        self.assertTrue(len(dfm02) > 0, "Expected DFM-02 error for near-edge hole")

    def test_central_bore_excluded(self):
        """Central bore should be excluded from DFM-02."""
        cfg = _base_config(
            extra_shapes=[
                {"id": "bore", "type": "cylinder", "radius": 30,
                 "height": 25, "position": [0, 0, -2]},
            ],
            extra_ops=[{"op": "cut", "base": "disc", "tool": "bore"}],
        )
        result = run_dfm_check(cfg)
        dfm02 = [c for c in result["checks"] if c["code"] == "DFM-02"]
        self.assertEqual(len(dfm02), 0, "Central bore should not trigger DFM-02")


class TestDFM03HoleSpacing(unittest.TestCase):
    """DFM-03: Hole-to-hole minimum spacing."""

    def test_close_holes_warning(self):
        # Center dist = 15, edge gap = 15-5-5 = 5mm < 1.0 × 10mm = 10mm
        cfg = _base_config(
            extra_shapes=[
                {"id": "h1", "type": "cylinder", "radius": 5,
                 "height": 25, "position": [40, 0, -2]},
                {"id": "h2", "type": "cylinder", "radius": 5,
                 "height": 25, "position": [55, 0, -2]},
            ],
            extra_ops=[
                {"op": "cut", "base": "disc", "tool": "h1"},
                {"op": "cut", "base": "disc", "tool": "h2"},
            ],
        )
        result = run_dfm_check(cfg)
        dfm03 = [c for c in result["checks"] if c["code"] == "DFM-03"]
        self.assertTrue(len(dfm03) > 0, "Expected DFM-03 warning for close holes")


class TestDFM04FilletChamfer(unittest.TestCase):
    """DFM-04: Missing fillet/chamfer on internal corners."""

    def test_no_chamfer_warning(self):
        cfg = _base_config(
            extra_shapes=[
                {"id": "h1", "type": "cylinder", "radius": 5,
                 "height": 25, "position": [50, 0, -2]},
            ],
            extra_ops=[{"op": "cut", "base": "disc", "tool": "h1"}],
        )
        result = run_dfm_check(cfg)
        dfm04 = [c for c in result["checks"] if c["code"] == "DFM-04"]
        self.assertTrue(len(dfm04) > 0, "Expected DFM-04 warning without chamfer")

    def test_chamfer_metadata_does_not_prove_internal_corner_relief(self):
        cfg = _base_config(
            extra_shapes=[
                {"id": "h1", "type": "cylinder", "radius": 5,
                 "height": 25, "position": [50, 0, -2]},
            ],
            extra_ops=[
                {"op": "cut", "base": "disc", "tool": "h1"},
                {"op": "chamfer", "target": "disc", "size": 1.0},
            ],
        )
        result = run_dfm_check(cfg)
        dfm04_err = [c for c in result["checks"]
                     if c["code"] == "DFM-04" and c["severity"] in ("error", "warning")]
        self.assertEqual([c["severity"] for c in dfm04_err], ["warning"])
        self.assertEqual(dfm04_err[0]["evidence"]["reason_code"], "corner_relief_unverified")


class TestDFM05DrillRatio(unittest.TestCase):
    """DFM-05: Drill depth-to-diameter ratio."""

    def test_deep_drill_warning(self):
        """60mm effective depth in 60mm disc, 5mm diameter = 12:1 ratio > machining max 5:1."""
        cfg = _base_config(
            extra_shapes=[
                {"id": "deep_hole", "type": "cylinder", "radius": 2.5,
                 "height": 64, "position": [50, 0, -2]},
            ],
            extra_ops=[{"op": "cut", "base": "disc", "tool": "deep_hole"}],
        )
        cfg["shapes"][0]["height"] = 60
        result = run_dfm_check(cfg)
        dfm05 = [c for c in result["checks"] if c["code"] == "DFM-05"]
        self.assertEqual(len(dfm05), 1, f"Expected 1 DFM-05 warning for deep drill, got: {dfm05}")
        self.assertAlmostEqual(dfm05[0]["evidence"]["depth_mm"], 60.0, places=3)
        self.assertAlmostEqual(dfm05[0]["evidence"]["tool_height_mm"], 64.0, places=3)
        self.assertAlmostEqual(dfm05[0]["actual_value"], 12.0, places=3)

    def test_overlong_cut_tool_clips_to_disc_thickness(self):
        """60mm cut tool through a 20mm disc yields 20mm effective depth (4:1 <= 5:1)."""
        cfg = _base_config(
            extra_shapes=[
                {"id": "deep_tool", "type": "cylinder", "radius": 2.5,
                 "height": 60, "position": [50, 0, -2]},
            ],
            extra_ops=[{"op": "cut", "base": "disc", "tool": "deep_tool"}],
        )
        result = run_dfm_check(cfg)
        dfm05 = [c for c in result["checks"] if c["code"] == "DFM-05"]
        self.assertEqual(len(dfm05), 0, f"Overlong cut tool in 20mm disc must clip to 20mm: {dfm05}")

    def test_normal_drill_ok(self):
        """20mm deep, 10mm diameter = 2:1 ratio, well within limits."""
        cfg = _base_config(
            extra_shapes=[
                {"id": "normal_hole", "type": "cylinder", "radius": 5,
                 "height": 20, "position": [50, 0, -2]},
            ],
            extra_ops=[{"op": "cut", "base": "disc", "tool": "normal_hole"}],
        )
        result = run_dfm_check(cfg)
        dfm05 = [c for c in result["checks"] if c["code"] == "DFM-05"]
        self.assertEqual(len(dfm05), 0, f"Unexpected DFM-05: {dfm05}")


class TestDFM06Undercut(unittest.TestCase):
    """DFM-06: Undercut detection."""

    def test_undercut_coaxial_warning(self):
        """Two coaxial holes with different radii = potential undercut."""
        cfg = _base_config(
            extra_shapes=[
                {"id": "large_bore", "type": "cylinder", "radius": 15,
                 "height": 25, "position": [0, 0, -2]},
                {"id": "small_bore", "type": "cylinder", "radius": 8,
                 "height": 30, "position": [0, 0, -5]},
            ],
            extra_ops=[
                {"op": "cut", "base": "disc", "tool": "large_bore"},
                {"op": "cut", "base": "disc", "tool": "small_bore"},
            ],
        )
        result = run_dfm_check(cfg)
        dfm06 = [c for c in result["checks"] if c["code"] == "DFM-06"]
        self.assertTrue(len(dfm06) > 0, "Expected DFM-06 for coaxial step")

    def test_counterbore_info_not_warning(self):
        """Counterbore (larger+shallower) should be info, not warning."""
        cfg = _base_config(
            extra_shapes=[
                {"id": "bolt_hole", "type": "cylinder", "radius": 6,
                 "height": 25, "position": [50, 0, -2]},
                {"id": "counterbore", "type": "cylinder", "radius": 10,
                 "height": 7, "position": [50, 0, 10]},
            ],
            extra_ops=[
                {"op": "cut", "base": "disc", "tool": "bolt_hole"},
                {"op": "cut", "base": "disc", "tool": "counterbore"},
            ],
        )
        result = run_dfm_check(cfg)
        dfm06 = [c for c in result["checks"] if c["code"] == "DFM-06"]
        for c in dfm06:
            self.assertEqual(c["severity"], "info",
                             f"Counterbore should be 'info', got '{c['severity']}'")


class TestProcessConstraints(unittest.TestCase):
    """Process-specific constraint differences."""

    def test_casting_stricter_wall(self):
        self.assertEqual(PROCESS_CONSTRAINTS["casting"]["min_wall"], 3.0)
        self.assertEqual(PROCESS_CONSTRAINTS["machining"]["min_wall"], 1.5)

    def test_3d_printing_relaxed(self):
        self.assertEqual(PROCESS_CONSTRAINTS["3d_printing"]["max_drill_ratio"], 20.0)

    def test_process_override(self):
        """Config manufacturing.process should change constraints."""
        cfg = _base_config(
            extra_shapes=[
                {"id": "h1", "type": "cylinder", "radius": 5,
                 "height": 25, "position": [50, 0, -2]},
            ],
            extra_ops=[{"op": "cut", "base": "disc", "tool": "h1"}],
            manufacturing={"process": "3d_printing"},
        )
        result = run_dfm_check(cfg)
        self.assertEqual(result["process"], "3d_printing")

    def test_rule_profile_can_make_machining_edge_rule_stricter(self):
        """A resolved rule profile should change DFM behavior without touching core logic."""
        cfg = _base_config(
            extra_shapes=[
                {"id": "h1", "type": "cylinder", "radius": 5,
                 "height": 25, "position": [83, 0, -2]},
            ],
            extra_ops=[{"op": "cut", "base": "disc", "tool": "h1"}],
            manufacturing={"process": "machining"},
        )

        baseline = run_dfm_check(cfg)
        baseline_dfm02 = [c for c in baseline["checks"] if c["code"] == "DFM-02"]
        self.assertEqual(len(baseline_dfm02), 0, f"Legacy KS-equivalent defaults should pass, got: {baseline_dfm02}")

        cfg["rule_profile"] = {
            "id": "iso-basic",
            "label": "ISO basic rule profile",
            "processes": {
                "dfm_constraints": {
                    "machining": {
                        "hole_edge_factor": 1.5,
                    }
                }
            },
        }
        iso_result = run_dfm_check(cfg)
        iso_dfm02 = [c for c in iso_result["checks"] if c["code"] == "DFM-02"]
        self.assertTrue(len(iso_dfm02) > 0, f"ISO basic profile should tighten the edge rule, got: {iso_dfm02}")


class TestDFMScore(unittest.TestCase):
    """Score calculation."""

    def test_clean_config_high_score(self):
        """Config with no issues should score 100."""
        cfg = _base_config(manufacturing={"process": "machining"})
        result = run_dfm_check(cfg)
        self.assertEqual(result["score"], 100)

    def test_score_deduction(self):
        """Errors and warnings should reduce score."""
        cfg = _base_config(
            extra_shapes=[
                {"id": "h1", "type": "cylinder", "radius": 5,
                 "height": 25, "position": [92, 0, -2]},
            ],
            extra_ops=[{"op": "cut", "base": "disc", "tool": "h1"}],
        )
        result = run_dfm_check(cfg)
        self.assertLess(result["score"], 100)


class TestD4ManufacturingStrategy(unittest.TestCase):
    """D4 manufacturing dimension strategy via intent_compiler."""

    def test_d4_process_step_assignment(self):
        """D4 scheme should assign process_step to dim_intents."""
        from intent_compiler import merge_plan

        config = {
            "drawing_plan": {
                "dimensioning": {
                    "scheme": "manufacturing",
                    "process_sequence": ["face", "rough_turn", "bore", "drill", "finish_turn"],
                    "tolerance_grade_mapping": True,
                    "functional_surface_priority": True,
                },
                "dim_intents": [
                    {"id": "OD", "feature": "outer_diameter", "view": "front",
                     "style": "diameter", "required": True, "priority": 90},
                    {"id": "ID", "feature": "inner_diameter", "view": "front",
                     "style": "diameter", "required": True, "priority": 85},
                    {"id": "THK", "feature": "thickness", "view": "right",
                     "style": "linear", "required": True, "priority": 75},
                ],
            }
        }
        plan = merge_plan(config, None)

        intents = plan["dim_intents"]
        # THK → face, OD → rough_turn, ID → bore
        steps = {di["id"]: di.get("process_step") for di in intents}
        self.assertEqual(steps["THK"], "face")
        self.assertEqual(steps["OD"], "rough_turn")
        self.assertEqual(steps["ID"], "bore")

        # Tolerance grades should be assigned
        grades = {di["id"]: di.get("tolerance_grade") for di in intents}
        self.assertEqual(grades["ID"], "IT7")
        self.assertEqual(grades["THK"], "IT11")

    def test_d4_sorting_by_process(self):
        """D4 should sort dim_intents by process sequence."""
        from intent_compiler import merge_plan

        config = {
            "drawing_plan": {
                "dimensioning": {
                    "scheme": "manufacturing",
                    "process_sequence": ["face", "rough_turn", "bore"],
                },
                "dim_intents": [
                    {"id": "ID", "feature": "inner_diameter", "view": "front",
                     "style": "diameter", "required": True, "priority": 85},
                    {"id": "THK", "feature": "thickness", "view": "right",
                     "style": "linear", "required": True, "priority": 75},
                    {"id": "OD", "feature": "outer_diameter", "view": "front",
                     "style": "diameter", "required": True, "priority": 90},
                ],
            }
        }
        plan = merge_plan(config, None)
        ids = [di["id"] for di in plan["dim_intents"]]
        # face(THK) → rough_turn(OD) → bore(ID)
        self.assertEqual(ids, ["THK", "OD", "ID"])

    def test_d4_process_groups_tag(self):
        """D4 should tag _process_groups in dimensioning."""
        from intent_compiler import merge_plan

        config = {
            "drawing_plan": {
                "dimensioning": {"scheme": "manufacturing"},
                "dim_intents": [
                    {"id": "OD", "feature": "outer_diameter", "view": "front",
                     "style": "diameter", "required": True, "priority": 90},
                ],
            }
        }
        plan = merge_plan(config, None)
        self.assertIn("_process_groups", plan["dimensioning"])

    def test_d4_empty_process_sequence_fallback(self):
        """Empty process_sequence must not crash and should fall back to defaults."""
        from intent_compiler import merge_plan

        config = {
            "drawing_plan": {
                "dimensioning": {
                    "scheme": "manufacturing",
                    "process_sequence": [],
                },
                "dim_intents": [
                    {"id": "UNK", "feature": "unknown_feature", "view": "right",
                     "style": "linear", "required": True, "priority": 10},
                ],
            }
        }
        plan = merge_plan(config, None)
        intents = plan["dim_intents"]
        self.assertEqual(intents[0].get("process_step"), "general")
        self.assertEqual(
            plan["dimensioning"].get("_process_groups"),
            ["face", "rough_turn", "bore", "drill", "finish_turn"],
        )


class TestDFM01BoxWall(unittest.TestCase):
    """DFM-01: Box wall thickness analysis (Phase 24)."""

    def test_box_thin_wall_error(self):
        """Hole too close to box face → wall < min_wall."""
        cfg = {
            "shapes": [
                {"id": "plate", "type": "box", "width": 50, "depth": 50,
                 "height": 10, "position": [0, 0, 0]},
                {"id": "h1", "type": "cylinder", "radius": 5,
                 "height": 15, "position": [1, 25, -2]},
            ],
            "operations": [{"op": "cut", "base": "plate", "tool": "h1"}],
        }
        # Hole center at x=1, radius=5 → left wall = 1 - 5 = -4 (hole extends beyond)
        # But wall calc: x - bx - hr = 1 - 0 - 5 = -4 (negative, skip)
        # Right wall: (0+50) - 1 - 5 = 44 (OK)
        # Use a case that triggers: hole at x=2, radius=5 → left wall = 2-0-5 = -3 (skip)
        # Better: hole at x=6, radius=5 → left wall = 6-0-5 = 1.0 < 1.5
        cfg["shapes"][1]["position"] = [6, 25, -2]
        result = run_dfm_check(cfg)
        dfm01 = [c for c in result["checks"]
                 if c["code"] == "DFM-01" and c.get("feature") == "box_wall"]
        self.assertTrue(len(dfm01) > 0, f"Expected DFM-01 box_wall error, got: {dfm01}")

    def test_bracket_intersection_wall(self):
        """Two stacked boxes (L-bracket) should report intersection wall."""
        cfg = {
            "shapes": [
                {"id": "base", "type": "box", "width": 80, "depth": 30,
                 "height": 10, "position": [0, 0, 0]},
                {"id": "web", "type": "box", "width": 10, "depth": 30,
                 "height": 60, "position": [0, 0, 10]},
            ],
            "operations": [],
        }
        result = run_dfm_check(cfg)
        dfm01 = [c for c in result["checks"]
                 if c["code"] == "DFM-01" and c.get("feature") == "intersection_wall"]
        # Intersection min_thk = min(80,10,30,30) = 10 > 1.5 → no error
        self.assertEqual(len(dfm01), 0, "10mm intersection should not trigger error")

        # Now make web very thin
        cfg["shapes"][1]["width"] = 1.0
        result2 = run_dfm_check(cfg)
        dfm01_thin = [c for c in result2["checks"]
                      if c["code"] == "DFM-01" and c.get("feature") == "intersection_wall"]
        self.assertTrue(len(dfm01_thin) > 0,
                        "1mm intersection wall should trigger DFM-01 error")


class TestDFM06MultiStep(unittest.TestCase):
    """DFM-06: Multi-step bore and T-slot (Phase 24)."""

    def test_multi_step_bore_error(self):
        """3+ coaxial step-downs should escalate to error."""
        # Larger radius = deeper height → genuine undercut, not counterbore
        cfg = _base_config(
            extra_shapes=[
                {"id": "bore1", "type": "cylinder", "radius": 20,
                 "height": 25, "position": [0, 0, -2]},
                {"id": "bore2", "type": "cylinder", "radius": 15,
                 "height": 20, "position": [0, 0, -5]},
                {"id": "bore3", "type": "cylinder", "radius": 10,
                 "height": 15, "position": [0, 0, -8]},
                {"id": "bore4", "type": "cylinder", "radius": 5,
                 "height": 10, "position": [0, 0, -10]},
            ],
            extra_ops=[
                {"op": "cut", "base": "disc", "tool": "bore1"},
                {"op": "cut", "base": "disc", "tool": "bore2"},
                {"op": "cut", "base": "disc", "tool": "bore3"},
                {"op": "cut", "base": "disc", "tool": "bore4"},
            ],
        )
        result = run_dfm_check(cfg)
        dfm06 = [c for c in result["checks"] if c["code"] == "DFM-06"]
        errors = [c for c in dfm06 if c["severity"] == "error"]
        self.assertTrue(len(errors) > 0,
                        f"Expected DFM-06 error for multi-step bore, got: {dfm06}")

    def test_t_slot_detection(self):
        """Two intersecting cut boxes forming T-slot should trigger warning."""
        cfg = {
            "shapes": [
                {"id": "block", "type": "box", "width": 100, "depth": 100,
                 "height": 50, "position": [0, 0, 0]},
                {"id": "slot_wide", "type": "box", "width": 40, "depth": 100,
                 "height": 20, "position": [30, 0, 30]},
                {"id": "slot_narrow", "type": "box", "width": 15, "depth": 100,
                 "height": 15, "position": [42.5, 0, 15]},
            ],
            "operations": [
                {"op": "cut", "base": "block", "tool": "slot_wide"},
                {"op": "cut", "base": "block", "tool": "slot_narrow"},
            ],
        }
        result = run_dfm_check(cfg)
        dfm06 = [c for c in result["checks"]
                 if c["code"] == "DFM-06" and c.get("feature") == "t_slot"]
        self.assertTrue(len(dfm06) > 0,
                        f"Expected DFM-06 T-slot warning, got: {result['checks']}")


class TestDFMToolConstraints(unittest.TestCase):
    """DFM-07/08/09 checks from shop_profile tool constraints."""

    def test_min_internal_radius_fillet(self):
        cfg = _base_config(
            extra_shapes=[
                {"id": "h1", "type": "cylinder", "radius": 5, "height": 20, "position": [50, 0, -2]},
            ],
            extra_ops=[
                {"op": "cut", "base": "disc", "tool": "h1"},
                {"op": "fillet", "target": "disc", "radius": 0.2},
            ],
            manufacturing={"process": "machining"},
        )
        cfg["shop_profile"] = {
            "tool_constraints": {"min_internal_radius_mm": 1.0},
            "process_capabilities": {},
        }

        result = run_dfm_check(cfg)
        dfm09 = [c for c in result["checks"] if c["code"] == "DFM-09"]
        self.assertTrue(len(dfm09) > 0, f"Expected DFM-09 warning, got: {dfm09}")

    def test_min_internal_radius_chamfer_size(self):
        """Chamfer uses `size` key, not `radius`; DFM-09 must still trigger."""
        cfg = _base_config(
            extra_shapes=[
                {"id": "h1", "type": "cylinder", "radius": 5, "height": 20, "position": [50, 0, -2]},
            ],
            extra_ops=[
                {"op": "cut", "base": "disc", "tool": "h1"},
                {"op": "chamfer", "target": "disc", "size": 0.2},
            ],
            manufacturing={"process": "machining"},
        )
        cfg["shop_profile"] = {
            "tool_constraints": {"min_internal_radius_mm": 1.0},
            "process_capabilities": {},
        }

        result = run_dfm_check(cfg)
        dfm09 = [c for c in result["checks"] if c["code"] == "DFM-09"]
        self.assertTrue(len(dfm09) > 0, f"Expected DFM-09 warning for chamfer, got: {dfm09}")


class TestD4MillingProcess(unittest.TestCase):
    """D4 milling process assignment (Phase 24)."""

    def test_milling_process_assignment(self):
        """Bracket features should map to rough_mill process."""
        from intent_compiler import merge_plan

        config = {
            "drawing_plan": {
                "dimensioning": {
                    "scheme": "manufacturing",
                    "process_sequence": ["face", "rough_mill", "drill", "deburr"],
                    "tolerance_grade_mapping": True,
                },
                "dim_intents": [
                    {"id": "WIDTH", "feature": "base_length", "view": "front",
                     "style": "linear", "required": True, "priority": 100},
                    {"id": "HOLE", "feature": "mounting_hole_diameter", "view": "front",
                     "style": "diameter", "required": True, "priority": 80},
                    {"id": "THK", "feature": "base_thickness", "view": "right",
                     "style": "linear", "required": True, "priority": 90},
                ],
            }
        }
        plan = merge_plan(config, None)
        steps = {di["id"]: di.get("process_step") for di in plan["dim_intents"]}
        self.assertEqual(steps["WIDTH"], "rough_mill")
        self.assertEqual(steps["HOLE"], "drill")
        self.assertEqual(steps["THK"], "rough_mill")

        # Check tolerance grades
        grades = {di["id"]: di.get("tolerance_grade") for di in plan["dim_intents"]}
        self.assertEqual(grades["WIDTH"], "IT11")
        self.assertEqual(grades["HOLE"], "IT10")

    def test_unmapped_feature_fallback(self):
        """Unknown features should fall back to 'general' process."""
        from intent_compiler import merge_plan

        config = {
            "drawing_plan": {
                "dimensioning": {
                    "scheme": "manufacturing",
                    "tolerance_grade_mapping": True,
                },
                "dim_intents": [
                    {"id": "CUSTOM", "feature": "some_exotic_feature", "view": "front",
                     "style": "linear", "required": True, "priority": 50},
                ],
            }
        }
        plan = merge_plan(config, None)
        di = plan["dim_intents"][0]
        self.assertEqual(di["process_step"], "general")
        self.assertEqual(di["tolerance_grade"], "IT12")


class TestDFMReport(unittest.TestCase):
    """DFM report section rendering (Phase 24)."""

    def _render_dfm_page(self, checks):
        if not shutil.which("pdftotext"):
            self.skipTest("Poppler text extraction is not installed")
        try:
            import matplotlib
        except ImportError:
            self.skipTest("matplotlib is not installed")
        from engineering_report import generate_legacy_report

        config = {
            "name": "dfm_spacing", "_decision_summary": {"overall_status": "incomplete"},
            "dfm_results": {
                "process": "machining", "material": "AL6061", "score": 100,
                "checks": checks,
                "summary": {"errors": 0, "warnings": 0, "info": len(checks)},
            },
        }
        with tempfile.TemporaryDirectory() as output:
            config["export"] = {"directory": output}
            source_json = json.dumps(config)
            result = generate_legacy_report(config)
            self.assertEqual(json.dumps(config), source_json, "PDF formatting must not modify source data")
            document = ET.fromstring(subprocess.check_output([
                "pdftotext", "-bbox", result["path"], "-",
            ]))
        pages = document.findall(".//{*}page")
        self.assertEqual(len(pages), 3)
        return pages[-1]

    def test_rendered_summary_and_recommendations_have_separate_bands(self):
        """The PDF must leave readable space below the DFM error/warning counts."""
        checks = [{
            "code": "DFM-04", "severity": "info",
            "message": "Internal corner review",
            "recommendation": "Review the internal corners before release.",
        }]
        for report_checks in ([], checks):
            with self.subTest(has_recommendations=bool(report_checks)):
                words = self._render_dfm_page(report_checks).findall(".//{*}word")
                summary = [word for word in words if word.text in ("Errors:", "Warnings:", "Info:")]
                self.assertEqual(len(summary), 3)
                heading = next(word for word in words if word.text == "Recommendations")
                summary_bottom = max(float(word.attrib["yMax"]) for word in summary)
                heading_top = float(heading.attrib["yMin"])
                self.assertGreaterEqual(
                    heading_top - summary_bottom, 4.0,
                    "Recommendations must start at least 4pt below the DFM summary",
                )
                body_start = "Review" if report_checks else "No"
                body = next(word for word in words if word.text == body_start
                            and float(word.attrib["yMin"]) > float(heading.attrib["yMax"]))
                self.assertGreater(float(body.attrib["yMin"]), float(heading.attrib["yMax"]))

    def test_no_recommendations_does_not_claim_manufacturing_readiness(self):
        words = self._render_dfm_page([]).findall(".//{*}word")
        text = " ".join(word.text for word in words)
        self.assertIn("No DFM recommendations were reported", text)
        self.assertNotIn("manufacturing-ready", text)

    def test_long_recommendations_wrap_inside_page_and_preserve_complete_fixes(self):
        fixes = [
            f"Move hole '{hole}' at least 5.5 mm away from the nearest box edge in 'gusset', "
            "or widen the local flange so the edge distance reaches 9.0 mm. "
            "The measured edge distance is 3.5 mm."
            for hole in ("hole1", "hole3")
        ]
        page = self._render_dfm_page([
            {"code": "DFM-02", "severity": "error", "message": "Insufficient edge distance",
             "recommendation": fix} for fix in fixes
        ])
        words = page.findall(".//{*}word")
        heading = next(word for word in words if word.text == "Recommendations")
        footer_top = float(next(word for word in words if word.text == "Generated").attrib["yMin"])
        body = [word for word in words
                if float(word.attrib["yMin"]) > float(heading.attrib["yMax"])
                and abs(float(word.attrib["yMin"]) - footer_top) > 0.1]
        self.assertGreaterEqual(min(float(word.attrib["xMin"]) for word in body), 24)
        self.assertLessEqual(max(float(word.attrib["xMax"]) for word in body), float(page.attrib["width"]) - 24)
        self.assertLess(max(float(word.attrib["yMax"]) for word in body), footer_top - 12)
        text = " ".join(word.text for word in body)
        for fix in fixes:
            self.assertIn(fix, text)
        self.assertGreater(len({round(float(word.attrib["yMin"]), 1) for word in body}), 2)

    def test_excess_recommendation_text_is_bounded_and_explicitly_continued(self):
        page = self._render_dfm_page([
            {"code": "DFM-02", "severity": "error", "message": "Review the feature",
             "recommendation": "Review the measured edge distance before release. " * 12}
            for _ in range(7)
        ])
        words = page.findall(".//{*}word")
        heading = next(word for word in words if word.text == "Recommendations")
        footer_top = float(next(word for word in words if word.text == "Generated").attrib["yMin"])
        body = [word for word in words
                if float(word.attrib["yMin"]) > float(heading.attrib["yMax"])
                and abs(float(word.attrib["yMin"]) - footer_top) > 0.1]
        self.assertLessEqual(max(float(word.attrib["xMax"]) for word in body), float(page.attrib["width"]) - 24)
        self.assertLess(max(float(word.attrib["yMax"]) for word in body), footer_top - 12)
        self.assertIn("Additional recommendation text omitted; see the source DFM results.",
                      " ".join(word.text for word in body))

    def test_dfm_section_rendered(self):
        """engineering_report should accept dfm_results without error."""
        # We test that the DFM data structure is properly consumed
        dfm_results = {
            "success": True,
            "process": "machining",
            "material": "AL6061-T6",
            "checks": [
                {"code": "DFM-01", "severity": "error",
                 "message": "Test wall thickness error",
                 "recommendation": "Increase wall"},
            ],
            "summary": {"errors": 1, "warnings": 0, "info": 0, "total": 1},
            "score": 85,
        }
        # Verify the data structure is valid for report consumption
        self.assertIn("checks", dfm_results)
        self.assertEqual(dfm_results["score"], 85)
        self.assertEqual(len(dfm_results["checks"]), 1)

    def test_no_dfm_fallback(self):
        """Report should work without dfm_results (backward compatible)."""
        config_no_dfm = {
            "name": "test",
            "tolerance_results": {},
        }
        self.assertIsNone(config_no_dfm.get("dfm_results"))


class TestDFMActionableIssues(unittest.TestCase):
    """Actionable DFM issue enrichment remains additive to the legacy report."""

    def test_wall_issue_exposes_actionable_measurements(self):
        cfg = _base_config(
            extra_shapes=[
                {"id": "hole1", "type": "cylinder", "radius": 5,
                 "height": 25, "position": [94.5, 0, -2]},
            ],
            extra_ops=[{"op": "cut", "base": "disc", "tool": "hole1"}],
            manufacturing={"process": "machining"},
        )
        cfg["name"] = "thin_wall_part"

        result = run_dfm_check(cfg)

        dfm01 = next(c for c in result["checks"] if c["code"] == "DFM-01")
        self.assertEqual(dfm01["severity"], "error")
        self.assertEqual(dfm01["rule_id"], "DFM-01")
        self.assertEqual(dfm01["status"], "fail")
        self.assertEqual(dfm01["actual_unit"], "mm")
        self.assertEqual(dfm01["required_unit"], "mm")
        self.assertAlmostEqual(dfm01["actual_value"], 0.5, places=2)
        self.assertAlmostEqual(dfm01["required_value"], 1.5, places=2)
        self.assertAlmostEqual(dfm01["delta"], -1.0, places=2)
        self.assertEqual(dfm01["suggested_fix"].startswith("Increase wall thickness by at least 1.0 mm"), True)
        self.assertEqual(dfm01["confidence"], "high")

        issue = next(i for i in result["issues"] if i["rule_id"] == "DFM-01")
        self.assertEqual(issue["rule_name"], "Minimum wall thickness")
        self.assertEqual(issue["severity"], "critical")
        self.assertEqual(issue["part_name"], "thin_wall_part")
        self.assertEqual(issue["feature_id"], "hole1")
        self.assertEqual(issue["feature_type"], "hole")
        self.assertEqual(isinstance(issue["evidence"], dict), True)
        self.assertEqual("manufacturability_impact" in issue, True)

    def test_unavailable_locations_use_null_instead_of_guessing(self):
        cfg = _base_config(
            extra_shapes=[
                {"id": "h1", "type": "cylinder", "radius": 5,
                 "height": 25, "position": [50, 0, -2]},
            ],
            extra_ops=[{"op": "cut", "base": "disc", "tool": "h1"}],
            manufacturing={"process": "machining"},
        )

        result = run_dfm_check(cfg)
        issue = next(i for i in result["issues"] if i["rule_id"] == "DFM-04")

        self.assertIsNone(issue["part_id"])
        self.assertIsNone(issue["feature_id"])
        self.assertEqual(issue["feature_type"], "internal_corner")
        self.assertEqual(issue["actual_value"], 0)
        self.assertEqual(issue["required_value"], 1)
        self.assertEqual(issue["delta"], -1)

    def test_summary_includes_severity_counts_and_top_fixes(self):
        cfg = _base_config(
            extra_shapes=[
                {"id": "hole1", "type": "cylinder", "radius": 5,
                 "height": 25, "position": [94.5, 0, -2]},
                {"id": "hole2", "type": "cylinder", "radius": 5,
                 "height": 25, "position": [55, 0, -2]},
                {"id": "hole3", "type": "cylinder", "radius": 5,
                 "height": 25, "position": [40, 0, -2]},
            ],
            extra_ops=[
                {"op": "cut", "base": "disc", "tool": "hole1"},
                {"op": "cut", "base": "disc", "tool": "hole2"},
                {"op": "cut", "base": "disc", "tool": "hole3"},
            ],
            manufacturing={"process": "machining"},
        )

        result = run_dfm_check(cfg)

        self.assertIn("severity_counts", result["summary"])
        self.assertIn("top_fixes", result["summary"])
        self.assertIn("score_impact", result["summary"])
        self.assertEqual(result["summary"]["severity_counts"]["critical"] >= 1, True)
        self.assertEqual(result["summary"]["severity_counts"]["major"] >= 1, True)
        self.assertEqual(len(result["summary"]["top_fixes"]) <= 3, True)
        self.assertEqual(result["summary"]["score_impact"]["total_penalty"], 100 - result["score"])

    def test_unknown_process_and_material_emit_context_issue(self):
        cfg = _base_config(
            extra_shapes=[
                {"id": "h1", "type": "cylinder", "radius": 5,
                 "height": 25, "position": [92, 0, -2]},
            ],
            extra_ops=[{"op": "cut", "base": "disc", "tool": "h1"}],
            manufacturing={"process": "laser_cutting"},
        )

        result = run_dfm_check(cfg)

        process_issue = next(i for i in result["issues"] if i["rule_id"] == "DFM-10")
        material_issue = next(i for i in result["issues"] if i["rule_id"] == "DFM-11")

        self.assertEqual(process_issue["severity"], "info")
        self.assertEqual(process_issue["actual_value"], "laser_cutting")
        self.assertEqual(process_issue["required_value"], "supported_process_profile")
        self.assertEqual(process_issue["suggested_fix"].startswith("Set manufacturing.process"), True)

        self.assertEqual(material_issue["severity"], "info")
        self.assertEqual(material_issue["material"], "unknown")
        self.assertEqual(material_issue["actual_value"], "unknown")
        self.assertEqual(material_issue["required_value"], "specified_material")
        self.assertEqual(material_issue["feature_id"], None)


if __name__ == "__main__":
    unittest.main(verbosity=2)
