#!/usr/bin/env python3
"""A3 tests: multi-axis bolt patterns, central bore, part type, G1 fillets, chamfers, and hole-wall pairs."""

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
CONTROLLER_HOUSING_STEP = ROOT / "docs" / "examples" / "controller-housing-eol" / "cad" / "controller_housing_eol.step"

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
    """Execute a verification snippet inside FreeCADCmd and parse the final JSON payload."""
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
        if line.startswith(marker):
            return proc.returncode, json.loads(line[len(marker):]), proc.stderr
    raise AssertionError(
        f"No JSON marker in FreeCADCmd output (rc={proc.returncode})\n"
        f"STDOUT:\n{proc.stdout[-2500:]}\nSTDERR:\n{proc.stderr[-2500:]}"
    )


def _make_hole(idx, center, axis, radius=4.2, height=30.0, is_hole=True, radial_sense="internal"):
    return {
        "index": idx,
        "face_indices": [idx],
        "merged_face_count": 1,
        "radius": radius,
        "diameter": round(radius * 2.0, 3),
        "center": list(center),
        "axis": list(axis),
        "height": height,
        "angular_span_deg": 360.0,
        "is_full_cylinder": True,
        "is_partial": False,
        "radial_sense": radial_sense,
        "cylinder_kind": f"{radial_sense}_full",
        "classification_verified": True,
        "classification_confidence": "high",
        "is_hole": is_hole,
    }


class _DummyBBox:
    def __init__(self, xmin, xmax, ymin, ymax, zmin, zmax):
        self.XMin, self.XMax = xmin, xmax
        self.YMin, self.YMax = ymin, ymax
        self.ZMin, self.ZMax = zmin, zmax
        self.XLength = xmax - xmin
        self.YLength = ymax - ymin
        self.ZLength = zmax - zmin


class TestMultiAxisLogicPlainPython(unittest.TestCase):
    """Pure-Python unit tests for A3 bolt circle fitting, negative controls, central bore, and part type."""

    def test_side_x_axis_bolt_circle_canonical_axis_and_no_thread_claim(self):
        import step_feature_detector as sfd

        # 4x R4.2 holes on +X/-X mixed signs at X=105, center (105, 40, 30), PCD=44 (R_bc=22)
        holes = [
            _make_hole(1, (105.0, 62.0, 30.0), (1.0, 0.0, 0.0)),
            _make_hole(2, (105.0, 40.0, 52.0), (-1.0, 0.0, 0.0)),
            _make_hole(3, (105.0, 18.0, 30.0), (1.0, 0.0, 0.0)),
            _make_hole(4, (105.0, 40.0, 8.0), (-1.0, 0.0, 0.0)),
            # External boss on +Z must be ignored
            _make_hole(5, (60.0, 40.0, 67.5), (0.0, 0.0, 1.0), radius=4.2, is_hole=False, radial_sense="external"),
        ]
        bcs = sfd.detect_bolt_patterns(holes)
        self.assertEqual(len(bcs), 1)
        bc = bcs[0]
        self.assertEqual(bc["count"], 4)
        self.assertAlmostEqual(bc["pcd"], 44.0, delta=0.05)
        self.assertEqual(len(bc["center"]), 3)
        self.assertAlmostEqual(bc["center"][0], 105.0, delta=0.05)
        self.assertAlmostEqual(bc["center"][1], 40.0, delta=0.05)
        self.assertAlmostEqual(bc["center"][2], 30.0, delta=0.05)
        self.assertEqual(bc["axis"], [1.0, 0.0, 0.0])
        self.assertLess(bc["residual_max_mm"], 0.05)
        self.assertLess(bc["relative_deviation"], 0.05)
        # Never claim a thread standard from a plain cylinder
        serialized = json.dumps(bc).lower()
        self.assertNotIn("m8", serialized)
        self.assertNotIn("thread", serialized)

    def test_oblique_axis_and_coaxial_deduplication_and_plane_separation(self):
        import step_feature_detector as sfd

        inv_s3 = 1.0 / math.sqrt(3.0)
        axis = (inv_s3, inv_s3, inv_s3)
        e1, e2 = sfd._orthonormal_basis(axis)
        center_p1 = (10.0, 20.0, 30.0)
        center_p2 = (10.0 + 40.0 * inv_s3, 20.0 + 40.0 * inv_s3, 30.0 + 40.0 * inv_s3)
        holes = []
        idx = 1
        for base_c in (center_p1, center_p2):
            for deg in (0, 90, 180, 270):
                rad = math.radians(deg)
                r = 25.0
                pt = tuple(
                    base_c[k] + r * math.cos(rad) * e1[k] + r * math.sin(rad) * e2[k]
                    for k in range(3)
                )
                holes.append(_make_hole(idx, pt, axis, radius=3.5))
                idx += 1
        # Add coaxial duplicate on plane 1 (same axis, same 2D position, slightly offset along axis within tol)
        holes.append(_make_hole(99, (holes[0]["center"][0] + 0.1 * inv_s3,
                                     holes[0]["center"][1] + 0.1 * inv_s3,
                                     holes[0]["center"][2] + 0.1 * inv_s3), axis, radius=3.5))
        bcs = sfd.detect_bolt_patterns(holes)
        self.assertEqual(len(bcs), 2, f"Expected 2 separated axial planes, got {bcs}")
        for bc in bcs:
            self.assertEqual(bc["count"], 4)
            self.assertAlmostEqual(bc["pcd"], 50.0, delta=0.1)

    def test_negative_controls_irregular_three_holes_collinear_and_rectangular(self):
        import step_feature_detector as sfd

        # 1) 3 arbitrary irregular holes (gaps ~ 40, 110, 210 deg) - must NOT confirm bolt circle
        irregular_3 = [
            _make_hole(1, (20.0, 0.0, 10.0), (0.0, 0.0, 1.0)),
            _make_hole(2, (20.0 * math.cos(math.radians(40)), 20.0 * math.sin(math.radians(40)), 10.0), (0.0, 0.0, 1.0)),
            _make_hole(3, (20.0 * math.cos(math.radians(150)), 20.0 * math.sin(math.radians(150)), 10.0), (0.0, 0.0, 1.0)),
        ]
        self.assertEqual(sfd.detect_bolt_patterns(irregular_3), [])

        # 2) 3 holes in L-bracket right triangle (90-90-180) - must NOT confirm bolt circle
        l_bracket_3 = [
            _make_hole(1, (0.0, 0.0, 10.0), (0.0, 0.0, 1.0)),
            _make_hole(2, (40.0, 0.0, 10.0), (0.0, 0.0, 1.0)),
            _make_hole(3, (0.0, 40.0, 10.0), (0.0, 0.0, 1.0)),
        ]
        self.assertEqual(sfd.detect_bolt_patterns(l_bracket_3), [])

        # 3) 3 collinear holes - must NOT confirm bolt circle
        collinear_3 = [
            _make_hole(1, (10.0, 20.0, 10.0), (0.0, 0.0, 1.0)),
            _make_hole(2, (30.0, 20.0, 10.0), (0.0, 0.0, 1.0)),
            _make_hole(3, (50.0, 20.0, 10.0), (0.0, 0.0, 1.0)),
        ]
        self.assertEqual(sfd.detect_bolt_patterns(collinear_3), [])

        # 4) 4 rectangular mounting holes (132 x 86 mm, like controller housing) - must NOT confirm bolt circle
        rect_4 = [
            _make_hole(1, (20.0, 20.0, 10.0), (0.0, 0.0, 1.0), radius=3.0),
            _make_hole(2, (152.0, 20.0, 10.0), (0.0, 0.0, 1.0), radius=3.0),
            _make_hole(3, (20.0, 106.0, 10.0), (0.0, 0.0, 1.0), radius=3.0),
            _make_hole(4, (152.0, 106.0, 10.0), (0.0, 0.0, 1.0), radius=3.0),
        ]
        self.assertEqual(sfd.detect_bolt_patterns(rect_4), [])

        # 5) Genuine 3x120 equilateral bolt circle MUST be detected
        tri_regular = [
            _make_hole(i + 1, (20.0 * math.cos(math.radians(i * 120.0)),
                               20.0 * math.sin(math.radians(i * 120.0)), 10.0), (0.0, 0.0, 1.0))
            for i in range(3)
        ]
        bcs_tri = sfd.detect_bolt_patterns(tri_regular)
        self.assertEqual(len(bcs_tri), 1)
        self.assertEqual(bcs_tri[0]["count"], 3)
        self.assertAlmostEqual(bcs_tri[0]["pcd"], 40.0, delta=0.05)

    def test_no_patterns_across_solids_and_two_missing_slots(self):
        import step_feature_detector as sfd

        holes = []
        for i in range(12):
            if i in (0, 6):
                continue
            a = math.radians(30 * i)
            hole = _make_hole(i, (45 * math.cos(a), 45 * math.sin(a), 4), (0, 0, 1))
            holes.append(dict(hole, solid_index=0))
        patterns = sfd.detect_bolt_patterns(holes)
        self.assertEqual(len(patterns), 1)
        self.assertEqual(patterns[0]["count"], 10)
        self.assertAlmostEqual(patterns[0]["pcd"], 90)
        seats = [dict(h, index=h["index"] + 20, center=h["center"][:2] + [21],
                      radius=7, diameter=14, height=4) for h in holes]
        self.assertEqual(len(sfd.detect_bolt_patterns(holes + seats)), 1)
        # A separate plate on the same axis should keep its own pattern.
        remote = [dict(h, center=h["center"][:2] + [45]) for h in seats]
        self.assertEqual(len(sfd.detect_bolt_patterns(holes + remote)), 2)
        # Each hole belongs to a different part in an assembled stack.
        self.assertEqual(sfd.detect_bolt_patterns([dict(h, solid_index=i) for i, h in enumerate(holes)]), [])

    def test_subset_deduplication_and_noise_hole_rejection(self):
        import step_feature_detector as sfd

        # 4-bolt circle PCD=44 + 2 unrelated off-circle holes of same radius on same plane
        holes = [
            _make_hole(1, (22.0, 0.0, 10.0), (0.0, 0.0, 1.0)),
            _make_hole(2, (0.0, 22.0, 10.0), (0.0, 0.0, 1.0)),
            _make_hole(3, (-22.0, 0.0, 10.0), (0.0, 0.0, 1.0)),
            _make_hole(4, (0.0, -22.0, 10.0), (0.0, 0.0, 1.0)),
            _make_hole(5, (65.0, 17.0, 10.0), (0.0, 0.0, 1.0)),
            _make_hole(6, (-48.0, 39.0, 10.0), (0.0, 0.0, 1.0)),
        ]
        bcs = sfd.detect_bolt_patterns(holes)
        self.assertEqual(len(bcs), 1, f"Expected single 4-bolt circle without subsets: {bcs}")
        self.assertEqual(bcs[0]["count"], 4)
        self.assertAlmostEqual(bcs[0]["pcd"], 44.0, delta=0.05)
        self.assertEqual(sorted(bcs[0]["hole_indices"]), [1, 2, 3, 4])

        # 6-bolt circle must emit 1 pattern (count=6), never duplicate 3-hole subsets
        holes_6 = [
            _make_hole(i + 1, (30.0 * math.cos(math.radians(i * 60.0)),
                               30.0 * math.sin(math.radians(i * 60.0)), 10.0), (0.0, 0.0, 1.0))
            for i in range(6)
        ]
        bcs_6 = sfd.detect_bolt_patterns(holes_6)
        self.assertEqual(len(bcs_6), 1)
        self.assertEqual(bcs_6[0]["count"], 6)
        self.assertAlmostEqual(bcs_6[0]["pcd"], 60.0, delta=0.05)

    def test_central_bore_3d_distance_and_part_type_shaft_vs_flat(self):
        import step_feature_detector as sfd

        # Side +X bore coaxial with +X bolt circle, while +Z R20 is an external boss
        bore = _make_hole(10, (60.0, 40.0, 30.0), (1.0, 0.0, 0.0), radius=14.0, height=120.0)
        boss = _make_hole(11, (60.0, 40.0, 67.5), (0.0, 0.0, 1.0), radius=20.0, height=15.0,
                          is_hole=False, radial_sense="external")
        bolt_holes = [
            _make_hole(1, (105.0, 62.0, 30.0), (1.0, 0.0, 0.0)),
            _make_hole(2, (105.0, 40.0, 52.0), (1.0, 0.0, 0.0)),
            _make_hole(3, (105.0, 18.0, 30.0), (1.0, 0.0, 0.0)),
            _make_hole(4, (105.0, 40.0, 8.0), (1.0, 0.0, 0.0)),
        ]
        cyls = [bore, boss] + bolt_holes
        bcs = sfd.detect_bolt_patterns(cyls)
        bbox = _DummyBBox(0.0, 120.0, 0.0, 80.0, 0.0, 75.0)
        cb = sfd.find_central_bore(cyls, bbox, bolt_circles=bcs)
        self.assertIsNotNone(cb)
        self.assertEqual(cb["index"], 10)
        self.assertTrue(cb["is_hole"])
        self.assertLess(cb["center_distance_3d_mm"], 0.05)
        self.assertGreater(cb["axis_alignment"], 0.999)

        # Flat wide block (172x126x50, no external cylinders) must NOT be shaft
        flat_bbox = _DummyBBox(0.0, 172.0, 0.0, 126.0, 0.0, 50.0)
        pt_flat = sfd.estimate_part_type(flat_bbox, None, [], [])
        self.assertIn(pt_flat, ("housing", "block"))
        self.assertNotEqual(pt_flat, "shaft")

        # Long external cylinder (D=24, L=100, L/D=4.17) MUST be shaft
        shaft_cyl = _make_hole(1, (0.0, 0.0, 50.0), (0.0, 0.0, 1.0), radius=12.0, height=100.0,
                               is_hole=False, radial_sense="external")
        shaft_bbox = _DummyBBox(-12.0, 12.0, -12.0, 12.0, 0.0, 100.0)
        self.assertEqual(sfd.estimate_part_type(shaft_bbox, None, [], [shaft_cyl]), "shaft")

        # Short flat disc (D=100, L=15, L/D=0.15) must NOT be shaft
        disc_cyl = _make_hole(1, (0.0, 0.0, 7.5), (0.0, 0.0, 1.0), radius=50.0, height=15.0,
                              is_hole=False, radial_sense="external")
        disc_bbox = _DummyBBox(-50.0, 50.0, -50.0, 50.0, 0.0, 15.0)
        self.assertNotEqual(sfd.estimate_part_type(disc_bbox, None, [], [disc_cyl]), "shaft")


@unittest.skipUnless(FREECAD_BIN, "FreeCADCmd binary not available")
class TestMultiAxisFeaturesRuntime(unittest.TestCase):
    """Real FreeCAD B-Rep verification for A3 multi-axis patterns, fillets, chamfers, wall pairs, and invariance."""

    def test_assembly_retains_local_circles_and_separate_coaxial_axes(self):
        code = f"""
import json, math, os, sys, tempfile, FreeCAD, Part
sys.path.insert(0, {str(SCRIPTS)!r})
import step_feature_detector as sfd
import step_diff

plate = Part.makeBox(90, 90, 10)
for i in range(3):
    a = 2 * math.pi * i / 3
    pt = FreeCAD.Vector(45 + 20 * math.cos(a), 45 + 20 * math.sin(a), -1)
    plate = plate.cut(Part.makeCylinder(3, 12, pt))
other = plate.copy()
other.translate(FreeCAD.Vector(0, 0, 25))
with tempfile.TemporaryDirectory() as td:
    path = os.path.join(td, "stack.step")
    Part.makeCompound([plate, other]).exportStep(path)
    shape = Part.read(path)
    info = sfd.analyze_shape(shape, path)
    features = info["features"]
    holes = [c for c in features["cylinders"] if c["is_hole"]]
    units = step_diff._build_coaxial_feature_units(holes, shape.Faces, "hole_axis")
    output = [info["body_count"], len(units), features["bolt_circles"],
              sorted((bc["solid_index"], bc["count"], bc["pcd"]) for bc in features["component_bolt_circles"])]
    print("__JSON_RESULT__:" + json.dumps(output))
"""
        _, output, _ = _run_freecad_python(code)
        self.assertEqual(output[:3], [2, 6, []])
        self.assertEqual([c[:2] for c in output[3]], [[0, 3], [1, 3]])
        for _, _, pcd in output[3]:
            # The exported centers and the fitted diameter each use 0.001 mm resolution.
            self.assertAlmostEqual(pcd, 40.0, delta=0.002)

    def test_multiaxis_regression_solid_and_rigid_transform_invariance(self):
        code = f"""
import json, math, os, shutil, sys, tempfile
import FreeCAD, Part
from FreeCAD import Vector
sys.path.insert(0, {str(SCRIPTS)!r})
import step_feature_detector as sfd

def build_multiaxis_solid():
    box = Part.makeBox(120, 80, 60)
    vert_edges = [
        e for e in box.Edges
        if abs(e.Vertexes[0].Point.x - e.Vertexes[1].Point.x) < 1e-4
        and abs(e.Vertexes[0].Point.y - e.Vertexes[1].Point.y) < 1e-4
    ]
    body = box.makeFillet(6.0, vert_edges)
    top_edges = [
        e for e in body.Edges
        if abs(e.BoundBox.ZMin - 60.0) < 1e-4 and abs(e.BoundBox.ZMax - 60.0) < 1e-4
    ]
    body = body.makeChamfer(2.0, top_edges)
    # +Z R20 external boss
    body = body.fuse(Part.makeCylinder(20.0, 15.0, Vector(60, 40, 60), Vector(0, 0, 1)))
    # +X R14 central through-bore
    body = body.cut(Part.makeCylinder(14.0, 130.0, Vector(-5, 40, 30), Vector(1, 0, 0)))
    # +X side 4x M8 clearance (R=4.2) on PCD=44
    for deg in (0, 90, 180, 270):
        rad = math.radians(deg)
        y = 40.0 + 22.0 * math.cos(rad)
        z = 30.0 + 22.0 * math.sin(rad)
        body = body.cut(Part.makeCylinder(4.2, 35.0, Vector(90, y, z), Vector(1, 0, 0)))
    # Z-axis hole R=5 leaving exact 3.0mm wall to Y=0 face (center y=8 -> 8-5=3)
    body = body.cut(Part.makeCylinder(5.0, 70.0, Vector(20, 8, -5), Vector(0, 0, 1)))
    return body

def summarize(res):
    feat = res["features"]
    return {{
        "success": res["success"],
        "part_type": res["part_type"],
        "bolt_circles": feat.get("bolt_circles", []),
        "central_bore": feat.get("central_bore"),
        "cylinders": feat.get("cylinders", []),
        "fillets": feat.get("fillets", []),
        "chamfers": feat.get("chamfers", []),
        "hole_wall_pairs": feat.get("hole_wall_pairs", []),
    }}

with tempfile.TemporaryDirectory() as td:
    base = build_multiaxis_solid()
    variants = {{}}

    p_orig = os.path.join(td, "multiaxis_orig.step")
    base.exportStep(p_orig)
    variants["orig"] = {{"res": summarize(sfd.analyze_step(p_orig)), "xform": "identity"}}

    # Renamed copy
    p_ren = os.path.join(td, "opaque_renamed_part_999.step")
    shutil.copyfile(p_orig, p_ren)
    variants["renamed"] = {{"res": summarize(sfd.analyze_step(p_ren)), "xform": "identity"}}

    # Pure translation
    t_vec = Vector(125.0, -83.5, 41.25)
    s_tr = base.copy()
    s_tr.translate(t_vec)
    p_tr = os.path.join(td, "translated.step")
    s_tr.exportStep(p_tr)
    variants["translated"] = {{
        "res": summarize(sfd.analyze_step(p_tr)),
        "expected_bc_center": [105.0 + t_vec.x, 40.0 + t_vec.y, 30.0 + t_vec.z],
        "expected_bc_axis": [1.0, 0.0, 0.0],
        "expected_bore_center": [60.0 + t_vec.x, 40.0 + t_vec.y, 30.0 + t_vec.z],
    }}

    # X / Y / Z 90-deg rotations + non-orthogonal 3D rotation with translation
    rot_specs = [
        ("rot_x_90", Vector(1, 0, 0), 90.0, Vector(0, 0, 0)),
        ("rot_y_90", Vector(0, 1, 0), 90.0, Vector(0, 0, 0)),
        ("rot_z_90", Vector(0, 0, 1), 90.0, Vector(0, 0, 0)),
        ("rot_oblique", Vector(1, 2, 3), 53.0, Vector(140.0, -75.0, 62.5)),
    ]
    for name, rot_ax, rot_deg, tr in rot_specs:
        pl = FreeCAD.Placement(tr, FreeCAD.Rotation(rot_ax, rot_deg))
        s_v = base.copy()
        s_v.transformShape(pl.toMatrix())
        p_v = os.path.join(td, f"{{name}}.step")
        s_v.exportStep(p_v)
        exp_bc_c = pl.multVec(Vector(105.0, 40.0, 30.0))
        exp_bore_c = pl.multVec(Vector(60.0, 40.0, 30.0))
        exp_ax = pl.Rotation.multVec(Vector(1.0, 0.0, 0.0))
        exp_ax_canon = sfd._canonicalize_axis((exp_ax.x, exp_ax.y, exp_ax.z))
        variants[name] = {{
            "res": summarize(sfd.analyze_step(p_v)),
            "expected_bc_center": [exp_bc_c.x, exp_bc_c.y, exp_bc_c.z],
            "expected_bc_axis": list(exp_ax_canon),
            "expected_bore_center": [exp_bore_c.x, exp_bore_c.y, exp_bore_c.z],
        }}

print("__JSON_RESULT__:" + json.dumps(variants))
"""
        rc, data, _ = _run_freecad_python(code)
        self.assertEqual(rc, 0)

        for name, entry in data.items():
            res = entry["res"]
            self.assertTrue(res["success"], f"{name} failed")

            # 1) +X 4x R4.2 bolt circle PCD=44
            bcs = res["bolt_circles"]
            self.assertEqual(len(bcs), 1, f"{name}: expected 1 bolt circle, got {len(bcs)}: {bcs}")
            bc = bcs[0]
            self.assertEqual(bc["count"], 4, f"{name}: wrong bolt count")
            self.assertAlmostEqual(bc["pcd"], 44.0, delta=0.15, msg=f"{name}: wrong PCD")
            self.assertAlmostEqual(bc["hole_diameter"], 8.4, delta=0.1, msg=f"{name}: wrong hole dia")
            self.assertLess(bc["relative_deviation"], 0.05)
            # Never claim thread spec from plain cylinder
            self.assertNotIn("m8", json.dumps(bc).lower())
            self.assertNotIn("thread", json.dumps(bc).lower())

            if name in ("orig", "renamed"):
                self.assertEqual(bc["axis"], [1.0, 0.0, 0.0])
            else:
                exp_c = entry["expected_bc_center"]
                exp_ax = entry["expected_bc_axis"]
                dist_c = math.sqrt(sum((bc["center"][k] - exp_c[k]) ** 2 for k in range(3)))
                self.assertLess(dist_c, 0.15, f"{name}: BC center mismatch {bc['center']} vs {exp_c}")
                dot_ax = sum(bc["axis"][k] * exp_ax[k] for k in range(3))
                self.assertGreater(dot_ax, 0.999, f"{name}: canonical BC axis mismatch {bc['axis']} vs {exp_ax}")

            # 2) +X R14 central bore (is_hole=True) & +Z R20 boss (is_hole=False)
            cb = res["central_bore"]
            self.assertIsNotNone(cb, f"{name}: central_bore missing")
            self.assertTrue(cb["is_hole"], f"{name}: central_bore must be internal hole")
            self.assertAlmostEqual(cb["radius"], 14.0, delta=0.05)
            self.assertAlmostEqual(cb["height"], 120.0, delta=0.2)
            if name not in ("orig", "renamed"):
                exp_bore_c = entry["expected_bore_center"]
                dist_b = math.sqrt(sum((cb["center"][k] - exp_bore_c[k]) ** 2 for k in range(3)))
                self.assertLess(dist_b, 0.15, f"{name}: bore center mismatch")

            bosses = [c for c in res["cylinders"] if abs(c["radius"] - 20.0) < 0.1]
            self.assertEqual(len(bosses), 1, f"{name}: expected R20 boss")
            self.assertFalse(bosses[0]["is_hole"], f"{name}: R20 boss must have is_hole=False")
            self.assertEqual(bosses[0]["radial_sense"], "external")

            # 3) R6 fillets = 4 (no holes/bores mixed in)
            fillets = res["fillets"]
            self.assertEqual(len(fillets), 4, f"{name}: expected 4 R6 fillets, got {len(fillets)}: {fillets}")
            hole_face_ids = {
                fid for c in res["cylinders"] if c["is_hole"] for fid in c.get("face_indices", [c["index"]])
            }
            for fil in fillets:
                self.assertAlmostEqual(fil["radius"], 6.0, delta=0.05)
                self.assertLessEqual(fil["angular_span_deg"], 200.0)
                self.assertLessEqual(fil["max_g1_angle_deg"], 10.0)
                self.assertNotIn(fil["index"], hole_face_ids, f"{name}: hole face mixed into fillets")

            # 4) C2 chamfers = 8 (4 Plane + 4 Cone), leg_size ~ 2.0 != bevel_width ~ 2.828
            chamfers = res["chamfers"]
            self.assertEqual(len(chamfers), 8, f"{name}: expected 8 C2 chamfers, got {len(chamfers)}: {chamfers}")
            plane_ch = [c for c in chamfers if c["surface_type"] == "Plane"]
            cone_ch = [c for c in chamfers if c["surface_type"] == "Cone"]
            self.assertEqual(len(plane_ch), 4, f"{name}: expected 4 Plane chamfers")
            self.assertEqual(len(cone_ch), 4, f"{name}: expected 4 Cone chamfers")
            for ch in chamfers:
                self.assertAlmostEqual(ch["bevel_width_mm"], 2.0 * math.sqrt(2.0), delta=0.08)
                self.assertAlmostEqual(ch["leg_size_mm"], 2.0, delta=0.08)
                self.assertAlmostEqual(ch["angle_deg"], 45.0, delta=1.0)
                self.assertGreater(ch["bevel_width_mm"], ch["leg_size_mm"] + 0.5)

            # 5) Z-hole (D=10) leaving 3.0mm wall identified for A4 handoff
            z_hole_pairs = [
                p for p in res["hole_wall_pairs"]
                if abs(p["hole_diameter_mm"] - 10.0) < 0.1 and p["wall_kind"] == "outer_wall"
            ]
            self.assertGreaterEqual(len(z_hole_pairs), 1, f"{name}: missing Z-hole outer wall pair: {res['hole_wall_pairs']}")
            self.assertAlmostEqual(z_hole_pairs[0]["distance_mm"], 3.0, delta=0.08)
            self.assertTrue(z_hole_pairs[0]["material_verified"])

    def test_negative_controls_toroid_fillets_asymmetric_chamfer_and_part_types(self):
        code = f"""
import json, math, os, sys, tempfile
import FreeCAD, Part
from FreeCAD import Vector
sys.path.insert(0, {str(SCRIPTS)!r})
import step_feature_detector as sfd

out = {{}}
with tempfile.TemporaryDirectory() as td:
    # 1) Controller housing EOL (upright + rotated 41 deg) -> housing/block, NOT shaft, 0 bolt circles, 0 fillets
    ctrl_path = {str(CONTROLLER_HOUSING_STEP)!r}
    r_ctrl_up = sfd.analyze_step(ctrl_path)
    ctrl_rot = Part.read(ctrl_path)
    ctrl_rot.rotate(Vector(0, 0, 0), Vector(1, 1, 1), 41.0)
    ctrl_rot.translate(Vector(-50, 80, 25))
    p_ctrl_rot = os.path.join(td, "ctrl_rot.step")
    ctrl_rot.exportStep(p_ctrl_rot)
    r_ctrl_rot = sfd.analyze_step(p_ctrl_rot)
    out["ctrl_up"] = {{
        "part_type": r_ctrl_up["part_type"],
        "bolt_circles": len(r_ctrl_up["features"]["bolt_circles"]),
        "fillets": len(r_ctrl_up["features"]["fillets"]),
        "chamfers": len(r_ctrl_up["features"]["chamfers"]),
    }}
    out["ctrl_rot"] = {{
        "part_type": r_ctrl_rot["part_type"],
        "bolt_circles": len(r_ctrl_rot["features"]["bolt_circles"]),
        "fillets": len(r_ctrl_rot["features"]["fillets"]),
        "chamfers": len(r_ctrl_rot["features"]["chamfers"]),
    }}

    # 2) Flat cylindrical disc (D=100, L=15) vs long stepped shaft (D=24, L=100, upright & rotated 47 deg)
    disc = Part.makeCylinder(50.0, 15.0)
    p_disc = os.path.join(td, "flat_disc.step")
    disc.exportStep(p_disc)
    out["flat_disc_type"] = sfd.analyze_step(p_disc)["part_type"]

    shaft = Part.makeCylinder(12.0, 60.0, Vector(0, 0, 0), Vector(0, 0, 1)).fuse(
        Part.makeCylinder(9.0, 40.0, Vector(0, 0, 60), Vector(0, 0, 1))
    )
    p_shaft = os.path.join(td, "stepped_shaft.step")
    shaft.exportStep(p_shaft)
    out["shaft_up_type"] = sfd.analyze_step(p_shaft)["part_type"]

    shaft_rot = shaft.copy()
    shaft_rot.rotate(Vector(0, 0, 0), Vector(1, 2, 0), 47.0)
    shaft_rot.translate(Vector(30, -20, 15))
    p_shaft_rot = os.path.join(td, "stepped_shaft_rot.step")
    shaft_rot.exportStep(p_shaft_rot)
    out["shaft_rot_type"] = sfd.analyze_step(p_shaft_rot)["part_type"]

    # 3) Negative control STEP: 3 irregular holes on plate
    plate_irr = Part.makeBox(120, 100, 15)
    for x, y in ((20, 20), (85, 30), (45, 75)):
        plate_irr = plate_irr.cut(Part.makeCylinder(4.0, 25.0, Vector(x, y, -5), Vector(0, 0, 1)))
    p_irr = os.path.join(td, "irregular_3.step")
    plate_irr.exportStep(p_irr)
    out["irregular_3_bc"] = len(sfd.analyze_step(p_irr)["features"]["bolt_circles"])

    # 4) Negative control STEP: 4-bolt circle PCD=44 + 2 unrelated extra holes -> single 4-bolt circle only
    plate_noise = Part.makeBox(160, 140, 15)
    for deg in (0, 90, 180, 270):
        rad = math.radians(deg)
        plate_noise = plate_noise.cut(
            Part.makeCylinder(4.2, 25.0, Vector(70 + 22 * math.cos(rad), 70 + 22 * math.sin(rad), -5), Vector(0, 0, 1))
        )
    for x, y in ((135, 30), (140, 110)):
        plate_noise = plate_noise.cut(Part.makeCylinder(4.2, 25.0, Vector(x, y, -5), Vector(0, 0, 1)))
    p_noise = os.path.join(td, "bc_plus_noise.step")
    plate_noise.exportStep(p_noise)
    r_noise = sfd.analyze_step(p_noise)
    out["noise_bc"] = [
        {{"count": bc["count"], "pcd": bc["pcd"]}} for bc in r_noise["features"]["bolt_circles"]
    ]

    # 5) Split 3-face full bore must NOT be detected as fillets
    bore = Part.makeCylinder(7.0, 35.0, Vector(40, 30, -5), Vector(0, 0, 1))
    split_solid = Part.makeBox(40, 60, 25, Vector(0, 0, 0)).cut(bore).fuse(
        Part.makeBox(40, 60, 25, Vector(40, 0, 0)).cut(bore)
    )
    p_split = os.path.join(td, "split_3face_bore.step")
    split_solid.exportStep(p_split)
    out["split_bore_fillets"] = len(sfd.analyze_step(p_split)["features"]["fillets"])

    # 6) Toroid G1 neck fillet vs non-tangent embedded torus ring
    box_t = Part.makeBox(80, 80, 20)
    boss_t = Part.makeCylinder(15.0, 20.0, Vector(40, 40, 20), Vector(0, 0, 1))
    fused_t = box_t.fuse(boss_t)
    neck = [e for e in fused_t.Edges if abs(e.BoundBox.ZMin - 20.0) < 1e-3 and abs(e.BoundBox.ZMax - 20.0) < 1e-3 and hasattr(e.Curve, "Radius")]
    tor_fillet_solid = fused_t.makeFillet(3.0, neck)
    p_tf = os.path.join(td, "toroid_fillet.step")
    tor_fillet_solid.exportStep(p_tf)
    out["toroid_fillets"] = sfd.analyze_step(p_tf)["features"]["fillets"]

    tor_ring_solid = Part.makeBox(80, 80, 20).fuse(Part.makeTorus(10.0, 3.0, Vector(40, 40, 20)))
    p_tr = os.path.join(td, "toroid_ring.step")
    tor_ring_solid.exportStep(p_tr)
    out["toroid_ring_fillets"] = sfd.analyze_step(p_tr)["features"]["fillets"]

    # 7) Asymmetric chamfer (3.0 x 1.5 mm -> angles 26.57 / 63.43 deg, bevel width = 3.354 mm)
    ch_box = Part.makeBox(60, 60, 40)
    one_top = [e for e in ch_box.Edges if abs(e.BoundBox.ZMin - 40.0) < 1e-4 and abs(e.BoundBox.ZMax - 40.0) < 1e-4 and abs(e.BoundBox.YMin) < 1e-4 and abs(e.BoundBox.YMax) < 1e-4]
    asym = ch_box.makeChamfer(3.0, 1.5, one_top)
    p_asym = os.path.join(td, "asym_chamfer.step")
    asym.exportStep(p_asym)
    out["asym_chamfers"] = sfd.analyze_step(p_asym)["features"]["chamfers"]

    # 8) Existing fixture machined_hole_pattern.step -> flange, 1 BC (count=4, PCD=60), central bore
    r_mhp = sfd.analyze_step({str(FIXTURES / 'machined_hole_pattern.step')!r})
    out["mhp"] = {{
        "part_type": r_mhp["part_type"],
        "bc_count": len(r_mhp["features"]["bolt_circles"]),
        "bc": r_mhp["features"]["bolt_circles"],
        "central_bore": r_mhp["features"]["central_bore"],
    }}

print("__JSON_RESULT__:" + json.dumps(out))
"""
        rc, data, _ = _run_freecad_python(code)
        self.assertEqual(rc, 0)

        for key in ("ctrl_up", "ctrl_rot"):
            self.assertIn(data[key]["part_type"], ("housing", "block"), f"{key}: {data[key]}")
            self.assertNotEqual(data[key]["part_type"], "shaft")
            self.assertEqual(data[key]["bolt_circles"], 0, f"{key}: rectangular mounting holes are not a bolt circle")
            self.assertEqual(data[key]["fillets"], 0, f"{key}: holes must not be classified as fillets")

        self.assertNotEqual(data["flat_disc_type"], "shaft")
        self.assertEqual(data["shaft_up_type"], "shaft")
        self.assertEqual(data["shaft_rot_type"], "shaft")
        self.assertEqual(data["irregular_3_bc"], 0)
        self.assertEqual(len(data["noise_bc"]), 1)
        self.assertEqual(data["noise_bc"][0]["count"], 4)
        self.assertAlmostEqual(data["noise_bc"][0]["pcd"], 44.0, delta=0.15)
        self.assertEqual(data["split_bore_fillets"], 0)

        tor_fils = [f for f in data["toroid_fillets"] if f.get("surface_type") == "Toroid"]
        self.assertEqual(len(tor_fils), 1, f"Expected 1 Toroid G1 neck fillet: {data['toroid_fillets']}")
        self.assertAlmostEqual(tor_fils[0]["radius"], 3.0, delta=0.05)
        self.assertLessEqual(tor_fils[0]["angular_span_deg"], 200.0)
        self.assertLessEqual(tor_fils[0]["max_g1_angle_deg"], 10.0)
        self.assertEqual(data["toroid_ring_fillets"], [])

        asym_chs = data["asym_chamfers"]
        self.assertEqual(len(asym_chs), 1, f"Expected 1 asymmetric chamfer: {asym_chs}")
        self.assertAlmostEqual(asym_chs[0]["bevel_width_mm"], math.sqrt(3.0 ** 2 + 1.5 ** 2), delta=0.08)
        legs_sorted = sorted(asym_chs[0]["leg_sizes_mm"])
        self.assertAlmostEqual(legs_sorted[0], 1.5, delta=0.08)
        self.assertAlmostEqual(legs_sorted[1], 3.0, delta=0.08)
        self.assertTrue(20.0 <= asym_chs[0]["angle_deg"] <= 70.0)

        mhp = data["mhp"]
        self.assertEqual(mhp["part_type"], "flange")
        self.assertEqual(mhp["bc_count"], 1)
        self.assertEqual(mhp["bc"][0]["count"], 4)
        self.assertAlmostEqual(mhp["bc"][0]["pcd"], 60.0, delta=0.15)
        self.assertIsNotNone(mhp["central_bore"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
