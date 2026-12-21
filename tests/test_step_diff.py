#!/usr/bin/env python3
"""A5 tests: standalone 3D STEP revision diff, 1-to-1 matching, residual detection, and error handling."""

import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
FIXTURES = ROOT / "tests" / "fixtures" / "imports"
INVALID_FIXTURES = FIXTURES / "invalid"

sys.path.insert(0, str(SCRIPTS))


def _resolve_freecad_bin():
    for env_key in ("FREECAD_BIN", "FREECAD_CMD"):
        candidate = os.environ.get(env_key)
        if candidate and os.access(candidate, os.X_OK):
            return candidate
    default_mac = "/Applications/FreeCAD.app/Contents/Resources/bin/freecadcmd"
    if os.access(default_mac, os.X_OK):
        return default_mac
    return None


FREECAD_BIN = _resolve_freecad_bin()


def _run_freecad_python(code, timeout=120):
    with tempfile.NamedTemporaryFile("w", suffix=".py", delete=False, encoding="utf-8") as tmp:
        tmp.write(code)
        tmp_path = tmp.name
    try:
        proc = subprocess.run(
            [FREECAD_BIN, tmp_path],
            capture_output=True,
            text=True,
            cwd=str(ROOT),
            timeout=timeout,
            check=False,
        )
    finally:
        try:
            os.unlink(tmp_path)
        except OSError:
            pass
    marker = "__JSON_RESULT__:"
    for line in reversed(proc.stdout.splitlines()):
        pos = line.find(marker)
        if pos != -1:
            return proc.returncode, json.loads(line[pos + len(marker):]), proc.stderr
    raise AssertionError(
        f"No JSON marker in FreeCADCmd output (rc={proc.returncode})\n"
        f"STDOUT:\n{proc.stdout[-2500:]}\nSTDERR:\n{proc.stderr[-2500:]}"
    )


class TestStepDiffPlainPython(unittest.TestCase):
    """Pure-Python import safety, optimal 1-to-1 assignment, and runtime-unavailable contract."""

    def test_plain_python_import_and_hungarian_one_to_one_matching(self):
        import step_diff as sd

        self.assertTrue(callable(sd.compare_step_files))
        self.assertTrue(callable(sd._solve_linear_assignment_with_unmatched))

        # Cost matrix where naive greedy might duplicate or mis-pair:
        # Row 0 prefers col 0 (cost 1) or col 1 (cost 2)
        # Row 1 prefers col 0 (cost 1.5) or col 1 (cost 10) -> optimal 1-to-1 is (0->1, 1->0) total 3.5!
        matches, unm_r, unm_c = sd._solve_linear_assignment_with_unmatched(
            [[1.0, 2.0], [1.5, 10.0]],
            unmatched_cost=20.0,
        )
        self.assertEqual(sorted(matches), [(0, 1), (1, 0)])
        self.assertEqual(unm_r, [])
        self.assertEqual(unm_c, [])

        # Unmatched threshold allows clean deletion + addition instead of forcing high-cost pair
        matches2, unm_r2, unm_c2 = sd._solve_linear_assignment_with_unmatched(
            [[50.0]],
            unmatched_cost=20.0,
        )
        self.assertEqual(matches2, [])
        self.assertEqual(unm_r2, [0])
        self.assertEqual(unm_c2, [0])

    def test_missing_freecad_runtime_returns_structured_error(self):
        env = dict(os.environ)
        env["FREECAD_BIN"] = "/nonexistent/freecadcmd"
        env["FREECAD_CMD"] = "/nonexistent/freecadcmd"
        env["FREECAD_PYTHON"] = "/nonexistent/python"
        env["FCAD_DISABLE_DEFAULT_FREECAD_PATHS"] = "1"
        proc = subprocess.run(
            [sys.executable, str(SCRIPTS / "step_diff.py")],
            input=json.dumps({
                "baseline_file": str(FIXTURES / "simple_bracket.step"),
                "candidate_file": str(FIXTURES / "simple_bracket.step"),
            }),
            capture_output=True,
            text=True,
            cwd=str(ROOT),
            env=env,
            timeout=30,
            check=False,
        )
        self.assertNotEqual(proc.returncode, 0)
        payload = json.loads(next(line for line in proc.stdout.splitlines() if line.strip().startswith("{")))
        self.assertFalse(payload["success"])
        self.assertEqual(payload.get("code"), "FREECAD_RUNTIME_UNAVAILABLE")


@unittest.skipUnless(FREECAD_BIN, "FreeCADCmd binary not available")
class TestStepDiffRuntimeGeometry(unittest.TestCase):
    """Real FreeCAD B-Rep STEP comparison tests covering all A5 feature events and edge cases."""

    def test_all_step_diff_scenarios_and_invariants(self):
        code = f"""
import json, math, os, sys, tempfile
import FreeCAD, Part
from FreeCAD import Vector
sys.path.insert(0, {str(SCRIPTS)!r})
import step_diff as sd

def build_two_bore_housing(bore2_x=110.0, reverse_order=False, flip_axis=False):
    # Stepped twin-bore housing mimicking zero-volume-delta axis translation (60 -> 62 mm)
    body = Part.makeBox(160, 120, 80)
    ax = Vector(0, 0, -1) if flip_axis else Vector(0, 0, 1)
    def z_cyl(r, h, x, y, z0):
        if flip_axis:
            return Part.makeCylinder(r, h, Vector(x, y, z0 + h), ax)
        return Part.makeCylinder(r, h, Vector(x, y, z0), ax)

    cuts = [
        z_cyl(15.0, 90.0, 50.0, 60.0, -5.0),
        z_cyl(30.0, 31.0, 50.0, 60.0, 54.0),
        z_cyl(12.0, 90.0, bore2_x, 60.0, -5.0),
        z_cyl(25.0, 29.0, bore2_x, 60.0, 56.0),
        z_cyl(5.5, 90.0, 20.0, 20.0, -5.0),
        z_cyl(5.5, 90.0, 140.0, 20.0, -5.0),
        z_cyl(5.5, 90.0, 20.0, 100.0, -5.0),
        z_cyl(5.5, 90.0, 140.0, 100.0, -5.0),
    ]
    if reverse_order:
        cuts = list(reversed(cuts))
    for c in cuts:
        body = body.cut(c)
    return body

def export(solid, td, name):
    p = os.path.join(td, name)
    solid.exportStep(p)
    return p

out = {{}}
with tempfile.TemporaryDirectory() as td:
    # 1) Twin-bore housing A (60mm) vs B (62mm), A->A, B->A, reversed order, flipped axis
    p_a = export(build_two_bore_housing(110.0), td, "anon_rev_1.step")
    p_b = export(build_two_bore_housing(112.0), td, "anon_rev_2.step")
    p_a_rev_ord = export(build_two_bore_housing(110.0, reverse_order=True), td, "anon_rev_1_ord.step")
    p_a_flip = export(build_two_bore_housing(110.0, flip_axis=True), td, "anon_rev_1_flip.step")

    out["a_to_a"] = sd.compare_step_files(p_a, p_a)
    out["a_to_b"] = sd.compare_step_files(p_a, p_b)
    out["b_to_a"] = sd.compare_step_files(p_b, p_a)
    out["order_scrambled"] = sd.compare_step_files(p_a, p_a_rev_ord)
    out["axis_flipped"] = sd.compare_step_files(p_a, p_a_flip)

    # 2) Hole added & Hole removed
    base_plate = Part.makeBox(100, 80, 20).cut(Part.makeCylinder(5.0, 30.0, Vector(30, 40, -5), Vector(0, 0, 1)))
    plus_hole = base_plate.cut(Part.makeCylinder(4.0, 30.0, Vector(70, 40, -5), Vector(0, 0, 1)))
    p_base = export(base_plate, td, "base_plate.step")
    p_plus = export(plus_hole, td, "plus_hole.step")
    out["hole_added"] = sd.compare_step_files(p_base, p_plus)
    out["hole_removed"] = sd.compare_step_files(p_plus, p_base)

    # 3) Diameter-only change (Ø10 -> Ø14)
    dia_changed = Part.makeBox(100, 80, 20).cut(Part.makeCylinder(7.0, 30.0, Vector(30, 40, -5), Vector(0, 0, 1)))
    p_dia = export(dia_changed, td, "dia_changed.step")
    out["dia_only"] = sd.compare_step_files(p_base, p_dia)

    # 4) Depth-only change on blind hole (depth 15 -> 30 moves face CenterOfMass along Z by 7.5mm, axis shift = 0!)
    blind_a = Part.makeBox(80, 80, 40).cut(Part.makeCylinder(5.0, 20.0, Vector(40, 40, 25), Vector(0, 0, 1)))  # Z=25..40 (depth 15)
    blind_b = Part.makeBox(80, 80, 40).cut(Part.makeCylinder(5.0, 35.0, Vector(40, 40, 10), Vector(0, 0, 1)))  # Z=10..40 (depth 30)
    p_bl_a = export(blind_a, td, "blind_a.step")
    p_bl_b = export(blind_b, td, "blind_b.step")
    out["depth_only"] = sd.compare_step_files(p_bl_a, p_bl_b)
    flipped = Part.makeBox(80, 80, 40).cut(Part.makeCylinder(5, 20, Vector(40, 40, -5)))
    out["flipped_opening"] = sd.compare_step_files(p_bl_a, export(flipped, td, "other_end.step"))

    def two_pockets(a, b, width=20):
        p = Part.makeBox(100, 70, 15)
        p = p.cut(Part.makeBox(10, 10, a+1, Vector(10, 10, 15-a)))
        return p.cut(Part.makeBox(width, 100/width, b+1, Vector(60, 45, 15-b)))
    for key, width in (("swapped_pockets", 20), ("equal_area_swap", 10)):
        out[key] = sd.compare_step_files(export(two_pockets(3, 6, width), td, key+"a.step"),
                                         export(two_pockets(6, 3, width), td, key+"b.step"))

    # 5) Bolt pattern change (4x PCD 44 -> 4x PCD 52)
    def make_flange(pcd, count=4):
        b = Part.makeBox(100, 100, 15)
        r_bc = pcd * 0.5
        for k in range(count):
            ang = math.radians(k * 360.0 / count)
            b = b.cut(Part.makeCylinder(4.0, 25.0, Vector(50 + r_bc * math.cos(ang), 50 + r_bc * math.sin(ang), -5), Vector(0, 0, 1)))
        return b
    p_fl_a = export(make_flange(44.0, 4), td, "fl_a.step")
    p_fl_b = export(make_flange(52.0, 4), td, "fl_b.step")
    out["bolt_pattern"] = sd.compare_step_files(p_fl_a, p_fl_b)

    # 6) Pocket-only change (rectangular pocket widened) AND simultaneous hole + pocket change
    pock_a = Part.makeBox(120, 80, 30).cut(Part.makeCylinder(5.0, 40.0, Vector(25, 40, -5), Vector(0, 0, 1))).cut(
        Part.makeBox(30, 30, 15, Vector(65, 25, 15))
    )
    pock_b = Part.makeBox(120, 80, 30).cut(Part.makeCylinder(5.0, 40.0, Vector(25, 40, -5), Vector(0, 0, 1))).cut(
        Part.makeBox(40, 30, 15, Vector(65, 25, 15))
    )
    pock_and_hole = Part.makeBox(120, 80, 30).cut(Part.makeCylinder(7.0, 40.0, Vector(25, 40, -5), Vector(0, 0, 1))).cut(
        Part.makeBox(40, 30, 15, Vector(65, 25, 15))
    )
    p_pa = export(pock_a, td, "pock_a.step")
    p_pb = export(pock_b, td, "pock_b.step")
    p_ph = export(pock_and_hole, td, "pock_and_hole.step")
    out["pocket_only"] = sd.compare_step_files(p_pa, p_pb)
    out["hole_and_pocket"] = sd.compare_step_files(p_pa, p_ph)

    # 7) Coordinate frame shifted (rigidly translated by +50mm) AND rotated 90 deg -> ambiguous frame warning, shift NOT erased!
    shifted = base_plate.copy()
    shifted.translate(Vector(50.0, 25.0, 0.0))
    p_shifted = export(shifted, td, "shifted_plate.step")
    out["frame_shifted"] = sd.compare_step_files(p_base, p_shifted)

    rotated = base_plate.copy()
    rotated.rotate(Vector(50.0, 40.0, 10.0), Vector(0, 0, 1), 90.0)
    p_rotated = export(rotated, td, "rotated_plate.step")
    out["frame_rotated"] = sd.compare_step_files(p_base, p_rotated)

    # 8) Nearest-neighbor duplicate trap & symmetric tie-breaking with neighborhood layout
    nn_a = Part.makeBox(120, 80, 20).cut(
        Part.makeCylinder(5.0, 30.0, Vector(40, 40, -5), Vector(0, 0, 1))
    ).cut(
        Part.makeCylinder(5.0, 30.0, Vector(60, 40, -5), Vector(0, 0, 1))
    )
    nn_b = Part.makeBox(120, 80, 20).cut(
        Part.makeCylinder(5.0, 30.0, Vector(50, 40, -5), Vector(0, 0, 1))
    ).cut(
        Part.makeCylinder(5.0, 30.0, Vector(60, 40, -5), Vector(0, 0, 1))
    )
    out["nn_duplicate_trap"] = sd.compare_step_files(
        export(nn_a, td, "nn_a.step"),
        export(nn_b, td, "nn_b.step"),
    )

    # Symmetric tie with neighborhood layout: close pair (25,40)+(35,40) + isolated (75,40); isolated shifts to (78,40)
    sym_a = Part.makeBox(120, 80, 20)
    for hx in (25.0, 35.0, 75.0):
        sym_a = sym_a.cut(Part.makeCylinder(4.0, 30.0, Vector(hx, 40, -5), Vector(0, 0, 1)))
    sym_b = Part.makeBox(120, 80, 20)
    for hx in (78.0, 35.0, 25.0):
        sym_b = sym_b.cut(Part.makeCylinder(4.0, 30.0, Vector(hx, 40, -5), Vector(0, 0, 1)))
    out["symmetric_tie"] = sd.compare_step_files(
        export(sym_a, td, "sym_a.step"),
        export(sym_b, td, "sym_b.step"),
    )

    # 9) External boss diameter change
    boss_a = Part.makeBox(100, 80, 20).fuse(Part.makeCylinder(10.0, 15.0, Vector(50, 40, 20), Vector(0, 0, 1)))
    boss_b = Part.makeBox(100, 80, 20).fuse(Part.makeCylinder(14.0, 15.0, Vector(50, 40, 20), Vector(0, 0, 1)))
    out["boss_dia_only"] = sd.compare_step_files(
        export(boss_a, td, "boss_a.step"),
        export(boss_b, td, "boss_b.step"),
    )

    # 10) Invalid STEP rejection
    out["invalid_step"] = sd.compare_step_files(p_base, {str(INVALID_FIXTURES / 'corrupt_syntax.step')!r})

print("__JSON_RESULT__:" + json.dumps(out))
"""
        rc, data, _ = _run_freecad_python(code)
        self.assertEqual(rc, 0)

        def events_of(res, kind):
            return [e for e in res.get("events", []) if e.get("event_type") == kind]

        # 1) A -> A, order scrambled, axis flipped: ZERO geometry changes
        for label in ("a_to_a", "order_scrambled", "axis_flipped"):
            r = data[label]
            self.assertTrue(r["success"], f"{label} failed: {r}")
            self.assertEqual(r["geometry_change_count"], 0, f"{label}: expected 0 changes, got {r['events']}")
            self.assertFalse(r["reinspection_required"])

        # 2) A -> B (60 -> 62 mm): 0 vol/area delta, SINGLE moved stepped bore axis, signed +2.0 mm
        ab = data["a_to_b"]
        self.assertTrue(ab["success"])
        self.assertAlmostEqual(ab["deltas"]["volume_mm3"], 0.0, delta=1e-2)
        self.assertAlmostEqual(ab["deltas"]["surface_area_mm2"], 0.0, delta=1e-2)
        pos_ev = events_of(ab, "hole_position_changed")
        self.assertEqual(len(pos_ev), 1, f"Stepped bore + through-hole must count as 1 axis move: {ab['events']}")
        self.assertAlmostEqual(pos_ev[0]["center_delta_mm"], 2.0, delta=0.05)
        self.assertEqual(len(pos_ev[0]["coaxial_segments"]), 2)
        self.assertEqual(events_of(ab, "unclassified_geometry_change"), [])
        self.assertTrue(ab["reinspection_required"])

        primary_cd = [c for c in ab["center_distance_changes"] if c.get("is_primary_bore_pair")]
        self.assertEqual(len(primary_cd), 1, f"Expected primary bore pair distance change: {ab['center_distance_changes']}")
        self.assertAlmostEqual(primary_cd[0]["before_distance_mm"], 60.0, delta=0.05)
        self.assertAlmostEqual(primary_cd[0]["after_distance_mm"], 62.0, delta=0.05)
        self.assertAlmostEqual(primary_cd[0]["delta_mm"], 2.0, delta=0.05)

        # 3) B -> A (62 -> 60 mm): signed -2.0 mm vs unsigned center_delta_mm = 2.0
        ba = data["b_to_a"]
        ba_pos = events_of(ba, "hole_position_changed")
        self.assertEqual(len(ba_pos), 1)
        self.assertAlmostEqual(ba_pos[0]["center_delta_mm"], 2.0, delta=0.05)
        ba_primary = [c for c in ba["center_distance_changes"] if c.get("is_primary_bore_pair")]
        self.assertEqual(len(ba_primary), 1)
        self.assertAlmostEqual(ba_primary[0]["before_distance_mm"], 62.0, delta=0.05)
        self.assertAlmostEqual(ba_primary[0]["after_distance_mm"], 60.0, delta=0.05)
        self.assertAlmostEqual(ba_primary[0]["delta_mm"], -2.0, delta=0.05)

        # 4) Hole added & Hole removed
        self.assertEqual(len(events_of(data["hole_added"], "hole_added")), 1)
        self.assertEqual(events_of(data["hole_added"], "unclassified_geometry_change"), [])
        self.assertEqual(len(events_of(data["hole_removed"], "hole_removed")), 1)
        self.assertEqual(events_of(data["hole_removed"], "unclassified_geometry_change"), [])

        # 5) Diameter-only change (Ø10 -> Ø14, delta +4.0, no false position/unclassified)
        dia_ev = events_of(data["dia_only"], "hole_diameter_changed")
        self.assertEqual(len(dia_ev), 1)
        self.assertAlmostEqual(dia_ev[0]["before_diameter_mm"], 10.0, delta=0.05)
        self.assertAlmostEqual(dia_ev[0]["after_diameter_mm"], 14.0, delta=0.05)
        self.assertAlmostEqual(dia_ev[0]["delta_diameter_mm"], 4.0, delta=0.05)
        self.assertEqual(events_of(data["dia_only"], "hole_position_changed"), [])
        self.assertEqual(events_of(data["dia_only"], "unclassified_geometry_change"), [])

        # 6) Depth-only change (15 -> 30, delta +15.0, NO false hole_position_changed!)
        dep_ev = events_of(data["depth_only"], "hole_depth_changed")
        self.assertEqual(len(dep_ev), 1, f"Expected depth change: {data['depth_only']['events']}")
        self.assertAlmostEqual(dep_ev[0]["before_depth_mm"], 15.0, delta=0.1)
        self.assertAlmostEqual(dep_ev[0]["after_depth_mm"], 30.0, delta=0.1)
        self.assertAlmostEqual(dep_ev[0]["delta_depth_mm"], 15.0, delta=0.1)
        self.assertEqual(events_of(data["depth_only"], "hole_position_changed"), [])
        self.assertEqual(events_of(data["depth_only"], "unclassified_geometry_change"), [])
        flip = data["flipped_opening"]
        self.assertTrue(flip["reinspection_required"])
        self.assertTrue(flip["approval_blocked"])
        self.assertEqual(len(events_of(flip, "hole_position_changed")), 1)
        self.assertEqual(events_of(flip, "hole_depth_changed"), [])
        self.assertEqual(flip["events"][0]["center_delta_mm"], 25)
        self.assertIn("axial", flip["checklist"][0]["check"].lower())
        for key, area in (("swapped_pockets", -30), ("equal_area_swap", 0)):
            swap = data[key]
            self.assertEqual(swap["deltas"]["surface_area_mm2"], area)
            self.assertEqual(swap["deltas"]["volume_mm3"], 0)
            self.assertTrue(swap["reinspection_required"])
            self.assertEqual(len(events_of(swap, "unclassified_geometry_change")), 1)

        # 7) Bolt pattern change (PCD 44 -> 52)
        bp_ev = events_of(data["bolt_pattern"], "bolt_pattern_changed")
        self.assertGreaterEqual(len(bp_ev), 1, f"Expected bolt_pattern_changed: {data['bolt_pattern']['events']}")
        self.assertAlmostEqual(bp_ev[0]["before_pcd_mm"], 44.0, delta=0.1)
        self.assertAlmostEqual(bp_ev[0]["after_pcd_mm"], 52.0, delta=0.1)
        self.assertEqual(bp_ev[0]["before_count"], 4)
        self.assertEqual(bp_ev[0]["after_count"], 4)

        # 8) Pocket-only change AND simultaneous hole + pocket change
        self.assertGreaterEqual(len(events_of(data["pocket_only"], "unclassified_geometry_change")), 1)
        self.assertGreaterEqual(len(events_of(data["hole_and_pocket"], "hole_diameter_changed")), 1)
        self.assertGreaterEqual(len(events_of(data["hole_and_pocket"], "unclassified_geometry_change")), 1)

        # 9) Coordinate frame shifted (translation & rotation) -> ambiguous warning, shift NOT aligned away
        fs = data["frame_shifted"]
        self.assertEqual(fs["coordinate_frame_check"]["status"], "ambiguous")
        self.assertFalse(fs["coordinate_frame_check"]["auto_aligned"])
        self.assertGreaterEqual(len(fs["warnings"]), 1)
        self.assertGreaterEqual(fs["geometry_change_count"], 1)

        fr = data["frame_rotated"]
        self.assertEqual(fr["coordinate_frame_check"]["status"], "ambiguous")
        self.assertFalse(fr["coordinate_frame_check"]["auto_aligned"])
        self.assertGreaterEqual(fr["coordinate_frame_check"]["principal_axis_rotation_deg"], 85.0)
        self.assertGreaterEqual(len(fr["warnings"]), 1)

        # 10) Nearest-neighbor duplicate trap & symmetric neighborhood tie
        nn = data["nn_duplicate_trap"]
        nn_pos = events_of(nn, "hole_position_changed")
        self.assertEqual(len(nn_pos), 1, f"Expected single 1-to-1 move without duplicate matching: {nn['events']}")
        self.assertAlmostEqual(nn_pos[0]["center_delta_mm"], 10.0, delta=0.1)
        self.assertEqual(events_of(nn, "hole_added"), [])
        self.assertEqual(events_of(nn, "hole_removed"), [])

        sym = data["symmetric_tie"]
        sym_pos = events_of(sym, "hole_position_changed")
        self.assertEqual(len(sym_pos), 1, f"Expected single moved isolated hole: {sym['events']}")
        self.assertAlmostEqual(sym_pos[0]["center_delta_mm"], 3.0, delta=0.1)

        # 11) External boss diameter change & global metrics schema completeness
        bd = data["boss_dia_only"]
        boss_ev = events_of(bd, "boss_diameter_changed")
        self.assertEqual(len(boss_ev), 1, f"Expected boss_diameter_changed: {bd['events']}")
        self.assertAlmostEqual(boss_ev[0]["before_diameter_mm"], 20.0, delta=0.1)
        self.assertAlmostEqual(boss_ev[0]["after_diameter_mm"], 28.0, delta=0.1)
        self.assertEqual(events_of(bd, "unclassified_geometry_change"), [])
        for side in ("baseline", "candidate"):
            for req_key in ("bounding_box", "volume_mm3", "surface_area_mm2", "center_of_mass", "face_count", "solid_count"):
                self.assertIn(req_key, ab[side])

        # 12) Invalid STEP rejected cleanly
        self.assertFalse(data["invalid_step"]["success"])
        self.assertEqual(data["invalid_step"].get("code"), "INVALID_STEP_GEOMETRY")


if __name__ == "__main__":
    unittest.main(verbosity=2)
