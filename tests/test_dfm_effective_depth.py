#!/usr/bin/env python3
"""Effective hole depth tests for DFM-05 and DFM-08.

Verifies that Z-axis hole depth is computed from the material actually cut on
the selected final body rather than the raw Boolean cutting-tool height.
"""

import copy
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
from dfm_checker import run_dfm_check


def _ks_gear_housing_config(revision="B"):
    """Exact geometry and operations of KS-GH-001 Rev A / Rev B."""
    bore2_x = 110 if revision == "A" else 112
    return {
        "config_version": 1,
        "name": "KS-GH-001",
        "final": "body",
        "product": {
            "package_slug": "ks-gh-001",
            "part_id": "KS-GH-001",
            "revision": revision,
        },
        "manufacturing": {
            "material": "FC250",
            "process": "machining",
        },
        "shapes": [
            {"id": "housing", "type": "box", "length": 160, "width": 120, "height": 80},
            {"id": "bore1", "type": "cylinder", "radius": 30, "height": 31, "position": [50, 60, 54]},
            {"id": "bore2", "type": "cylinder", "radius": 25, "height": 29, "position": [bore2_x, 60, 56]},
            {"id": "shaft_hole1", "type": "cylinder", "radius": 15, "height": 90, "position": [50, 60, -5]},
            {"id": "shaft_hole2", "type": "cylinder", "radius": 12, "height": 90, "position": [bore2_x, 60, -5]},
            {"id": "mount1", "type": "cylinder", "radius": 5.5, "height": 90, "position": [20, 20, -5]},
            {"id": "counterbore1", "type": "cylinder", "radius": 9, "height": 15, "position": [20, 20, 70]},
            {"id": "mount2", "type": "cylinder", "radius": 5.5, "height": 90, "position": [140, 20, -5]},
            {"id": "counterbore2", "type": "cylinder", "radius": 9, "height": 15, "position": [140, 20, 70]},
            {"id": "mount3", "type": "cylinder", "radius": 5.5, "height": 90, "position": [20, 100, -5]},
            {"id": "counterbore3", "type": "cylinder", "radius": 9, "height": 15, "position": [20, 100, 70]},
            {"id": "mount4", "type": "cylinder", "radius": 5.5, "height": 90, "position": [140, 100, -5]},
            {"id": "counterbore4", "type": "cylinder", "radius": 9, "height": 15, "position": [140, 100, 70]},
            {"id": "drain", "type": "cylinder", "radius": 5, "height": 90, "position": [80, 10, -5]},
        ],
        "operations": [
            {"op": "fillet", "target": "housing", "radius": 3, "result": "body"},
            {"op": "chamfer", "target": "body", "size": 1.5, "result": "body"},
            {"op": "cut", "base": "body", "tool": "bore1", "result": "body"},
            {"op": "cut", "base": "body", "tool": "bore2", "result": "body"},
            {"op": "cut", "base": "body", "tool": "shaft_hole1", "result": "body"},
            {"op": "cut", "base": "body", "tool": "shaft_hole2", "result": "body"},
            {"op": "cut", "base": "body", "tool": "mount1", "result": "body"},
            {"op": "cut", "base": "body", "tool": "counterbore1", "result": "body"},
            {"op": "cut", "base": "body", "tool": "mount2", "result": "body"},
            {"op": "cut", "base": "body", "tool": "counterbore2", "result": "body"},
            {"op": "cut", "base": "body", "tool": "mount3", "result": "body"},
            {"op": "cut", "base": "body", "tool": "counterbore3", "result": "body"},
            {"op": "cut", "base": "body", "tool": "mount4", "result": "body"},
            {"op": "cut", "base": "body", "tool": "counterbore4", "result": "body"},
            {"op": "cut", "base": "body", "tool": "drain", "result": "body"},
        ],
    }


def _plate_config(extra_shapes, extra_ops, *, height=80, final="body", shop_profile=None):
    cfg = {
        "name": "plate_case",
        "final": final,
        "manufacturing": {"process": "machining", "material": "S45C"},
        "shapes": [
            {"id": "plate", "type": "box", "length": 160, "width": 120, "height": height},
            *extra_shapes,
        ],
        "operations": extra_ops,
    }
    if shop_profile is not None:
        cfg["shop_profile"] = shop_profile
    return cfg


def _checks_by_code(result, code):
    return [c for c in result["checks"] if c["code"] == code]


class TestDFMEffectiveDepthKSGearHousing(unittest.TestCase):
    """Published KS-GH-001 Rev A and Rev B effective depth and DFM-02 preservation."""

    def test_ks_gear_housing_rev_a_and_b_effective_depths(self):
        for rev in ("A", "B"):
            with self.subTest(revision=rev):
                result = run_dfm_check(_ks_gear_housing_config(rev))
                dfm05 = {c["feature"]: c for c in _checks_by_code(result, "DFM-05")}
                self.assertEqual(
                    set(dfm05.keys()),
                    {"mount1", "mount2", "mount3", "mount4", "drain"},
                )

                for mount_id in ("mount1", "mount2", "mount3", "mount4"):
                    check = dfm05[mount_id]
                    self.assertEqual(check["severity"], "warning")
                    self.assertIn("depth=70.0mm", check["message"])
                    self.assertNotIn("depth=90.0mm", check["message"])
                    self.assertIn("6.4:1", check["message"])
                    self.assertAlmostEqual(check["actual_value"], round(70.0 / 11.0, 3), places=3)
                    self.assertAlmostEqual(check["delta"], round(70.0 / 11.0 - 5.0, 3), places=3)
                    ev = check["evidence"]
                    self.assertEqual(ev["depth_status"], "measured")
                    self.assertAlmostEqual(ev["depth_mm"], 70.0, places=3)
                    self.assertAlmostEqual(ev["tool_height_mm"], 90.0, places=3)
                    self.assertAlmostEqual(ev["depth_excess_mm"], 15.0, places=3)
                    self.assertAlmostEqual(ev["recommended_min_diameter_mm"], 14.0, places=3)
                    self.assertAlmostEqual(ev["diameter_increase_mm"], 3.0, places=3)
                    self.assertIn("15.0 mm", check["recommendation"])
                    self.assertIn("3.0 mm", check["recommendation"])

                drain = dfm05["drain"]
                self.assertEqual(drain["severity"], "warning")
                self.assertIn("depth=80.0mm", drain["message"])
                self.assertNotIn("depth=90.0mm", drain["message"])
                self.assertIn("8.0:1", drain["message"])
                self.assertAlmostEqual(drain["actual_value"], 8.0, places=3)
                self.assertAlmostEqual(drain["delta"], 3.0, places=3)
                self.assertAlmostEqual(drain["evidence"]["depth_mm"], 80.0, places=3)
                self.assertAlmostEqual(drain["evidence"]["tool_height_mm"], 90.0, places=3)
                self.assertAlmostEqual(drain["evidence"]["depth_excess_mm"], 30.0, places=3)
                self.assertAlmostEqual(drain["evidence"]["recommended_min_diameter_mm"], 16.0, places=3)
                self.assertIn("30.0 mm", drain["recommendation"])
                self.assertIn("6.0 mm", drain["recommendation"])

                # DFM-02 critical edge-distance failure for drain must remain intact.
                dfm02 = _checks_by_code(result, "DFM-02")
                self.assertEqual(len(dfm02), 1)
                self.assertEqual(dfm02[0]["severity"], "error")
                self.assertEqual(dfm02[0]["feature"], "drain")
                self.assertAlmostEqual(dfm02[0]["actual_value"], 5.0, places=3)
                self.assertAlmostEqual(dfm02[0]["required_value"], 10.0, places=3)

    def test_ks_gear_housing_tool_reach_uses_effective_depth(self):
        cfg = _ks_gear_housing_config("B")
        cfg["shop_profile"] = {
            "tool_constraints": {"max_drill_depth_mm": 75.0},
            "process_capabilities": {},
        }
        result = run_dfm_check(cfg)
        dfm08 = {c["feature"]: c for c in _checks_by_code(result, "DFM-08")}
        # mount1..4 effective depth is 70mm <= 75mm (must NOT fail despite 90mm tool);
        # drain effective depth is 80mm > 75mm (must fail with actual=80, delta=5).
        self.assertEqual(set(dfm08.keys()), {"drain"})
        drain = dfm08["drain"]
        self.assertEqual(drain["severity"], "error")
        self.assertAlmostEqual(drain["actual_value"], 80.0, places=3)
        self.assertAlmostEqual(drain["required_value"], 75.0, places=3)
        self.assertAlmostEqual(drain["delta"], 5.0, places=3)
        self.assertAlmostEqual(drain["evidence"]["depth_mm"], 80.0, places=3)
        self.assertAlmostEqual(drain["evidence"]["tool_height_mm"], 90.0, places=3)
        self.assertIn("depth 80.0mm", drain["message"])
        self.assertIn("5.0 mm", drain["recommendation"])


class TestDFMEffectiveDepthVariantsAndBoundaries(unittest.TestCase):
    """Counterbore variations and geometric boundary cases."""

    def test_same_80mm_plate_no_counterbore_vs_7mm_counterbore(self):
        # No counterbore -> effective depth 80.0 mm
        cfg_plain = _plate_config(
            [{"id": "h1", "type": "cylinder", "radius": 5.5, "height": 90, "position": [40, 40, -5]}],
            [{"op": "cut", "base": "plate", "tool": "h1", "result": "body"}],
        )
        res_plain = run_dfm_check(cfg_plain)
        d5_plain = _checks_by_code(res_plain, "DFM-05")
        self.assertEqual(len(d5_plain), 1)
        self.assertAlmostEqual(d5_plain[0]["evidence"]["depth_mm"], 80.0, places=3)
        self.assertAlmostEqual(d5_plain[0]["actual_value"], round(80.0 / 11.0, 3), places=3)

        # 7mm counterbore (Z=73..85) -> effective depth 73.0 mm
        cfg_cb7 = _plate_config(
            [
                {"id": "h1", "type": "cylinder", "radius": 5.5, "height": 90, "position": [40, 40, -5]},
                {"id": "cb7", "type": "cylinder", "radius": 9.0, "height": 12, "position": [40, 40, 73]},
            ],
            [
                {"op": "cut", "base": "plate", "tool": "h1", "result": "body"},
                {"op": "cut", "base": "body", "tool": "cb7", "result": "body"},
            ],
        )
        res_cb7 = run_dfm_check(cfg_cb7)
        d5_cb7 = _checks_by_code(res_cb7, "DFM-05")
        self.assertEqual(len(d5_cb7), 1)
        self.assertAlmostEqual(d5_cb7[0]["evidence"]["depth_mm"], 73.0, places=3)
        self.assertAlmostEqual(d5_cb7[0]["actual_value"], round(73.0 / 11.0, 3), places=3)

    def test_short_blind_hole(self):
        # 80mm plate, blind hole Ø10 entering top from Z=55 to Z=85 -> effective 25mm (2.5:1 OK)
        # and blind hole Ø6 from Z=45 to Z=85 -> effective 35mm (5.833:1 WARN, not 40mm!)
        cfg = _plate_config(
            [
                {"id": "blind_ok", "type": "cylinder", "radius": 5.0, "height": 30, "position": [40, 40, 55]},
                {"id": "blind_deep", "type": "cylinder", "radius": 3.0, "height": 40, "position": [100, 40, 45]},
            ],
            [
                {"op": "cut", "base": "plate", "tool": "blind_ok", "result": "body"},
                {"op": "cut", "base": "body", "tool": "blind_deep", "result": "body"},
            ],
        )
        result = run_dfm_check(cfg)
        d5 = {c["feature"]: c for c in _checks_by_code(result, "DFM-05")}
        self.assertEqual(set(d5.keys()), {"blind_deep"})
        self.assertAlmostEqual(d5["blind_deep"]["evidence"]["depth_mm"], 35.0, places=3)
        self.assertAlmostEqual(d5["blind_deep"]["evidence"]["tool_height_mm"], 40.0, places=3)
        self.assertAlmostEqual(d5["blind_deep"]["actual_value"], round(35.0 / 6.0, 3), places=3)

    def test_partially_overlapping_multi_step_counterbores_subtracted_as_union_once(self):
        # Two overlapping larger coaxial steps: [60, 75] and [70, 85] -> union [60, 85].
        # Remaining effective depth of h1 (Ø10) on Z=0..80 must be 60.0mm (NOT 55.0mm!).
        cfg = _plate_config(
            [
                {"id": "h1", "type": "cylinder", "radius": 5.0, "height": 90, "position": [50, 50, -5]},
                {"id": "step1", "type": "cylinder", "radius": 8.0, "height": 15, "position": [50, 50, 60]},
                {"id": "step2", "type": "cylinder", "radius": 11.0, "height": 15, "position": [50, 50, 70]},
            ],
            [
                {"op": "cut", "base": "plate", "tool": "h1", "result": "body"},
                {"op": "cut", "base": "body", "tool": "step1", "result": "body"},
                {"op": "cut", "base": "body", "tool": "step2", "result": "body"},
            ],
        )
        result = run_dfm_check(cfg)
        d5 = {c["feature"]: c for c in _checks_by_code(result, "DFM-05")}
        self.assertEqual(set(d5.keys()), {"h1"})
        self.assertAlmostEqual(d5["h1"]["evidence"]["depth_mm"], 60.0, places=3)
        self.assertAlmostEqual(d5["h1"]["actual_value"], 6.0, places=3)

    def test_far_axis_large_bore_does_not_reduce_hole_depth(self):
        cfg = _plate_config(
            [
                {"id": "h1", "type": "cylinder", "radius": 5.0, "height": 90, "position": [25, 25, -5]},
                {"id": "far_bore", "type": "cylinder", "radius": 20.0, "height": 30, "position": [110, 80, 55]},
            ],
            [
                {"op": "cut", "base": "plate", "tool": "h1", "result": "body"},
                {"op": "cut", "base": "body", "tool": "far_bore", "result": "body"},
            ],
        )
        result = run_dfm_check(cfg)
        d5 = {c["feature"]: c for c in _checks_by_code(result, "DFM-05")}
        self.assertEqual(set(d5.keys()), {"h1"})
        self.assertAlmostEqual(d5["h1"]["evidence"]["depth_mm"], 80.0, places=3)

    def test_tool_outside_material_produces_no_drill_violation(self):
        cfg = _plate_config(
            [
                {"id": "outside_xy", "type": "cylinder", "radius": 3.0, "height": 90, "position": [220, 40, -5]},
                {"id": "outside_z", "type": "cylinder", "radius": 3.0, "height": 90, "position": [50, 50, 85]},
            ],
            [
                {"op": "cut", "base": "plate", "tool": "outside_xy", "result": "body"},
                {"op": "cut", "base": "body", "tool": "outside_z", "result": "body"},
            ],
            shop_profile={"tool_constraints": {"max_drill_depth_mm": 40.0}, "process_capabilities": {}},
        )
        result = run_dfm_check(cfg)
        self.assertEqual(_checks_by_code(result, "DFM-05"), [])
        self.assertEqual(_checks_by_code(result, "DFM-08"), [])

    def test_completely_subsumed_small_hole_produces_no_drill_violation(self):
        cfg = _plate_config(
            [
                {"id": "small_gone", "type": "cylinder", "radius": 3.0, "height": 90, "position": [60, 60, -5]},
                {"id": "full_bore", "type": "cylinder", "radius": 20.0, "height": 90, "position": [60, 60, -5]},
            ],
            [
                {"op": "cut", "base": "plate", "tool": "small_gone", "result": "body"},
                {"op": "cut", "base": "body", "tool": "full_bore", "result": "body"},
            ],
            shop_profile={"tool_constraints": {"max_drill_depth_mm": 90.0}, "process_capabilities": {}},
        )
        result = run_dfm_check(cfg)
        d5_feats = {c["feature"] for c in _checks_by_code(result, "DFM-05")}
        d8_feats = {c["feature"] for c in _checks_by_code(result, "DFM-08")}
        self.assertNotIn("small_gone", d5_feats)
        self.assertNotIn("small_gone", d8_feats)

    def test_unused_branch_cut_and_non_overlapping_body_excluded(self):
        cfg = {
            "name": "branch_isolation",
            "final": "body",
            "manufacturing": {"process": "machining", "material": "S45C"},
            "shapes": [
                {"id": "plate", "type": "box", "length": 100, "width": 100, "height": 40},
                {"id": "tall_side", "type": "box", "length": 40, "width": 100, "height": 120, "position": [100, 0, 0]},
                {"id": "hole_in_plate", "type": "cylinder", "radius": 4.0, "height": 130, "position": [40, 50, -5]},
                {"id": "unused_deep", "type": "cylinder", "radius": 2.0, "height": 100, "position": [60, 50, -5]},
            ],
            "operations": [
                {"op": "fuse", "base": "plate", "tool": "tall_side", "result": "body"},
                {"op": "cut", "base": "body", "tool": "hole_in_plate", "result": "body"},
                # Cut on an unused branch that does NOT feed final='body'
                {"op": "cut", "base": "plate", "tool": "unused_deep", "result": "scratch_branch"},
            ],
        }
        result = run_dfm_check(cfg)
        # hole_in_plate is Ø8 in 40mm plate (5.0:1 <= 5:1, NOT inflated by 120mm tall_side or 130mm tool)
        # unused_deep is not on final='body' -> must not appear
        self.assertEqual(_checks_by_code(result, "DFM-05"), [])

    def test_disjoint_material_segments_reported_unverified_not_continuous(self):
        cfg = {
            "name": "split_plates",
            "final": "body",
            "manufacturing": {"process": "machining", "material": "S45C"},
            "shapes": [
                {"id": "lower", "type": "box", "length": 100, "width": 100, "height": 20, "position": [0, 0, 0]},
                {"id": "upper", "type": "box", "length": 100, "width": 100, "height": 20, "position": [0, 0, 40]},
                {"id": "split_hole", "type": "cylinder", "radius": 3.0, "height": 70, "position": [50, 50, -5]},
            ],
            "operations": [
                {"op": "fuse", "base": "lower", "tool": "upper", "result": "body"},
                {"op": "cut", "base": "body", "tool": "split_hole", "result": "body"},
            ],
        }
        result = run_dfm_check(cfg)
        d5 = [c for c in _checks_by_code(result, "DFM-05") if c["feature"] == "split_hole"]
        self.assertEqual(len(d5), 1)
        self.assertEqual(d5[0]["severity"], "info")
        self.assertIsNone(d5[0].get("actual_value"))
        self.assertEqual(d5[0]["evidence"]["depth_status"], "unverified")
        self.assertEqual(d5[0]["evidence"]["reason_code"], "disjoint_material_segments")
        self.assertEqual(d5[0]["evidence"]["material_segments_mm"], [[0.0, 20.0], [40.0, 60.0]])

    def test_reverse_axis_reported_unverified_not_continuous(self):
        for z_pos in (80, -5):
            with self.subTest(z_pos=z_pos):
                cfg = _plate_config(
                    [
                        {
                            "id": "rev_hole",
                            "type": "cylinder",
                            "radius": 5.0,
                            "height": 90,
                            "position": [50, 50, z_pos],
                            "direction": [0, 0, -1],
                        },
                    ],
                    [{"op": "cut", "base": "plate", "tool": "rev_hole", "result": "body"}],
                    shop_profile={"tool_constraints": {"max_drill_depth_mm": 60.0}, "process_capabilities": {}},
                )
                result = run_dfm_check(cfg)
                for code in ("DFM-05", "DFM-08"):
                    checks = [c for c in _checks_by_code(result, code) if c["feature"] == "rev_hole"]
                    self.assertEqual(len(checks), 1)
                    self.assertEqual(checks[0]["severity"], "info")
                    self.assertIsNone(checks[0].get("actual_value"))
                    self.assertEqual(checks[0]["evidence"]["depth_status"], "unverified")
                    self.assertEqual(checks[0]["evidence"]["reason_code"], "reverse_hole_axis")

    def test_partial_xy_and_eccentric_overlap_reported_unverified(self):
        # Hole breaking out laterally through box edge (x=4, R=8 -> extends to x=-4)
        cfg_edge = _plate_config(
            [{"id": "edge_break", "type": "cylinder", "radius": 8.0, "height": 90, "position": [4, 50, -5]}],
            [{"op": "cut", "base": "plate", "tool": "edge_break", "result": "body"}],
        )
        res_edge = run_dfm_check(cfg_edge)
        d5_edge = [c for c in _checks_by_code(res_edge, "DFM-05") if c["feature"] == "edge_break"]
        self.assertEqual(len(d5_edge), 1)
        self.assertEqual(d5_edge[0]["severity"], "info")
        self.assertEqual(d5_edge[0]["evidence"]["reason_code"], "partial_xy_overlap")

        # Eccentric overlapping cylinder cut (center offset 3mm < 5 + 8)
        cfg_ecc = _plate_config(
            [
                {"id": "h1", "type": "cylinder", "radius": 5.0, "height": 90, "position": [50, 50, -5]},
                {"id": "ecc", "type": "cylinder", "radius": 8.0, "height": 20, "position": [53, 50, 65]},
            ],
            [
                {"op": "cut", "base": "plate", "tool": "h1", "result": "body"},
                {"op": "cut", "base": "body", "tool": "ecc", "result": "body"},
            ],
        )
        res_ecc = run_dfm_check(cfg_ecc)
        d5_ecc = [c for c in _checks_by_code(res_ecc, "DFM-05") if c["feature"] == "h1"]
        self.assertEqual(len(d5_ecc), 1)
        self.assertEqual(d5_ecc[0]["severity"], "info")
        self.assertEqual(d5_ecc[0]["evidence"]["reason_code"], "non_coaxial_overlapping_cut")

    def test_distant_non_z_cut_does_not_block_vertical_hole_measurement(self):
        # A distant horizontal Y-axis pin hole must not poison an unrelated Z-axis mounting hole.
        cfg = _plate_config(
            [
                {
                    "id": "side_pin",
                    "type": "cylinder",
                    "radius": 4.0,
                    "height": 20,
                    "position": [130, 80, 60],
                    "direction": [0, 1, 0],
                },
                {
                    "id": "vert_hole",
                    "type": "cylinder",
                    "radius": 5.0,
                    "height": 90,
                    "position": [30, 30, -5],
                },
            ],
            [
                {"op": "cut", "base": "plate", "tool": "side_pin", "result": "body"},
                {"op": "cut", "base": "body", "tool": "vert_hole", "result": "body"},
            ],
        )
        result = run_dfm_check(cfg)
        d5 = {c["feature"]: c for c in _checks_by_code(result, "DFM-05")}
        self.assertEqual(d5["side_pin"]["severity"], "info")
        self.assertEqual(d5["side_pin"]["evidence"]["reason_code"], "non_z_hole_axis")
        self.assertEqual(d5["vert_hole"]["severity"], "warning")
        self.assertAlmostEqual(d5["vert_hole"]["evidence"]["depth_mm"], 80.0, places=3)

    def test_unrounded_consistency_across_ratio_excess_and_min_diameter(self):
        # 70.3mm effective depth / 11.0mm dia = 6.390909...; max_ratio = 5
        # max_depth = 55.0 -> excess = 15.3; min_dia = 70.3/5 = 14.06 -> increase = 3.06
        cfg = _plate_config(
            [
                {"id": "h1", "type": "cylinder", "radius": 5.5, "height": 90, "position": [50, 50, -5]},
                {"id": "cb", "type": "cylinder", "radius": 9.0, "height": 15, "position": [50, 50, 70.3]},
            ],
            [
                {"op": "cut", "base": "plate", "tool": "h1", "result": "body"},
                {"op": "cut", "base": "body", "tool": "cb", "result": "body"},
            ],
        )
        result = run_dfm_check(cfg)
        d5 = _checks_by_code(result, "DFM-05")
        self.assertEqual(len(d5), 1)
        ev = d5[0]["evidence"]
        self.assertAlmostEqual(ev["depth_mm"], 70.3, places=3)
        self.assertAlmostEqual(ev["ratio"], round(70.3 / 11.0, 3), places=3)
        self.assertAlmostEqual(d5[0]["actual_value"], round(70.3 / 11.0, 3), places=3)
        self.assertAlmostEqual(d5[0]["delta"], round(70.3 / 11.0 - 5.0, 3), places=3)
        self.assertAlmostEqual(ev["depth_excess_mm"], 15.3, places=3)
        self.assertAlmostEqual(ev["recommended_min_diameter_mm"], 14.06, places=3)
        self.assertAlmostEqual(ev["diameter_increase_mm"], 3.06, places=3)


if __name__ == "__main__":
    unittest.main(verbosity=2)
