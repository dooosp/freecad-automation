#!/usr/bin/env python3
"""A4 tests: standalone 3D B-Rep DFM (DFM-01..06), unverified geometry, FCStd target selection, and error propagation."""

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


class TestBrepDfmPlainPythonContract(unittest.TestCase):
    """Plain-Python import safety, TOML estimation metadata, and runtime-unavailable contract."""

    def test_toml_only_dfm_explicitly_marks_config_estimate(self):
        import dfm_checker

        cfg = {
            "name": "simple_plate",
            "final": "plate",
            "manufacturing": {"process": "machining"},
            "shapes": [
                {"id": "plate", "type": "box", "length": 80, "width": 60, "height": 15, "position": [0, 0, 0]},
                {"id": "h1", "type": "cylinder", "radius": 5, "height": 20, "position": [40, 30, -2]},
            ],
            "operations": [{"op": "cut", "base": "plate", "tool": "h1", "result": "plate"}],
        }
        res = dfm_checker.run_dfm_check(cfg)
        self.assertTrue(res["success"])
        self.assertEqual(res.get("analysis_engine"), "config_estimate")
        self.assertEqual(res.get("analysis_basis"), "toml_config_estimation")
        self.assertFalse(res.get("geometry_verified"))
        for key in ("checks", "issues", "summary", "score"):
            self.assertIn(key, res)

    def test_brep_dfm_plain_python_import_and_missing_runtime_contract(self):
        import brep_dfm

        self.assertTrue(callable(brep_dfm.run_brep_dfm))
        self.assertTrue(callable(brep_dfm.run_brep_dfm_on_shape))
        # When FreeCAD binary/bindings are explicitly unavailable, must return FREECAD_RUNTIME_UNAVAILABLE
        env = dict(os.environ)
        env["FREECAD_BIN"] = "/nonexistent/freecadcmd"
        env["FREECAD_CMD"] = "/nonexistent/freecadcmd"
        env["FREECAD_PYTHON"] = "/nonexistent/python"
        env["FCAD_DISABLE_DEFAULT_FREECAD_PATHS"] = "1"
        proc = subprocess.run(
            [sys.executable, str(SCRIPTS / "brep_dfm.py")],
            input=json.dumps({"file": str(FIXTURES / "simple_bracket.step"), "manufacturing": {"process": "machining"}}),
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
class TestBrepDfmAllRulesRuntime(unittest.TestCase):
    """Real FreeCAD B-Rep verification for DFM-01..06 positive/negative controls, unverified geometry, and FCStd."""

    def test_dfm_01_02_03_04_05_06_positive_and_negative_controls(self):
        code = f"""
import json, math, os, sys, tempfile
import FreeCAD, Part
from FreeCAD import Vector
sys.path.insert(0, {str(SCRIPTS)!r})
import brep_dfm

def run_on_solid(solid, td, name, **extra):
    p = os.path.join(td, f"{{name}}.step")
    solid.exportStep(p)
    cfg = {{"manufacturing": {{"process": "machining"}}}}
    cfg["manufacturing"].update(extra)
    return brep_dfm.run_brep_dfm(p, cfg)

out = {{}}
with tempfile.TemporaryDirectory() as td:
    # --- DFM-01 & DFM-02 POSITIVE: hole leaving 1.0mm outer wall (DFM-01 < 1.5 error AND DFM-02 < 10.0 error) ---
    s_thin = Part.makeBox(80, 60, 20).cut(Part.makeCylinder(5.0, 30.0, Vector(40, 6.0, -5), Vector(0, 0, 1)))
    out["thin_outer"] = run_on_solid(s_thin, td, "thin_outer", access_axis=[0, 0, 1])

    # --- DFM-01 POSITIVE (pocket wall): hole 1.0mm from internal pocket wall ---
    s_pock_base = Part.makeBox(100, 80, 25).cut(Part.makeBox(40, 40, 15, Vector(50, 20, 10)))
    # Pocket wall at x=50; hole R=5 at x=44 -> 50 - 44 - 5 = 1.0mm wall to pocket!
    s_thin_pocket = s_pock_base.cut(Part.makeCylinder(5.0, 35.0, Vector(44.0, 40.0, -5), Vector(0, 0, 1)))
    out["thin_pocket"] = run_on_solid(s_thin_pocket, td, "thin_pocket", access_axis=[0, 0, 1])

    # --- DFM-01 NEGATIVE (air gap across U-bracket): 1.0mm air gap between flanges must NOT fail DFM-01 ---
    # U-channel: bottom web Z=0..5, flange A Y=0..15 Z=0..40, flange B Y=16..31 Z=0..40 (1.0mm air gap Y=15..16!)
    # Hole along Y? Put Z-axis hole in flange A at y=10, R=4 -> wall to Y=15 is 1.0mm (real wall).
    # Better: hole in flange A at x=40, y=20 (flange A Y=0..30), air gap Y=30..31, flange B Y=31..50:
    # Hole at y=20, R=5 -> solid wall to Y=30 is 5.0mm (>= 1.5mm), while distance across air gap to flange B is 6.0mm;
    # To specifically test air-gap rejection: C-bracket with a hole along X in lower arm (Z=0..20, hole at Z=10, R=4 -> 6mm to top of arm Z=20)
    # and upper overhanging arm at Z=21..35 (1.0mm air gap at Z=20..21? No, distance to upper arm is 7.0mm).
    # Best air-gap test: hole R=4 at (20, 20) in flange A (X=0..40, Y=0..40, Z=0..20); cutout slot leaving 1.0mm air gap to flange B
    # doesn't make hole closer than wall. Instead: make a hole whose wall is cut open on one side by a 1mm-away parallel tab across air?
    # Simplest clean negative: centered hole R=5 at (40, 30) in 80x60x20 box -> wall=25mm (>= 1.5, >= 10), 0 DFM-01 & 0 DFM-02!
    s_clean = Part.makeBox(80, 60, 20).cut(Part.makeCylinder(5.0, 30.0, Vector(40, 30, -5), Vector(0, 0, 1)))
    out["clean_plate"] = run_on_solid(s_clean, td, "clean_plate", access_axis=[0, 0, 1])

    # --- DFM-03 POSITIVE (near non-intersecting holes): two Ø10 holes with 4.0mm solid ligament (< 10.0mm) ---
    s_near_h = Part.makeBox(100, 80, 20)
    s_near_h = s_near_h.cut(Part.makeCylinder(5.0, 30.0, Vector(43, 40, -5), Vector(0, 0, 1)))
    s_near_h = s_near_h.cut(Part.makeCylinder(5.0, 30.0, Vector(57, 40, -5), Vector(0, 0, 1)))
    out["near_holes"] = run_on_solid(s_near_h, td, "near_holes", access_axis=[0, 0, 1])

    # --- DFM-03 NEGATIVE 1 (far holes): two Ø10 holes with 20.0mm ligament ---
    s_far_h = Part.makeBox(120, 80, 20)
    s_far_h = s_far_h.cut(Part.makeCylinder(5.0, 30.0, Vector(45, 40, -5), Vector(0, 0, 1)))
    s_far_h = s_far_h.cut(Part.makeCylinder(5.0, 30.0, Vector(75, 40, -5), Vector(0, 0, 1)))
    out["far_holes"] = run_on_solid(s_far_h, td, "far_holes", access_axis=[0, 0, 1])

    # --- DFM-03 NEGATIVE 2 & DFM-05/06 POSITIVE (coaxial counterbore): Ø18x10 + Ø10x30 (NOT two holes, L/D=3.0, info step) ---
    s_cb = Part.makeBox(80, 80, 40)
    s_cb = s_cb.cut(Part.makeCylinder(5.0, 50.0, Vector(40, 40, -5), Vector(0, 0, 1)))
    s_cb = s_cb.cut(Part.makeCylinder(9.0, 15.0, Vector(40, 40, 30), Vector(0, 0, 1)))
    out["coaxial_cb"] = run_on_solid(s_cb, td, "coaxial_cb", access_axis=[0, 0, 1])

    # Same pilot spacing, different upper diameters. Only the two seats violate spacing.
    for offset in (20.3, 41.0):
        pilots = Part.makeBox(120, 100, 15)
        for x in (60 - offset / 2, 60 + offset / 2):
            pilots = pilots.cut(Part.makeCylinder(5, 17, Vector(x, 50, -1)))
        if offset == 20.3:
            out["pilots"] = run_on_solid(pilots, td, "pilots", access_axis=[0, 0, 1])
        for x in (60 - offset / 2, 60 + offset / 2):
            pilots = pilots.cut(Part.makeCylinder(10, 5, Vector(x, 50, 11)))
        key = "close_seats" if offset < 40 else "far_seats"
        out[key] = run_on_solid(pilots, td, key, access_axis=[0, 0, 1])

    # --- DFM-03 INTERSECTING HOLES: cross-drilled Ø6 intersecting Ø10 -> distinguished from near non-intersecting ---
    s_cross = Part.makeBox(80, 80, 40)
    s_cross = s_cross.cut(Part.makeCylinder(5.0, 50.0, Vector(40, 40, -5), Vector(0, 0, 1)))
    s_cross = s_cross.cut(Part.makeCylinder(3.0, 50.0, Vector(35, 40, 20), Vector(1, 0, 0)))
    out["cross_holes"] = run_on_solid(s_cross, td, "cross_holes", access_axis=[0, 0, 1])

    # --- DFM-04 POSITIVE (sharp 90-deg concave L-bracket) vs NEGATIVE (filleted L-bracket) ---
    s_l_sharp = Part.makeBox(80, 50, 12).fuse(Part.makeBox(12, 50, 50))
    out["l_sharp"] = run_on_solid(s_l_sharp, td, "l_sharp", access_axis=[0, 0, 1])

    inner_edge = [
        e for e in s_l_sharp.Edges
        if abs(e.BoundBox.XMin - 12.0) < 1e-3 and abs(e.BoundBox.XMax - 12.0) < 1e-3
        and abs(e.BoundBox.ZMin - 12.0) < 1e-3 and abs(e.BoundBox.ZMax - 12.0) < 1e-3
    ]
    s_l_fillet = s_l_sharp.makeFillet(4.0, inner_edge)
    out["l_fillet"] = run_on_solid(s_l_fillet, td, "l_fillet", access_axis=[0, 0, 1])

    # --- DFM-05 NEGATIVE (split 2-half bore must NOT double-sum height: H=25, D=10 -> L/D=2.5 <= 5.0) ---
    bore_sp = Part.makeCylinder(5.0, 35.0, Vector(40, 30, -5), Vector(0, 0, 1))
    s_split = Part.makeBox(80, 30, 25, Vector(0, 0, 0)).cut(bore_sp).fuse(
        Part.makeBox(80, 30, 25, Vector(0, 30, 0)).cut(bore_sp)
    )
    out["split_bore"] = run_on_solid(s_split, td, "split_bore", access_axis=[0, 0, 1])

    # --- DFM-06 POSITIVE 1: trapped coaxial internal undercut groove (Ø10 -> Ø20 -> Ø10) ---
    s_groove = Part.makeBox(80, 80, 40)
    s_groove = s_groove.cut(Part.makeCylinder(5.0, 50.0, Vector(40, 40, -5), Vector(0, 0, 1)))
    s_groove = s_groove.cut(Part.makeCylinder(10.0, 10.0, Vector(40, 40, 15), Vector(0, 0, 1)))
    out["trapped_groove"] = run_on_solid(s_groove, td, "trapped_groove", access_axis=[0, 0, 1])

    # --- DFM-06 POSITIVE 2: T-slot under access_axis=+Z (occluded roof) vs WITHOUT access_axis (risk candidate) ---
    s_tslot = Part.makeBox(100, 80, 40)
    s_tslot = s_tslot.cut(Part.makeBox(110, 10, 20, Vector(-5, 35, 25)))   # narrow upper neck Y=35..45 Z=25..40
    s_tslot = s_tslot.cut(Part.makeBox(110, 24, 10, Vector(-5, 28, 15)))   # wide lower chamber Y=28..52 Z=15..25
    out["tslot_with_axis"] = run_on_solid(s_tslot, td, "tslot_with_axis", access_axis=[0, 0, 1])
    out["tslot_no_axis"] = run_on_solid(s_tslot, td, "tslot_no_axis")

    # --- DFM-06 NEGATIVE: clean open straight slot under access_axis=+Z ---
    s_open_slot = Part.makeBox(100, 80, 40).cut(Part.makeBox(110, 16, 20, Vector(-5, 32, 25)))
    out["open_slot"] = run_on_solid(s_open_slot, td, "open_slot", access_axis=[0, 0, 1])

    # --- UNVERIFIED GEOMETRY 1: clean plate WITHOUT access_axis -> score < 100 & unverified_geometry ---
    out["clean_no_axis"] = run_on_solid(s_clean, td, "clean_no_axis")

    # --- UNVERIFIED GEOMETRY 2: excessive BSpline freeform loft -> score < 100 & low confidence ---
    e0 = Part.Ellipse(Vector(0, 0, 0), 14, 9).toShape()
    e1 = Part.Ellipse(Vector(0, 0, 20), 16, 10).toShape()
    e1.rotate(Vector(0, 0, 20), Vector(0, 0, 1), 90.0)
    s_loft = Part.makeLoft([Part.Wire([e0]), Part.Wire([e1])], True, False)
    out["bspline_loft"] = run_on_solid(s_loft, td, "bspline_loft", access_axis=[0, 0, 1])

    # --- UNVERIFIED GEOMETRY 3: multi-solid assembly fixture -> score < 100 & low confidence ---
    out["multi_solid"] = brep_dfm.run_brep_dfm({str(FIXTURES / 'small_assembly.step')!r}, {{"manufacturing": {{"process": "machining"}}}})

    # --- FCStd FINAL TARGET SELECTION: intermediate Boolean tools must NOT be counted as final part ---
    doc = FreeCAD.newDocument("fcstd_dfm_test")
    box_obj = doc.addObject("Part::Feature", "RawStock")
    box_obj.Shape = Part.makeBox(80, 60, 20)
    tool_obj = doc.addObject("Part::Feature", "CutTool")
    tool_obj.Shape = Part.makeCylinder(5.0, 30.0, Vector(40, 8.0, -5), Vector(0, 0, 1))  # leaves 3.0mm wall -> DFM-02 FAIL
    cut_obj = doc.addObject("Part::Cut", "FinalPart")
    cut_obj.Base = box_obj
    cut_obj.Tool = tool_obj
    doc.recompute()
    fcstd_path = os.path.join(td, "boolean_history.FCStd")
    doc.saveAs(fcstd_path)
    FreeCAD.closeDocument(doc.Name)
    out["fcstd_final"] = brep_dfm.run_brep_dfm(fcstd_path, {{"manufacturing": {{"process": "machining", "access_axis": [0, 0, 1]}}}})

    # --- INVALID INPUT PROPAGATION ---
    out["invalid_corrupt"] = brep_dfm.run_brep_dfm({str(INVALID_FIXTURES / 'corrupt_syntax.step')!r})
    out["invalid_open"] = brep_dfm.run_brep_dfm({str(INVALID_FIXTURES / 'open_shell_no_solid.step')!r})
    out["invalid_missing"] = brep_dfm.run_brep_dfm(os.path.join(td, "does_not_exist.step"))

print("__JSON_RESULT__:" + json.dumps(out))
"""
        rc, data, _ = _run_freecad_python(code)
        self.assertEqual(rc, 0)

        def rules(res, code_id, severities=None):
            items = [c for c in res.get("checks", []) if c.get("code") == code_id]
            if severities is not None:
                items = [c for c in items if c.get("severity") in severities]
            return items

        # 1) DFM-01 & DFM-02 positive (outer wall 1.0mm & pocket wall 1.0mm)
        thin_outer = data["thin_outer"]
        self.assertEqual(thin_outer["analysis_engine"], "brep_3d")
        d1_outer = rules(thin_outer, "DFM-01", {"error"})
        d2_outer = rules(thin_outer, "DFM-02", {"error"})
        self.assertGreaterEqual(len(d1_outer), 1, f"Expected DFM-01 error: {thin_outer['checks']}")
        self.assertAlmostEqual(d1_outer[0]["actual_value"], 1.0, delta=0.05)
        self.assertTrue(d1_outer[0]["evidence"]["material_verified"])
        self.assertIn("closest_points_mm", d1_outer[0]["evidence"])
        self.assertGreaterEqual(len(d2_outer), 1, f"Expected DFM-02 error: {thin_outer['checks']}")
        self.assertAlmostEqual(d2_outer[0]["actual_value"], 1.0, delta=0.05)
        self.assertTrue(any("global" in s.lower() or "all" in s.lower() for s in thin_outer.get("scope_limitations", [])))

        thin_pocket = data["thin_pocket"]
        d1_pock = rules(thin_pocket, "DFM-01", {"error"})
        self.assertGreaterEqual(len(d1_pock), 1, f"Expected DFM-01 pocket error: {thin_pocket['checks']}")
        self.assertAlmostEqual(d1_pock[0]["actual_value"], 1.0, delta=0.05)

        # Clean plate with explicit access_axis -> 100 score, 0 errors/warnings
        clean = data["clean_plate"]
        self.assertEqual(clean["summary"]["errors"], 0)
        self.assertEqual(clean["summary"]["warnings"], 0)
        self.assertEqual(clean["score"], 100)
        self.assertEqual(clean["unverified_geometry"], [])
        self.assertEqual(clean["overall_confidence"], "high")

        # 2) DFM-03 positive (4.0mm ligament) vs far holes vs coaxial CB vs intersecting cross-holes
        near_h = data["near_holes"]
        d3_near = rules(near_h, "DFM-03", {"warning", "error"})
        self.assertEqual(len(d3_near), 1, f"Expected 1 DFM-03 warning: {near_h['checks']}")
        self.assertAlmostEqual(d3_near[0]["actual_value"], 4.0, delta=0.05)
        self.assertEqual(d3_near[0]["evidence"]["interaction_kind"], "near_non_intersecting")
        self.assertTrue(d3_near[0]["evidence"]["material_verified"])

        self.assertEqual(rules(data["far_holes"], "DFM-03", {"warning", "error"}), [])
        self.assertEqual(rules(data["coaxial_cb"], "DFM-03", {"warning", "error"}), [])
        for label in ("pilots", "far_seats"):
            self.assertEqual(rules(data[label], "DFM-03"), [])
        seat = rules(data["close_seats"], "DFM-03", {"warning"})
        self.assertEqual(len(seat), 1)
        self.assertAlmostEqual(seat[0]["actual_value"], 0.3, places=3)
        self.assertTrue(seat[0]["evidence"]["material_verified"])
        self.assertLess(data["close_seats"]["score"], 100)

        cross_h = data["cross_holes"]
        self.assertEqual(rules(cross_h, "DFM-03", {"warning", "error"}), [])
        d3_cross_info = rules(cross_h, "DFM-03", {"info"})
        self.assertGreaterEqual(len(d3_cross_info), 1, f"Expected intersecting hole info: {cross_h['checks']}")
        self.assertEqual(d3_cross_info[0]["evidence"]["interaction_kind"], "intersecting_holes")

        # 3) DFM-04 sharp concave L-bracket vs filleted L-bracket vs convex clean plate
        d4_sharp = rules(data["l_sharp"], "DFM-04", {"warning", "error"})
        self.assertEqual(len(d4_sharp), 1, f"Expected DFM-04 warning on sharp L-bracket: {data['l_sharp']['checks']}")
        self.assertGreaterEqual(d4_sharp[0]["actual_value"], 1)
        self.assertEqual(rules(data["l_fillet"], "DFM-04", {"warning", "error"}), [])
        self.assertEqual(rules(clean, "DFM-04", {"warning", "error"}), [])

        # 4) DFM-05 coaxial counterbore & split bore must NOT double-sum
        self.assertEqual(rules(data["coaxial_cb"], "DFM-05", {"warning", "error"}), [])
        self.assertEqual(rules(data["split_bore"], "DFM-05", {"warning", "error"}), [])

        # 5) DFM-06 accessible coaxial counterbore (info) vs trapped groove (warning) vs T-slot vs open slot
        d6_cb_info = rules(data["coaxial_cb"], "DFM-06", {"info"})
        self.assertGreaterEqual(len(d6_cb_info), 1, f"Expected DFM-06 counterbore info: {data['coaxial_cb']['checks']}")
        self.assertEqual(rules(data["coaxial_cb"], "DFM-06", {"warning", "error"}), [])

        d6_groove = rules(data["trapped_groove"], "DFM-06", {"warning", "error"})
        self.assertGreaterEqual(len(d6_groove), 1, f"Expected DFM-06 trapped undercut warning: {data['trapped_groove']['checks']}")
        self.assertEqual(d6_groove[0]["evidence"]["undercut_kind"], "coaxial_internal_undercut")

        d6_tslot = rules(data["tslot_with_axis"], "DFM-06", {"warning", "error"})
        self.assertGreaterEqual(len(d6_tslot), 1, f"Expected DFM-06 access-axis occlusion warning: {data['tslot_with_axis']['checks']}")
        self.assertEqual(d6_tslot[0]["evidence"]["undercut_kind"], "access_axis_occlusion")

        d6_tslot_no_ax = rules(data["tslot_no_axis"], "DFM-06", {"warning", "error"})
        self.assertGreaterEqual(len(d6_tslot_no_ax), 1, f"Expected unverified undercut candidate warning: {data['tslot_no_axis']['checks']}")
        self.assertLess(data["tslot_no_axis"]["score"], 100)

        self.assertEqual(rules(data["open_slot"], "DFM-06", {"warning", "error"}), [])

        # 6) Unverified geometry must NEVER score 100
        for key, expected_reason in (
            ("clean_no_axis", "access_axis_unspecified"),
            ("bspline_loft", "excessive_freeform_surfaces"),
            ("multi_solid", "multiple_solids"),
        ):
            r = data[key]
            self.assertTrue(r["success"], f"{key} should return structured result")
            reasons = [u["reason"] for u in r.get("unverified_geometry", [])]
            self.assertIn(expected_reason, reasons, f"{key}: missing {expected_reason} in {r.get('unverified_geometry')}")
            self.assertLess(r["score"], 100, f"{key}: unverified geometry must not score 100")
            if expected_reason in ("excessive_freeform_surfaces", "multiple_solids"):
                self.assertEqual(r["overall_confidence"], "low")

        # 7) FCStd final target selection ignores intermediate raw box / cut tool
        fcstd = data["fcstd_final"]
        self.assertTrue(fcstd["success"])
        self.assertEqual(fcstd["model_summary"]["solid_count"], 1)
        d2_fcstd = rules(fcstd, "DFM-02", {"error"})
        self.assertGreaterEqual(len(d2_fcstd), 1, f"FCStd must inspect FinalPart cut hole (3.0mm wall): {fcstd['checks']}")
        self.assertAlmostEqual(d2_fcstd[0]["actual_value"], 3.0, delta=0.05)

        # 8) Invalid STEP inputs fail explicitly with INVALID_STEP_GEOMETRY
        for key in ("invalid_corrupt", "invalid_open", "invalid_missing"):
            inv = data[key]
            self.assertFalse(inv["success"])
            self.assertEqual(inv.get("code"), "INVALID_STEP_GEOMETRY")

    def test_python_dfm_checker_entrypoint_accepts_step_path_and_stdin_file(self):
        # Verify both CLI STEP path and stdin JSON {"file": ...} work via scripts/dfm_checker.py
        step_path = str(FIXTURES / "machined_hole_pattern.step")
        p1 = subprocess.run(
            [sys.executable, str(SCRIPTS / "dfm_checker.py"), step_path, "--process", "machining"],
            capture_output=True,
            text=True,
            cwd=str(ROOT),
            timeout=60,
            check=False,
        )
        j1 = json.loads(p1.stdout)
        self.assertTrue(j1["success"])
        self.assertEqual(j1["analysis_engine"], "brep_3d")

        p2 = subprocess.run(
            [sys.executable, str(SCRIPTS / "dfm_checker.py")],
            input=json.dumps({"file": step_path, "manufacturing": {"process": "machining"}}),
            capture_output=True,
            text=True,
            cwd=str(ROOT),
            timeout=60,
            check=False,
        )
        j2 = json.loads(p2.stdout)
        self.assertTrue(j2["success"])
        self.assertEqual(j2["analysis_engine"], "brep_3d")
        self.assertEqual(j1["score"], j2["score"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
