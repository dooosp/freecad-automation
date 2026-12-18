#!/usr/bin/env python3
"""A2 tests: STEP geometry validation, cylinder classification, and split-face merging."""

import json
import math
import os
from pathlib import Path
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


def _run_freecad_python(code):
    """Execute a small Python verification snippet inside FreeCADCmd and parse final JSON line."""
    with tempfile.NamedTemporaryFile("w", suffix=".py", delete=False, encoding="utf-8") as tmp:
        tmp.write(code)
        tmp_path = tmp.name
    try:
        proc = subprocess.run(
            [FREECAD_BIN, tmp_path],
            capture_output=True,
            text=True,
            cwd=str(ROOT),
            timeout=60,
            check=False,
        )
    finally:
        try:
            os.unlink(tmp_path)
        except OSError:
            pass
    marker = "__JSON_RESULT__:"
    for line in reversed(proc.stdout.splitlines()):
        if line.startswith(marker):
            return proc.returncode, json.loads(line[len(marker):]), proc.stderr
    raise AssertionError(
        f"No JSON marker in FreeCADCmd output (rc={proc.returncode})\n"
        f"STDOUT:\n{proc.stdout[-2000:]}\nSTDERR:\n{proc.stderr[-2000:]}"
    )


class TestStepDetectorPlainPython(unittest.TestCase):
    """Plain Python import safety, pure helpers, and runtime-unavailable contract."""

    def test_plain_python_import_and_runtime_unavailable_code(self):
        import step_feature_detector as sfd

        self.assertTrue(callable(sfd.analyze_step))
        self.assertTrue(callable(sfd.extract_cylinders_from_step))
        # Plain Python (without FreeCAD bindings) must distinguish runtime unavailability
        # from INVALID_STEP_GEOMETRY without calling sys.exit().
        try:
            import FreeCAD  # noqa: F401
            has_fc = True
        except Exception:
            has_fc = False
        if not has_fc:
            res = sfd.analyze_step(str(FIXTURES / "simple_bracket.step"))
            self.assertFalse(res["success"])
            self.assertEqual(res.get("code"), "FREECAD_RUNTIME_UNAVAILABLE")

    def test_angular_interval_union_across_seam(self):
        import step_feature_detector as sfd

        # Two connected halves wrapping across 0/360 seam -> 360.0 deg
        span = sfd._merge_angular_intervals([(270.0, 360.0), (0.0, 90.0), (90.0, 270.0)])
        self.assertAlmostEqual(span, 360.0, places=3)
        # Disjoint 90-deg arcs -> 180.0 deg
        span2 = sfd._merge_angular_intervals([(0.0, 90.0), (180.0, 270.0)])
        self.assertAlmostEqual(span2, 180.0, places=3)

    def test_ambiguous_normal_vs_solid_probe_excluded_from_confirmed_holes(self):
        import step_feature_detector as sfd

        # Simulate disagreement: normal votes internal (+1), solid probe votes external
        sense, verified, confidence = sfd._resolve_radial_classification(
            normal_votes=["internal", "internal", "internal"],
            solid_votes=["external", "external", "external"],
        )
        self.assertEqual(sense, "ambiguous")
        self.assertFalse(verified)
        self.assertEqual(confidence, "low")

        # Agreement -> high confidence
        sense_ok, verified_ok, conf_ok = sfd._resolve_radial_classification(
            normal_votes=["internal", "internal"],
            solid_votes=["internal", "internal"],
        )
        self.assertEqual(sense_ok, "internal")
        self.assertTrue(verified_ok)
        self.assertEqual(conf_ok, "high")


@unittest.skipUnless(FREECAD_BIN, "FreeCADCmd binary not available")
class TestStepGeometryAndCylindersRuntime(unittest.TestCase):
    """Real FreeCAD runtime verification of STEP validation and cylinder geometry."""

    def test_valid_fixtures_and_invalid_step_rejection_contract(self):
        code = f"""
import json, sys, os
sys.path.insert(0, {str(SCRIPTS)!r})
import step_feature_detector as sfd

valid_paths = [
    {str(FIXTURES / 'simple_bracket.step')!r},
    {str(FIXTURES / 'machined_hole_pattern.step')!r},
    {str(FIXTURES / 'small_assembly.step')!r},
]
invalid_paths = [
    {str(INVALID_FIXTURES / 'empty_data.step')!r},
    {str(INVALID_FIXTURES / 'corrupt_syntax.step')!r},
    {str(INVALID_FIXTURES / 'open_shell_no_solid.step')!r},
    {str(INVALID_FIXTURES / 'does_not_exist.step')!r},
]
out = {{"valid": {{}}, "invalid": {{}}}}
for p in valid_paths:
    r = sfd.analyze_step(p)
    out["valid"][os.path.basename(p)] = {{
        "success": r.get("success"),
        "body_count": r.get("body_count"),
        "part_kind": r.get("part_kind"),
        "volume": r.get("volume"),
        "cyl_count": len(r.get("features", {{}}).get("cylinders", [])),
    }}
for p in invalid_paths:
    r = sfd.analyze_step(p)
    out["invalid"][os.path.basename(p)] = {{
        "success": r.get("success"),
        "code": r.get("code"),
        "error": r.get("error"),
    }}
print("__JSON_RESULT__:" + json.dumps(out))
"""
        rc, data, _ = _run_freecad_python(code)
        self.assertEqual(rc, 0)

        for fname in ("simple_bracket.step", "machined_hole_pattern.step", "small_assembly.step"):
            v = data["valid"][fname]
            self.assertTrue(v["success"], f"Expected valid fixture {fname} to succeed: {v}")
            self.assertGreater(v["volume"], 0)
            self.assertGreaterEqual(v["cyl_count"], 1)
        self.assertEqual(data["valid"]["small_assembly.step"]["body_count"], 3)
        self.assertEqual(data["valid"]["small_assembly.step"]["part_kind"], "assembly")

        for fname in ("empty_data.step", "corrupt_syntax.step", "open_shell_no_solid.step", "does_not_exist.step"):
            inv = data["invalid"][fname]
            self.assertFalse(inv["success"], f"Invalid fixture {fname} must fail: {inv}")
            self.assertEqual(inv["code"], "INVALID_STEP_GEOMETRY", f"Wrong error code for {fname}: {inv}")

        # CLI entrypoint must return exact same code and exit non-zero
        proc = subprocess.run(
            [FREECAD_BIN, str(SCRIPTS / "step_feature_detector.py")],
            input=json.dumps({"file": str(INVALID_FIXTURES / "open_shell_no_solid.step")}),
            capture_output=True,
            text=True,
            cwd=str(ROOT),
            timeout=60,
            check=False,
        )
        self.assertNotEqual(proc.returncode, 0)
        json_line = next(line for line in proc.stdout.splitlines() if line.strip().startswith("{"))
        cli_payload = json.loads(json_line)
        self.assertFalse(cli_payload["success"])
        self.assertEqual(cli_payload["code"], "INVALID_STEP_GEOMETRY")

    def test_full_split_partial_boss_cone_torus_tilted_and_rotation_invariance(self):
        code = f"""
import json, math, os, sys, tempfile
import FreeCAD, Part
from FreeCAD import Vector
sys.path.insert(0, {str(SCRIPTS)!r})
import step_feature_detector as sfd

def build_test_solid():
    # Base 100x80x40 with:
    # 1) 90-deg external corner fillet (R=6)
    # 2) External boss on top (R=12, H=15)
    # 3) Full 360-deg Z-axis through-hole (R=8, H=40)
    # 4) Internal 90-deg pocket corner fillet (R=5) inside a pocket cut
    # 5) Cone on top of boss + Torus ring fused cleanly
    # 6) Tilted cylinder hole along normalized (1, 1, 1) axis
    # 7) Cross-hole trimming the UV midpoint of hole (R=8)
    box = Part.makeBox(100, 80, 40)
    corner_edge = [
        e for e in box.Edges
        if abs(e.BoundBox.XMin) < 1e-4 and abs(e.BoundBox.XMax) < 1e-4
        and abs(e.BoundBox.YMin) < 1e-4 and abs(e.BoundBox.YMax) < 1e-4
    ]
    body = box.makeFillet(6.0, corner_edge)

    # Pocket with filleted internal corner (90-deg internal partial cylinder R=5)
    pocket = Part.makeBox(26, 26, 20, Vector(66, 46, 25))
    p_edge = [
        e for e in pocket.Edges
        if abs(e.BoundBox.XMin - 66) < 1e-4 and abs(e.BoundBox.XMax - 66) < 1e-4
        and abs(e.BoundBox.YMin - 46) < 1e-4 and abs(e.BoundBox.YMax - 46) < 1e-4
    ]
    pocket = pocket.makeFillet(5.0, p_edge)
    body = body.cut(pocket)

    # External boss (R=12, H=15) + Cone (R1=10, R2=5, H=10) on top
    boss = Part.makeCylinder(12.0, 15.0, Vector(30, 60, 40), Vector(0, 0, 1))
    cone = Part.makeCone(10.0, 5.0, 10.0, Vector(30, 60, 55), Vector(0, 0, 1))
    body = body.fuse(boss).fuse(cone)

    # Torus feature on top face (R1=8, R2=2.5)
    torus = Part.makeTorus(8.0, 2.5, Vector(78, 18, 40))
    body = body.fuse(torus)

    # Full Z-axis through hole (R=8, H=40) with perpendicular cross-hole removing UV midpoint
    main_hole = Part.makeCylinder(8.0, 50.0, Vector(30, 25, -5), Vector(0, 0, 1))
    body = body.cut(main_hole)
    cross_hole = Part.makeCylinder(2.5, 36.0, Vector(12, 25, 20), Vector(1, 0, 0))
    body = body.cut(cross_hole)

    # Tilted blind hole along [0, 1, 1] entering top face (known true axial length!)
    tilt_dir = Vector(0, 1, 1)
    tilt_dir.normalize()
    # Start at (55, 10, 10), length 30 along (0, 1/sqrt2, 1/sqrt2) -> exits top Z=40 at t = 30/sqrt2? No:
    # Make a tilted through-hole of exact known length on a tilted block OR blind hole inside block:
    # Start at (55, 20, 15), go along (0, 1, 1)/sqrt2 for length 18 -> ends at y=20+12.73=32.73, z=15+12.73=27.73 (inside box!)
    # Better: enter from Z=40 down along (0, -1, -1) -> wait: enter from Z=40 with start at (55, 20, 20), length 35 along (0, 1, 1)/sqrt2:
    # At Z=40: t_exit = (40 - 20) * sqrt(2) = 28.284mm; inside block from t=0 to t=28.284mm!
    tilt_hole = Part.makeCylinder(4.0, 45.0, Vector(55, 20, 20), tilt_dir)
    body = body.cut(tilt_hole)
    return body

def build_split_bore_solid(split_axis="y"):
    # Splitting along Y=30 aligns with OCCT's +X seam -> exact 2 halves (180 + 180).
    # Splitting along X=40 crosses OCCT's +X seam -> 3 faces (90 + 90 + 180) wrapping 0/360.
    bore = Part.makeCylinder(7.0, 35.0, Vector(40, 30, -5), Vector(0, 0, 1))
    if split_axis == "y":
        a = Part.makeBox(80, 30, 25, Vector(0, 0, 0)).cut(bore)
        b = Part.makeBox(80, 30, 25, Vector(0, 30, 0)).cut(bore)
    else:
        a = Part.makeBox(40, 60, 25, Vector(0, 0, 0)).cut(bore)
        b = Part.makeBox(40, 60, 25, Vector(40, 0, 0)).cut(bore)
    # Fuse WITHOUT removeSplitter so the cylindrical faces remain split!
    return a.fuse(b)

with tempfile.TemporaryDirectory() as td:
    s1 = build_test_solid()
    p1 = os.path.join(td, "upright.step")
    s1.exportStep(p1)

    s1_rt = s1.copy()
    s1_rt.rotate(Vector(0, 0, 0), Vector(1, 2, 3), 53.0)
    s1_rt.translate(Vector(140.0, -75.0, 62.5))
    p1_rt = os.path.join(td, "rotated_translated.step")
    s1_rt.exportStep(p1_rt)

    s_split2 = build_split_bore_solid("y")
    p_split2 = os.path.join(td, "split_bore_2.step")
    s_split2.exportStep(p_split2)

    s_split3 = build_split_bore_solid("x")
    p_split3 = os.path.join(td, "split_bore_3.step")
    s_split3.exportStep(p_split3)

    # BSplineSurface loft (ellipse -> rotated ellipse) must be excluded from cylinders
    e0 = Part.Ellipse(Vector(0, 0, 0), 14, 9).toShape()
    e1 = Part.Ellipse(Vector(0, 0, 20), 16, 10).toShape()
    e1.rotate(Vector(0, 0, 20), Vector(0, 0, 1), 90.0)
    loft_solid = Part.makeLoft([Part.Wire([e0]), Part.Wire([e1])], True, False)
    p_loft = os.path.join(td, "bspline_loft.step")
    loft_solid.exportStep(p_loft)

    r_up = sfd.analyze_step(p1)
    r_rt = sfd.analyze_step(p1_rt)
    r_sp2 = sfd.analyze_step(p_split2)
    r_sp3 = sfd.analyze_step(p_split3)
    r_loft = sfd.analyze_step(p_loft)

    sp2_shape = Part.read(p_split2)
    sp3_shape = Part.read(p_split3)
    raw_sp2 = sfd.extract_cylinders_from_step(sp2_shape, cylinders_only=True, merge_split_faces=False)
    merged_sp2 = sfd.extract_cylinders_from_step(sp2_shape, cylinders_only=True, merge_split_faces=True)
    raw_sp3 = sfd.extract_cylinders_from_step(sp3_shape, cylinders_only=True, merge_split_faces=False)
    merged_sp3 = sfd.extract_cylinders_from_step(sp3_shape, cylinders_only=True, merge_split_faces=True)

    out = {{
        "upright": {{
            "success": r_up["success"],
            "surface_types": r_up["features"].get("surface_types"),
            "cylinders": r_up["features"]["cylinders"],
        }},
        "rotated": {{
            "success": r_rt["success"],
            "surface_types": r_rt["features"].get("surface_types"),
            "cylinders": r_rt["features"]["cylinders"],
        }},
        "split2": {{
            "success": r_sp2["success"],
            "raw_count": len(raw_sp2),
            "raw_spans": sorted(round(c["angular_span_deg"], 1) for c in raw_sp2),
            "merged_count": len(merged_sp2),
            "merged": merged_sp2,
        }},
        "split3": {{
            "success": r_sp3["success"],
            "raw_count": len(raw_sp3),
            "raw_spans": sorted(round(c["angular_span_deg"], 1) for c in raw_sp3),
            "merged_count": len(merged_sp3),
            "merged": merged_sp3,
        }},
        "bspline": {{
            "success": r_loft["success"],
            "surface_types": r_loft["features"].get("surface_types"),
            "cylinders": r_loft["features"]["cylinders"],
        }},
    }}
print("__JSON_RESULT__:" + json.dumps(out))
"""
        rc, data, _ = _run_freecad_python(code)
        self.assertEqual(rc, 0)

        for mode in ("upright", "rotated"):
            res = data[mode]
            self.assertTrue(res["success"])
            # Cone and Toroid (Torus) must be tracked in surface_types and excluded from cylinders
            st = res["surface_types"]
            self.assertGreaterEqual(st.get("Cone", 0), 1, f"{mode}: expected Cone in surface_types: {st}")
            self.assertGreaterEqual(st.get("Toroid", 0), 1, f"{mode}: expected Toroid in surface_types: {st}")

            cyls = res["cylinders"]
            # Helper to find cylinder by radius (all test radii are distinct: 2.5, 4, 5, 6, 8, 12)
            by_r = {}
            for c in cyls:
                by_r.setdefault(round(c["radius"], 1), []).append(c)

            # 1) External boss R=12 (full 360, external, NOT hole, H=15)
            boss = by_r[12.0][0]
            self.assertEqual(boss["radial_sense"], "external")
            self.assertFalse(boss["is_hole"])
            self.assertTrue(boss["is_full_cylinder"])
            self.assertAlmostEqual(boss["angular_span_deg"], 360.0, delta=1.0)
            self.assertAlmostEqual(boss["height"], 15.0, delta=0.2)
            self.assertTrue(boss["classification_verified"])

            # 2) 90-deg external corner fillet R=6 (partial 90, external, NOT hole, H=40)
            ext_fillet = by_r[6.0][0]
            self.assertEqual(ext_fillet["radial_sense"], "external")
            self.assertFalse(ext_fillet["is_hole"])
            self.assertTrue(ext_fillet["is_partial"])
            self.assertAlmostEqual(ext_fillet["angular_span_deg"], 90.0, delta=1.0)
            self.assertAlmostEqual(ext_fillet["height"], 40.0, delta=0.2)

            # 3) 90-deg internal pocket corner fillet R=5 (partial 90, internal, NOT confirmed full hole)
            int_fillet = by_r[5.0][0]
            self.assertEqual(int_fillet["radial_sense"], "internal")
            self.assertFalse(int_fillet["is_hole"])
            self.assertTrue(int_fillet["is_partial"])
            self.assertAlmostEqual(int_fillet["angular_span_deg"], 90.0, delta=1.0)
            self.assertAlmostEqual(int_fillet["height"], 15.0, delta=0.2)

            # 4) Main through-hole R=8 (UV midpoint trimmed by cross-hole, still full 360 confirmed hole, H=40)
            main_hole = by_r[8.0][0]
            self.assertEqual(main_hole["radial_sense"], "internal")
            self.assertTrue(main_hole["is_hole"])
            self.assertTrue(main_hole["is_full_cylinder"])
            self.assertAlmostEqual(main_hole["height"], 40.0, delta=0.2)
            self.assertTrue(main_hole["classification_verified"])

            # 5) Tilted blind hole R=4 along (0,1,1)/sqrt2: true axial length from Z=20 to Z=40 is ~28.284 + rim delta
            tilt_hole = by_r[4.0][0]
            self.assertEqual(tilt_hole["radial_sense"], "internal")
            self.assertTrue(tilt_hole["is_hole"])
            self.assertTrue(tilt_hole["classification_verified"])
            # Oblique cut at Z=40 shifts rim by +R = +4mm along axis -> max axial span = 20*sqrt(2) + 4 = 32.284mm
            self.assertAlmostEqual(tilt_hole["height"], 20.0 * math.sqrt(2.0) + 4.0, delta=0.35)

        # 1) Exact 2-half split bore (180 + 180 -> 1 confirmed 360-deg full hole)
        sp2 = data["split2"]
        self.assertTrue(sp2["success"])
        self.assertEqual(sp2["raw_count"], 2, f"Expected 2 raw half-cylinder faces: {sp2}")
        self.assertEqual(sp2["raw_spans"], [180.0, 180.0])
        self.assertEqual(sp2["merged_count"], 1, f"Expected split halves to merge into 1 bore: {sp2}")
        mb2 = sp2["merged"][0]
        self.assertTrue(mb2["is_hole"])
        self.assertTrue(mb2["is_full_cylinder"])
        self.assertAlmostEqual(mb2["angular_span_deg"], 360.0, delta=1.0)
        self.assertEqual(mb2["merged_face_count"], 2)
        self.assertAlmostEqual(mb2["height"], 25.0, delta=0.2)

        # 2) Seam-wrapping 3-face split bore (90 + 90 + 180 across 0/360 seam -> 1 confirmed 360-deg full hole)
        sp3 = data["split3"]
        self.assertTrue(sp3["success"])
        self.assertEqual(sp3["raw_count"], 3, f"Expected 3 raw split faces crossing seam: {sp3}")
        self.assertEqual(sp3["raw_spans"], [90.0, 90.0, 180.0])
        self.assertEqual(sp3["merged_count"], 1)
        mb3 = sp3["merged"][0]
        self.assertTrue(mb3["is_hole"])
        self.assertTrue(mb3["is_full_cylinder"])
        self.assertAlmostEqual(mb3["angular_span_deg"], 360.0, delta=1.0)
        self.assertEqual(mb3["merged_face_count"], 3)
        self.assertAlmostEqual(mb3["height"], 25.0, delta=0.2)

        # 3) BSplineSurface loft excluded from cylinders and recorded in surface_types
        bsp = data["bspline"]
        self.assertTrue(bsp["success"])
        self.assertGreaterEqual(bsp["surface_types"].get("BSplineSurface", 0), 1)
        self.assertEqual(bsp["cylinders"], [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
