#!/usr/bin/env python3
"""Standalone 3D B-Rep STEP-to-STEP Revision Diff Engine (A5).

Compares two STEP (.step/.stp) files directly from 3D B-Rep geometry without
relying on TOML recipes, drawing metadata, filenames, author/timestamp headers,
or STEP entity IDs.

Input (JSON via stdin, or CLI arguments):
  {
    "baseline_file": "/path/to/rev_a.step",
    "candidate_file": "/path/to/rev_b.step"
  }
"""

import json
import math
import os
import re
import subprocess
import sys
import traceback

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from _bootstrap import init_freecad, read_input, respond_error
from step_feature_detector import (
    FREECAD_RUNTIME_UNAVAILABLE,
    INVALID_STEP_GEOMETRY,
    _angle_between_unit_vectors_deg,
    _build_face_edge_adjacency,
    _canonicalize_axis,
    _error_result,
    _normalize_vec,
    _point_to_line_distance_3d,
    _project_face_axial_range,
    _shape_principal_axes_and_extents,
    _vec_add,
    _vec_dot,
    _vec_norm,
    _vec_scale,
    _vec_sub,
    _vec_tuple,
    detect_bolt_patterns,
    detect_fillets_chamfers,
    extract_cylinders_from_step,
    summarize_surface_types,
    validate_step_shape,
)


SUPPORTED_STEP_EXTENSIONS = (".step", ".stp")

# Pre-defined geometric comparison tolerances (mm / deg)
COAXIAL_ANGLE_TOL_DEG = 2.0
COAXIAL_DIST_TOL_MM = 0.25
POSITION_CHANGE_TOL_MM = 0.05
AXIS_ANGLE_CHANGE_TOL_DEG = 0.5
DIAMETER_CHANGE_TOL_MM = 0.05
DEPTH_CHANGE_TOL_MM = 0.05
CENTER_DISTANCE_TOL_MM = 0.05
BOLT_PCD_CHANGE_TOL_MM = 0.1
BOLT_CENTER_CHANGE_TOL_MM = 0.1
FRAME_SHIFT_AMBIGUOUS_MM = 1.0
FRAME_SIZE_SIMILAR_TOL_MM = 0.5
FRAME_ROT_AMBIGUOUS_DEG = 2.0
BBOX_SIZE_CHANGE_TOL_MM = 0.1
RESIDUAL_VOL_MIN_MM3 = 1.0
RESIDUAL_VOL_REL_TOL = 1e-4

HOLE_MATCH_UNMATCHED_COST = 4.0
BOSS_MATCH_UNMATCHED_COST = 4.0
SEGMENT_MATCH_UNMATCHED_COST = 3.0
PATTERN_MATCH_UNMATCHED_COST = 4.0


def _resolve_freecad_cli_binary():
    """Find an executable FreeCADCmd binary for plain-Python subprocess delegation."""
    disable_defaults = os.environ.get("FCAD_DISABLE_DEFAULT_FREECAD_PATHS") == "1"
    for env_key in ("FREECAD_BIN", "FREECAD_CMD"):
        candidate = os.environ.get(env_key)
        if candidate:
            if os.access(candidate, os.X_OK):
                return candidate
            if disable_defaults:
                return None
    if disable_defaults:
        return None
    default_mac = "/Applications/FreeCAD.app/Contents/Resources/bin/freecadcmd"
    if os.access(default_mac, os.X_OK):
        return default_mac
    return None


def _extract_json_from_stdout(text):
    for start, ch in enumerate(text):
        if ch != "{":
            continue
        depth = 0
        in_str = False
        esc = False
        for i in range(start, len(text)):
            c = text[i]
            if in_str:
                if esc:
                    esc = False
                elif c == "\\":
                    esc = True
                elif c == '"':
                    in_str = False
                continue
            if c == '"':
                in_str = True
                continue
            if c == "{":
                depth += 1
            elif c == "}":
                depth -= 1
                if depth == 0:
                    try:
                        return json.loads(text[start : i + 1])
                    except Exception:
                        break
    return None


def _delegate_to_freecad_subprocess(payload):
    fc_bin = _resolve_freecad_cli_binary()
    if not fc_bin:
        return _error_result(
            FREECAD_RUNTIME_UNAVAILABLE,
            "FreeCAD runtime is unavailable for 3D STEP revision diff.",
            "Neither in-process FreeCAD Python bindings nor an executable FreeCADCmd binary was found.",
        )
    try:
        proc = subprocess.run(
            [fc_bin, os.path.abspath(__file__)],
            input=json.dumps(payload),
            capture_output=True,
            text=True,
            timeout=180,
            check=False,
        )
    except Exception as exc:
        return _error_result(
            FREECAD_RUNTIME_UNAVAILABLE,
            f"Failed to invoke FreeCADCmd ({fc_bin}): {exc}",
            str(exc),
        )
    parsed = _extract_json_from_stdout(proc.stdout or "")
    if isinstance(parsed, dict):
        return parsed
    return _error_result(
        FREECAD_RUNTIME_UNAVAILABLE if proc.returncode != 0 else INVALID_STEP_GEOMETRY,
        f"FreeCADCmd did not return JSON output (exit code {proc.returncode}).",
        (proc.stderr or proc.stdout or "")[-2000:],
    )


def _hungarian_square_min(matrix):
    """Exact O(n^3) Kuhn-Munkres (Hungarian) algorithm for a square cost matrix.

    Returns list `col_for_row` of length n assigning row i -> col_for_row[i].
    """
    n = len(matrix)
    if n == 0:
        return []
    u = [0.0] * (n + 1)
    v = [0.0] * (n + 1)
    p = [0] * (n + 1)
    way = [0] * (n + 1)

    for i in range(1, n + 1):
        p[0] = i
        j0 = 0
        minv = [float("inf")] * (n + 1)
        used = [False] * (n + 1)
        while True:
            used[j0] = True
            i0 = p[j0]
            delta = float("inf")
            j1 = 0
            row_i0 = matrix[i0 - 1]
            for j in range(1, n + 1):
                if not used[j]:
                    cur = row_i0[j - 1] - u[i0] - v[j]
                    if cur < minv[j]:
                        minv[j] = cur
                        way[j] = j0
                    if minv[j] < delta:
                        delta = minv[j]
                        j1 = j
            for j in range(0, n + 1):
                if used[j]:
                    u[p[j]] += delta
                    v[j] -= delta
                else:
                    minv[j] -= delta
            j0 = j1
            if p[j0] == 0:
                break
        while True:
            j1 = way[j0]
            p[j0] = p[j1]
            j0 = j1
            if j0 == 0:
                break

    col_for_row = [-1] * n
    for j in range(1, n + 1):
        if p[j] > 0:
            col_for_row[p[j] - 1] = j - 1
    return col_for_row


def _solve_linear_assignment_with_unmatched(cost_matrix, unmatched_cost):
    """Globally optimal 1-to-1 bipartite matching allowing unmatched rows/columns.

    Each matched pair (i, j) pays cost_matrix[i][j]. Leaving row i unmatched
    costs unmatched_cost/2 and leaving column j unmatched costs unmatched_cost/2,
    so a pair (i, j) is only matched when it reduces total cost relative to
    leaving both unmatched (i.e. cost_matrix[i][j] < unmatched_cost on its own,
    or globally optimal across competing candidates).

    Returns (matches, unmatched_rows, unmatched_cols).
    """
    m = len(cost_matrix)
    n = len(cost_matrix[0]) if m > 0 else 0
    if m == 0 or n == 0:
        return [], list(range(m)), list(range(n))

    half_u = float(unmatched_cost) * 0.5
    max_real = max(
        (float(val) for row in cost_matrix for val in row if math.isfinite(val)),
        default=0.0,
    )
    big_m = max(1e6, max_real + float(unmatched_cost) * (m + n + 4) + 1000.0)

    dim = m + n
    padded = [[big_m] * dim for _ in range(dim)]

    # Top-left M x N: real pair costs
    for i in range(m):
        for j in range(n):
            val = float(cost_matrix[i][j])
            padded[i][j] = val if math.isfinite(val) and val < big_m else big_m

    # Top-right M x M: real row i -> its unmatched dummy col (N + i)
    for i in range(m):
        padded[i][n + i] = half_u

    # Bottom-left N x N: dummy row (M + j) -> real col j (col j unmatched)
    for j in range(n):
        padded[m + j][j] = half_u

    # Bottom-right N x M: dummy row -> dummy col at zero cost
    for j in range(n):
        for i in range(m):
            padded[m + j][n + i] = 0.0

    col_for_row = _hungarian_square_min(padded)
    matches = []
    matched_cols = set()
    unmatched_rows = []
    for i in range(m):
        j = col_for_row[i]
        if 0 <= j < n and padded[i][j] < big_m * 0.5:
            matches.append((i, j))
            matched_cols.add(j)
        else:
            unmatched_rows.append(i)
    unmatched_cols = [j for j in range(n) if j not in matched_cols]
    return matches, unmatched_rows, unmatched_cols


def _detect_step_length_unit(filepath):
    """Parse STEP length unit declarations from file text (never uses filename/header metadata)."""
    try:
        with open(filepath, "r", encoding="utf-8", errors="ignore") as fh:
            text = fh.read(2 * 1024 * 1024)
    except Exception:
        return "unknown"

    upper = text.upper()
    if re.search(r"CONVERSION_BASED_UNIT\s*\(\s*'INCH'", upper):
        return "in"
    if re.search(r"CONVERSION_BASED_UNIT\s*\(\s*'FOOT'", upper):
        return "ft"
    si_match = re.search(
        r"SI_UNIT\s*\(\s*(\.[A-Z]+\.|\$)\s*,\s*\.METRE\.\s*\)",
        upper,
    )
    if si_match:
        prefix = si_match.group(1)
        mapping = {
            ".MILLI.": "mm",
            ".CENTI.": "cm",
            ".MICRO.": "um",
            ".DECI.": "dm",
            "$": "m",
        }
        return mapping.get(prefix, "m")
    return "unknown"


def _axis_anchor_3d(point, canon_axis):
    """Unique point on the line (point, canon_axis) closest to the global origin (0,0,0).

    Invariant to axial shifts along the line AND invariant to ±axis sign flips.
    """
    proj = _vec_dot(point, canon_axis)
    return _vec_sub(point, _vec_scale(canon_axis, proj))


def _align_axis_sign(axis_a, axis_b):
    """Return axis_b flipped if needed so dot(axis_a, axis_b) >= 0."""
    return _vec_scale(axis_b, -1.0) if _vec_dot(axis_a, axis_b) < 0.0 else axis_b


def _parallel_line_distance_and_vector(anchor_a, axis_a, anchor_b, axis_b):
    """Signed perpendicular vector from axis A to axis B and its Euclidean norm."""
    b_aligned = _align_axis_sign(axis_a, axis_b)
    avg = _normalize_vec(_vec_add(axis_a, b_aligned)) or _canonicalize_axis(axis_a)
    diff = _vec_sub(anchor_b, anchor_a)
    perp = _vec_sub(diff, _vec_scale(avg, _vec_dot(diff, avg)))
    return perp, _vec_norm(perp)


def _segment_global_axial_range(seg, faces, canon_axis):
    """Compute global [t_min, t_max] along canon_axis relative to global origin (0,0,0)."""
    fids = seg.get("face_indices") or [seg["index"]]
    t_mins = []
    t_maxs = []
    for fid in fids:
        if 0 <= fid < len(faces):
            ft0, ft1 = _project_face_axial_range(faces[fid], (0.0, 0.0, 0.0), canon_axis)
            t_mins.append(ft0)
            t_maxs.append(ft1)
    if t_mins:
        return min(t_mins), max(t_maxs)
    c = tuple(seg["center"])
    mid = _vec_dot(c, canon_axis)
    half_h = float(seg.get("height", 0.0)) * 0.5
    return mid - half_h, mid + half_h


def _build_coaxial_feature_units(cylinders, faces, prefix):
    """Group coaxial cylindrical segments into canonical geometry-sorted axis units.

    A stepped bore (e.g. counterbore + coaxial through-bore) becomes ONE axis unit
    so moving that axis is never double-counted as two unrelated design changes.
    """
    raw_groups = []
    for cyl in cylinders:
        ax = _canonicalize_axis(tuple(cyl["axis"]))
        c = tuple(cyl["center"])
        anchor = _axis_anchor_3d(c, ax)
        t_min, t_max = _segment_global_axial_range(cyl, faces, ax)
        height = max(0.0, t_max - t_min)
        seg_rec = {
            "diameter": float(cyl["diameter"]),
            "radius": float(cyl["radius"]),
            "height": height,
            "t_min": t_min,
            "t_max": t_max,
            "axis": ax,
            "anchor": anchor,
            "center": _vec_add(anchor, _vec_scale(ax, 0.5 * (t_min + t_max))),
            "face_indices": list(cyl.get("face_indices") or [cyl["index"]]),
            "raw_index": int(cyl["index"]),
        }

        placed = False
        for grp in raw_groups:
            if grp["solid_index"] != cyl.get("solid_index"):
                continue
            if _angle_between_unit_vectors_deg(ax, grp["axis"]) > COAXIAL_ANGLE_TOL_DEG:
                continue
            perp = _point_to_line_distance_3d(anchor, grp["anchor"], grp["axis"])
            if perp <= COAXIAL_DIST_TOL_MM:
                grp["segments"].append(seg_rec)
                placed = True
                break
        if not placed:
            raw_groups.append({
                "solid_index": cyl.get("solid_index"),
                "axis": ax,
                "anchor": anchor,
                "segments": [seg_rec],
            })

    units = []
    for grp in raw_groups:
        segs = grp["segments"]
        # Weighted canonical axis & anchor across segments (independent of face ordering)
        ref_ax = grp["axis"]
        ax_sum = (0.0, 0.0, 0.0)
        anc_sum = (0.0, 0.0, 0.0)
        w_sum = 0.0
        for s in segs:
            w = max(s["height"] * s["diameter"], 1e-3)
            s_ax = _align_axis_sign(ref_ax, s["axis"])
            ax_sum = _vec_add(ax_sum, _vec_scale(s_ax, w))
            anc_sum = _vec_add(anc_sum, _vec_scale(s["anchor"], w))
            w_sum += w
        mean_ax = _canonicalize_axis(_normalize_vec(ax_sum) or ref_ax)
        mean_anc = _axis_anchor_3d(_vec_scale(anc_sum, 1.0 / w_sum), mean_ax)

        # Recompute segment global ranges along the unified mean_ax
        norm_segs = []
        for s in segs:
            t0, t1 = _segment_global_axial_range(
                {"face_indices": s["face_indices"], "index": s["raw_index"], "center": s["center"], "height": s["height"]},
                faces,
                mean_ax,
            )
            h = max(0.0, t1 - t0)
            norm_segs.append({
                "diameter_mm": round(s["diameter"], 4),
                "radius_mm": round(s["radius"], 4),
                "depth_mm": round(h, 4),
                "axial_range_mm": [round(t0, 4), round(t1, 4)],
                "center": [round(x, 4) for x in _vec_add(mean_anc, _vec_scale(mean_ax, 0.5 * (t0 + t1)))],
                "_radius": s["radius"],
                "_diameter": s["diameter"],
                "_depth": h,
                "_t_min": t0,
                "_t_max": t1,
                "_face_indices": s["face_indices"],
            })

        # Sort segments deterministically by pure geometry (largest diameter first, then axial start)
        norm_segs.sort(key=lambda x: (-round(x["_diameter"], 2), round(x["_t_min"], 2), round(x["_t_max"], 2)))

        t_min_all = min(s["_t_min"] for s in norm_segs)
        t_max_all = max(s["_t_max"] for s in norm_segs)
        total_depth = max(0.0, t_max_all - t_min_all)
        max_dia = max(s["_diameter"] for s in norm_segs)
        min_dia = min(s["_diameter"] for s in norm_segs)
        mid_t = 0.5 * (t_min_all + t_max_all)
        unit_center = _vec_add(mean_anc, _vec_scale(mean_ax, mid_t))

        units.append({
            "axis": mean_ax,
            "anchor": mean_anc,
            "center": unit_center,
            "t_min": t_min_all,
            "t_max": t_max_all,
            "total_depth_mm": total_depth,
            "max_diameter_mm": max_dia,
            "min_diameter_mm": min_dia,
            "segments": norm_segs,
            "face_indices": sorted({fid for s in norm_segs for fid in s["_face_indices"]}),
        })

    # Canonical geometry-only ordering (never relies on face index or STEP entity order)
    units.sort(
        key=lambda u: (
            -round(u["max_diameter_mm"], 2),
            -round(u["total_depth_mm"], 2),
            round(u["axis"][0], 3),
            round(u["axis"][1], 3),
            round(u["axis"][2], 3),
            round(u["anchor"][0], 2),
            round(u["anchor"][1], 2),
            round(u["anchor"][2], 2),
            round(u["t_min"], 2),
        )
    )

    for idx, unit in enumerate(units, start=1):
        unit["id"] = f"geom:{prefix}_{idx}"

    return units


def _identify_hole_cavity_planar_faces(faces, face_neighbors, confirmed_hole_fids):
    """Identify blind hole bottom caps and coaxial step shoulders whose only neighbors are hole cylinders."""
    cavity_caps = set()
    for f_idx, face in enumerate(faces):
        if f_idx in confirmed_hole_fids:
            continue
        if type(face.Surface).__name__ != "Plane":
            continue
        nbs = face_neighbors.get(f_idx, [])
        if not nbs:
            continue
        nb_fids = {nb_idx for nb_idx, _ in nbs}
        if nb_fids and nb_fids.issubset(confirmed_hole_fids):
            cavity_caps.add(f_idx)
    return cavity_caps


def _extract_non_hole_face_signatures(shape, faces, excluded_fids, FreeCAD, Part):
    """Extract canonical geometric signatures for faces outside classified hole/boss cavities."""
    plane_keys = {}
    other_sigs = []

    for f_idx, face in enumerate(faces):
        if f_idx in excluded_fids:
            continue
        sname = type(face.Surface).__name__
        area = float(getattr(face, "Area", 0.0))
        if sname == "Plane":
            # A plane has a constant oriented normal, including on a trimmed
            # face whose centroid lies inside a cutout. Fill round inner wires
            # so a classified drill/boss alone does not cause a second event.
            normal = _normalize_vec(_vec_tuple(face.normalAt(0.0, 0.0)))
            pt = _vec_tuple(face.CenterOfMass)
            outer = face.OuterWire
            for wire in face.Wires:
                if not wire.isSame(outer) and all(isinstance(e.Curve, Part.Circle) for e in wire.Edges):
                    area += Part.Face(wire).Area
            # Normalize -0.0 to 0.0 for stable keys
            nx = 0.0 if abs(normal[0]) < 1e-4 else round(normal[0], 3)
            ny = 0.0 if abs(normal[1]) < 1e-4 else round(normal[1], 3)
            nz = 0.0 if abs(normal[2]) < 1e-4 else round(normal[2], 3)
            offset = _vec_dot(pt, normal)
            offset_key = 0.0 if abs(offset) < 1e-3 else round(offset, 2)
            key = ("Plane", nx, ny, nz, offset_key)
            plane_keys[key] = plane_keys.get(key, 0.0) + area
        else:
            com = _vec_tuple(face.CenterOfMass)
            sig = (
                sname,
                round(area, 2),
                round(com[0], 2),
                round(com[1], 2),
                round(com[2], 2),
            )
            other_sigs.append(sig)

    other_sigs.sort()
    return plane_keys, other_sigs


def _shape_center_of_mass(shape, solids):
    """Compute volume-weighted 3D center of mass across solids (works for Compound or Solid)."""
    if hasattr(shape, "CenterOfMass"):
        try:
            return _vec_tuple(shape.CenterOfMass)
        except Exception:
            pass
    total_v = 0.0
    acc = (0.0, 0.0, 0.0)
    for solid in solids:
        v = float(getattr(solid, "Volume", 0.0))
        if v <= 0.0 or not hasattr(solid, "CenterOfMass"):
            continue
        c = _vec_tuple(solid.CenterOfMass)
        acc = _vec_add(acc, _vec_scale(c, v))
        total_v += v
    if total_v > 0.0:
        return _vec_scale(acc, 1.0 / total_v)
    bb = shape.BoundBox
    return (
        0.5 * (float(bb.XMin) + float(bb.XMax)),
        0.5 * (float(bb.YMin) + float(bb.YMax)),
        0.5 * (float(bb.ZMin) + float(bb.ZMax)),
    )


def _r(value, digits=4):
    val = round(float(value), digits)
    return 0.0 if val == 0.0 else val


def _extract_step_snapshot(filepath, FreeCAD, Part):
    """Load, validate, and extract pure geometric snapshot from a STEP file."""
    if not os.path.isfile(filepath):
        return None, _error_result(
            INVALID_STEP_GEOMETRY,
            f"STEP file not found: {filepath}",
            "file_not_found",
        )
    ext = os.path.splitext(filepath)[1].lower()
    if ext not in SUPPORTED_STEP_EXTENSIONS:
        return None, _error_result(
            INVALID_STEP_GEOMETRY,
            f"Unsupported file extension for STEP comparison: {ext or '(none)'}",
            "unsupported_extension",
        )

    unit = _detect_step_length_unit(filepath)

    try:
        shape = Part.read(filepath)
    except Exception as exc:
        return None, _error_result(
            INVALID_STEP_GEOMETRY,
            f"Failed to read STEP file: {filepath}",
            str(exc),
        )

    validation_err = validate_step_shape(shape, filepath)
    if validation_err is not None:
        return None, validation_err

    faces = list(shape.Faces)
    solids = list(shape.Solids)
    bb = shape.BoundBox
    bb_min = [_r(bb.XMin), _r(bb.YMin), _r(bb.ZMin)]
    bb_max = [_r(bb.XMax), _r(bb.YMax), _r(bb.ZMax)]
    bb_size = [_r(bb.XLength), _r(bb.YLength), _r(bb.ZLength)]
    bb_center = [
        _r(0.5 * (float(bb.XMin) + float(bb.XMax))),
        _r(0.5 * (float(bb.YMin) + float(bb.YMax))),
        _r(0.5 * (float(bb.ZMin) + float(bb.ZMax))),
    ]
    bb_diag = math.sqrt(bb.XLength ** 2 + bb.YLength ** 2 + bb.ZLength ** 2)

    vol = float(shape.Volume)
    area = float(shape.Area)
    com_vec = _shape_center_of_mass(shape, solids)
    com = [_r(com_vec[0]), _r(com_vec[1]), _r(com_vec[2])]

    cylinders = extract_cylinders_from_step(shape)
    confirmed_holes = [c for c in cylinders if c.get("is_hole")]
    confirmed_bosses = [
        c for c in cylinders
        if c.get("radial_sense") == "external"
        and c.get("classification_verified")
        and c.get("is_full_cylinder")
    ]

    hole_units = _build_coaxial_feature_units(confirmed_holes, faces, "hole_axis")
    boss_units = _build_coaxial_feature_units(confirmed_bosses, faces, "boss_axis")
    bolt_patterns = detect_bolt_patterns(cylinders)

    # Canonical ordering for bolt patterns
    bolt_patterns.sort(
        key=lambda bp: (
            -int(bp.get("count", 0)),
            -round(float(bp.get("pcd", 0.0)), 2),
            round(float(bp["axis"][0]), 3),
            round(float(bp["axis"][1]), 3),
            round(float(bp["axis"][2]), 3),
            round(float(bp["center"][0]), 2),
            round(float(bp["center"][1]), 2),
            round(float(bp["center"][2]), 2),
        )
    )
    for idx, bp in enumerate(bolt_patterns, start=1):
        bp["id"] = f"geom:bolt_pattern_{idx}"

    fillets, chamfers = detect_fillets_chamfers(shape, cylinders=cylinders)
    surface_types = summarize_surface_types(shape)

    face_neighbors = _build_face_edge_adjacency(faces)
    confirmed_hole_fids = {fid for u in hole_units for fid in u["face_indices"]}
    confirmed_boss_fids = {fid for u in boss_units for fid in u["face_indices"]}
    cavity_planar_fids = _identify_hole_cavity_planar_faces(faces, face_neighbors, confirmed_hole_fids)
    # Also exclude flat top caps of bosses whose only neighbor is a boss cylinder
    boss_cap_fids = _identify_hole_cavity_planar_faces(faces, face_neighbors, confirmed_boss_fids)
    excluded_fids = confirmed_hole_fids | confirmed_boss_fids | cavity_planar_fids | boss_cap_fids

    non_hole_plane_keys, non_hole_other_sigs = _extract_non_hole_face_signatures(
        shape, faces, excluded_fids, FreeCAD, Part
    )
    principal_axes, principal_extents = _shape_principal_axes_and_extents(shape)

    snapshot = {
        "unit": unit,
        "metrics": {
            "bounding_box": {
                "min": bb_min,
                "max": bb_max,
                "size": bb_size,
                "center": bb_center,
            },
            "volume_mm3": round(vol, 4),
            "surface_area_mm2": round(area, 4),
            "center_of_mass": com,
            "face_count": len(faces),
            "solid_count": len(solids),
        },
        "_volume": vol,
        "_area": area,
        "_com": com_vec,
        "_bb_min": tuple(bb_min),
        "_bb_max": tuple(bb_max),
        "_bb_size": tuple(bb_size),
        "_bb_center": tuple(bb_center),
        "_bb_diag": bb_diag,
        "_principal_axes": principal_axes,
        "_principal_extents": principal_extents,
        "_hole_units": hole_units,
        "_boss_units": boss_units,
        "_bolt_patterns": bolt_patterns,
        "_fillet_count": len(fillets),
        "_chamfer_count": len(chamfers),
        "_surface_types": surface_types,
        "_non_hole_plane_keys": non_hole_plane_keys,
        "_non_hole_other_sigs": non_hole_other_sigs,
    }
    return snapshot, None


def _check_coordinate_frame_consistency(base_snap, cand_snap):
    """Detect rigid frame shift/rotation warnings WITHOUT aligning away real feature moves."""
    warnings = []
    bb_min_delta = _vec_sub(cand_snap["_bb_min"], base_snap["_bb_min"])
    bb_max_delta = _vec_sub(cand_snap["_bb_max"], base_snap["_bb_max"])
    bb_size_delta = _vec_sub(cand_snap["_bb_size"], base_snap["_bb_size"])
    bb_center_delta = _vec_sub(cand_snap["_bb_center"], base_snap["_bb_center"])

    center_shift = _vec_norm(bb_center_delta)
    max_size_diff = max(abs(x) for x in bb_size_delta)
    min_shift = _vec_norm(bb_min_delta)
    max_shift = _vec_norm(bb_max_delta)

    # Check principal axis rotation only when principal extents are non-degenerate (distinct).
    # _shape_principal_axes_and_extents returns sorted(extents) ascending [min, mid, max]
    # and inertia axes [first, second, third]; compare only when all three extents are well separated.
    rot_deg = 0.0
    ext_b = base_snap["_principal_extents"]
    ext_c = cand_snap["_principal_extents"]
    axes_b = base_snap["_principal_axes"]
    axes_c = cand_snap["_principal_axes"]
    if len(ext_b) == 3 and len(ext_c) == 3 and len(axes_b) == 3 and len(axes_c) == 3:
        ext_match = max(abs(ext_b[k] - ext_c[k]) for k in range(3)) <= max(FRAME_SIZE_SIMILAR_TOL_MM, 0.01 * max(ext_b[2], 1.0))
        all_distinct = (ext_b[2] > ext_b[1] * 1.05 + 1.0) and (ext_b[1] > ext_b[0] * 1.05 + 1.0)
        if ext_match and all_distinct:
            rot_deg = max(_angle_between_unit_vectors_deg(axes_b[k], axes_c[k]) for k in range(3))

    ambiguous_reasons = []
    # Whole-part rigid translation: bbox center moved while bbox size stayed virtually unchanged,
    # OR both bbox_min and bbox_max shifted coherently in the same direction.
    if center_shift > FRAME_SHIFT_AMBIGUOUS_MM and max_size_diff <= FRAME_SIZE_SIMILAR_TOL_MM:
        ambiguous_reasons.append(
            f"Bounding box shifted by {center_shift:.2f} mm ({[round(x, 2) for x in bb_center_delta]}) "
            f"with unchanged overall envelope size; candidate coordinate origin may have changed."
        )
    elif (
        min_shift > FRAME_SHIFT_AMBIGUOUS_MM
        and max_shift > FRAME_SHIFT_AMBIGUOUS_MM
        and _vec_dot(bb_min_delta, bb_max_delta) > 0.7 * min_shift * max_shift
    ):
        ambiguous_reasons.append(
            f"Both bounding-box extrema shifted coherently (center shift {center_shift:.2f} mm); "
            f"coordinate frame origin may have moved."
        )

    if rot_deg > FRAME_ROT_AMBIGUOUS_DEG:
        ambiguous_reasons.append(
            f"Principal inertia axes rotated by {rot_deg:.2f} deg with matching extents; "
            f"candidate coordinate frame orientation may have changed."
        )

    status = "ambiguous" if ambiguous_reasons else "consistent"
    if ambiguous_reasons:
        warnings.append(
            "Coordinate frame consistency is ambiguous ("
            + " ".join(ambiguous_reasons)
            + ") Manual datum/frame verification is required; auto-alignment was NOT applied so genuine feature moves are not erased."
        )

    return {
        "status": status,
        "auto_aligned": False,
        "bbox_center_shift_mm": round(center_shift, 4),
        "bbox_size_max_delta_mm": round(max_size_diff, 4),
        "principal_axis_rotation_deg": round(rot_deg, 4),
        "reasons": ambiguous_reasons,
    }, warnings


def _compute_neighborhood_signature(units):
    """Sorted distances from each axis unit to its nearest 3 neighbor axes."""
    sigs = []
    n = len(units)
    for i in range(n):
        dists = []
        for j in range(n):
            if i == j:
                continue
            if _angle_between_unit_vectors_deg(units[i]["axis"], units[j]["axis"]) <= 15.0:
                _, d = _parallel_line_distance_and_vector(
                    units[i]["anchor"], units[i]["axis"],
                    units[j]["anchor"], units[j]["axis"],
                )
            else:
                d = _vec_norm(_vec_sub(units[j]["center"], units[i]["center"]))
            dists.append(d)
        dists.sort()
        sigs.append(dists[:3])
    return sigs


def _match_coaxial_units(base_units, cand_units, part_scale, unmatched_cost):
    """1-to-1 optimal matching of coaxial hole/boss axis units."""
    if not base_units or not cand_units:
        return [], list(range(len(base_units))), list(range(len(cand_units)))

    pos_scale = max(0.15 * part_scale, 15.0)
    hard_pos_limit = max(0.35 * part_scale, 30.0)
    base_nbrs = _compute_neighborhood_signature(base_units)
    cand_nbrs = _compute_neighborhood_signature(cand_units)

    cost_matrix = []
    for i, ub in enumerate(base_units):
        row = []
        for j, uc in enumerate(cand_units):
            angle_deg = _angle_between_unit_vectors_deg(ub["axis"], uc["axis"])
            if angle_deg > 15.0:
                row.append(1e6)
                continue

            _, perp_dist = _parallel_line_distance_and_vector(
                ub["anchor"], ub["axis"], uc["anchor"], uc["axis"]
            )
            if perp_dist > hard_pos_limit:
                row.append(unmatched_cost + 10.0 + perp_dist / pos_scale)
                continue

            pos_cost = 3.0 * (perp_dist / pos_scale)
            ang_cost = 0.25 * (angle_deg / 5.0)

            dia_diff = abs(ub["max_diameter_mm"] - uc["max_diameter_mm"])
            dia_rel = dia_diff / max(ub["max_diameter_mm"], uc["max_diameter_mm"], 1.0)
            min_dia_diff = abs(ub["min_diameter_mm"] - uc["min_diameter_mm"])
            min_dia_rel = min_dia_diff / max(ub["min_diameter_mm"], uc["min_diameter_mm"], 1.0)
            dia_cost = 1.5 * dia_rel + 0.5 * min_dia_rel

            overlap = max(0.0, min(ub["t_max"], uc["t_max"]) - max(ub["t_min"], uc["t_min"]))
            union = max(ub["t_max"], uc["t_max"]) - min(ub["t_min"], uc["t_min"])
            axial_pen = 1.0 - (overlap / max(union, 1e-6))
            depth_rel = abs(ub["total_depth_mm"] - uc["total_depth_mm"]) / max(
                ub["total_depth_mm"], uc["total_depth_mm"], 1.0
            )
            axial_cost = 0.5 * axial_pen + 0.5 * depth_rel

            seg_count_cost = 0.2 * abs(len(ub["segments"]) - len(uc["segments"]))

            # Neighborhood layout cost to break symmetric ties cleanly
            nb_b = base_nbrs[i]
            nb_c = cand_nbrs[j]
            k_min = min(len(nb_b), len(nb_c))
            if k_min > 0:
                nbr_diff = sum(abs(nb_b[k] - nb_c[k]) for k in range(k_min)) / k_min
                nbr_cost = 0.35 * (nbr_diff / pos_scale) + 0.1 * abs(len(nb_b) - len(nb_c))
            else:
                nbr_cost = 0.15 * abs(len(nb_b) - len(nb_c))

            row.append(pos_cost + ang_cost + dia_cost + axial_cost + seg_count_cost + nbr_cost)
        cost_matrix.append(row)

    return _solve_linear_assignment_with_unmatched(cost_matrix, unmatched_cost)


def _match_segments_within_unit(base_segs, cand_segs):
    """1-to-1 optimal matching of coaxial segments belonging to the same axis."""
    if not base_segs or not cand_segs:
        return [], list(range(len(base_segs))), list(range(len(cand_segs)))

    cost_matrix = []
    for sb in base_segs:
        row = []
        for sc in cand_segs:
            dia_rel = abs(sb["_diameter"] - sc["_diameter"]) / max(sb["_diameter"], sc["_diameter"], 1.0)
            overlap = max(0.0, min(sb["_t_max"], sc["_t_max"]) - max(sb["_t_min"], sc["_t_min"]))
            union = max(sb["_t_max"], sc["_t_max"]) - min(sb["_t_min"], sc["_t_min"])
            axial_pen = 1.0 - (overlap / max(union, 1e-6))
            depth_rel = abs(sb["_depth"] - sc["_depth"]) / max(sb["_depth"], sc["_depth"], 1.0)
            row.append(2.0 * dia_rel + 1.0 * axial_pen + 0.5 * depth_rel)
        cost_matrix.append(row)

    return _solve_linear_assignment_with_unmatched(cost_matrix, SEGMENT_MATCH_UNMATCHED_COST)


def _match_bolt_patterns(base_bps, cand_bps, part_scale):
    """1-to-1 optimal matching of detected bolt circles."""
    if not base_bps or not cand_bps:
        return [], list(range(len(base_bps))), list(range(len(cand_bps)))

    pos_scale = max(0.2 * part_scale, 20.0)
    cost_matrix = []
    for bb in base_bps:
        row = []
        ax_b = _canonicalize_axis(tuple(bb["axis"]))
        anc_b = _axis_anchor_3d(tuple(bb["center"]), ax_b)
        for bc in cand_bps:
            ax_c = _canonicalize_axis(tuple(bc["axis"]))
            angle_deg = _angle_between_unit_vectors_deg(ax_b, ax_c)
            if angle_deg > 10.0:
                row.append(1e6)
                continue
            anc_c = _axis_anchor_3d(tuple(bc["center"]), ax_c)
            _, c_dist = _parallel_line_distance_and_vector(anc_b, ax_b, anc_c, ax_c)
            pcd_rel = abs(float(bb["pcd"]) - float(bc["pcd"])) / max(float(bb["pcd"]), float(bc["pcd"]), 1.0)
            dia_rel = abs(float(bb["hole_diameter"]) - float(bc["hole_diameter"])) / max(
                float(bb["hole_diameter"]), float(bc["hole_diameter"]), 1.0
            )
            cnt_rel = abs(int(bb["count"]) - int(bc["count"])) / max(int(bb["count"]), int(bc["count"]), 1)
            row.append(2.0 * (c_dist / pos_scale) + 1.5 * pcd_rel + 1.0 * dia_rel + 1.0 * cnt_rel)
        cost_matrix.append(row)

    return _solve_linear_assignment_with_unmatched(cost_matrix, PATTERN_MATCH_UNMATCHED_COST)


def _public_segment(seg):
    return {
        "diameter_mm": round(seg["_diameter"], 4),
        "depth_mm": round(seg["_depth"], 4),
        "axial_range_mm": [round(seg["_t_min"], 4), round(seg["_t_max"], 4)],
    }


def _public_unit(unit):
    return {
        "id": unit["id"],
        "axis": [round(x, 6) for x in unit["axis"]],
        "center": [round(x, 4) for x in unit["center"]],
        "axis_anchor": [round(x, 4) for x in unit["anchor"]],
        "max_diameter_mm": round(unit["max_diameter_mm"], 4),
        "min_diameter_mm": round(unit["min_diameter_mm"], 4),
        "total_depth_mm": round(unit["total_depth_mm"], 4),
        "axial_range_mm": [round(unit["t_min"], 4), round(unit["t_max"], 4)],
        "segment_count": len(unit["segments"]),
        "coaxial_segments": [_public_segment(s) for s in unit["segments"]],
    }


def _compare_feature_units(base_units, cand_units, feature_kind, part_scale, unmatched_cost):
    """Compare coaxial hole or boss units and emit feature events + explained volume delta.

    feature_kind: 'hole' (material removed -> sign -1) or 'boss' (material added -> sign +1).
    """
    vol_sign = -1.0 if feature_kind == "hole" else 1.0
    events = []
    explained_vol_delta = 0.0

    matches, unm_base, unm_cand = _match_coaxial_units(base_units, cand_units, part_scale, unmatched_cost)

    for bi in unm_base:
        ub = base_units[bi]
        unit_vol = sum(math.pi * (s["_radius"] ** 2) * s["_depth"] for s in ub["segments"])
        # Removing a hole restores material (+unit_vol); removing a boss removes material (-unit_vol)
        explained_vol_delta += -vol_sign * unit_vol
        events.append({
            "event_type": f"{feature_kind}_removed",
            "feature_id": ub["id"],
            "axis": [round(x, 6) for x in ub["axis"]],
            "before_center": [round(x, 4) for x in ub["center"]],
            "before_diameter_mm": round(ub["max_diameter_mm"], 4),
            "before_depth_mm": round(ub["total_depth_mm"], 4),
            "coaxial_segments": [_public_segment(s) for s in ub["segments"]],
        })

    for cj in unm_cand:
        uc = cand_units[cj]
        unit_vol = sum(math.pi * (s["_radius"] ** 2) * s["_depth"] for s in uc["segments"])
        # Adding a hole removes material (-unit_vol); adding a boss adds material (+unit_vol)
        explained_vol_delta += vol_sign * unit_vol
        events.append({
            "event_type": f"{feature_kind}_added",
            "feature_id": uc["id"],
            "axis": [round(x, 6) for x in uc["axis"]],
            "after_center": [round(x, 4) for x in uc["center"]],
            "after_diameter_mm": round(uc["max_diameter_mm"], 4),
            "after_depth_mm": round(uc["total_depth_mm"], 4),
            "coaxial_segments": [_public_segment(s) for s in uc["segments"]],
        })

    for bi, cj in matches:
        ub = base_units[bi]
        uc = cand_units[cj]

        angle_deg = _angle_between_unit_vectors_deg(ub["axis"], uc["axis"])
        lateral_vec, center_delta = _parallel_line_distance_and_vector(
            ub["anchor"], ub["axis"], uc["anchor"], uc["axis"]
        )

        # A stationary axis can still switch the opening of a blind hole.
        # A depth-only change leaves one endpoint fixed. Compare the signed
        # ranges of matched steps, independent of the STEP surface axis sign.
        seg_matches, seg_unm_b, seg_unm_c = _match_segments_within_unit(ub["segments"], uc["segments"])
        axial_moves = []
        if angle_deg <= AXIS_ANGLE_CHANGE_TOL_DEG:
            for ib, ic in seg_matches:
                before, after = ub["segments"][ib], uc["segments"][ic]
                t0, t1 = after["_t_min"], after["_t_max"]
                if _vec_dot(ub["axis"], uc["axis"]) < 0:
                    t0, t1 = -t1, -t0
                d0, d1 = t0 - before["_t_min"], t1 - before["_t_max"]
                if d0 * d1 > 0 and min(abs(d0), abs(d1)) > POSITION_CHANGE_TOL_MM:
                    axial_moves.append({
                        "before_range_mm": before["axial_range_mm"],
                        "after_range_mm": [round(t0, 4), round(t1, 4)],
                        "delta_mm": round((d0 + d1) / 2, 4),
                    })

        # Keep a single event per axis, even if multiple coaxial steps moved.
        if axial_moves or center_delta > POSITION_CHANGE_TOL_MM or angle_deg > AXIS_ANGLE_CHANGE_TOL_DEG:
            displacement = lateral_vec
            if axial_moves:
                shift = max(axial_moves, key=lambda m: abs(m["delta_mm"]))["delta_mm"]
                displacement = _vec_add(lateral_vec, _vec_scale(ub["axis"], shift))
            events.append({
                "event_type": f"{feature_kind}_position_changed",
                "feature_id": ub["id"],
                "candidate_feature_id": uc["id"],
                "axis": [round(x, 6) for x in ub["axis"]],
                "before_center": [round(x, 4) for x in ub["center"]],
                "after_center": [round(x, 4) for x in uc["center"]],
                "before_axis_anchor": [round(x, 4) for x in ub["anchor"]],
                "after_axis_anchor": [round(x, 4) for x in uc["anchor"]],
                "displacement_vector_mm": [round(x, 4) for x in displacement],
                "center_delta_mm": round(_vec_norm(displacement), 4),
                "lateral_delta_mm": round(center_delta, 4),
                "axial_moves": axial_moves,
                "axis_angle_delta_deg": round(angle_deg, 4),
                "coaxial_segments": [_public_segment(s) for s in uc["segments"]],
            })

        for s_bi in seg_unm_b:
            sb = ub["segments"][s_bi]
            explained_vol_delta += -vol_sign * math.pi * (sb["_radius"] ** 2) * sb["_depth"]
            events.append({
                "event_type": f"{feature_kind}_removed",
                "feature_id": f"{ub['id']}:step_{s_bi + 1}",
                "parent_axis_id": ub["id"],
                "coaxial_step": True,
                "axis": [round(x, 6) for x in ub["axis"]],
                "before_center": sb["center"],
                "before_diameter_mm": round(sb["_diameter"], 4),
                "before_depth_mm": round(sb["_depth"], 4),
            })

        for s_cj in seg_unm_c:
            sc = uc["segments"][s_cj]
            explained_vol_delta += vol_sign * math.pi * (sc["_radius"] ** 2) * sc["_depth"]
            events.append({
                "event_type": f"{feature_kind}_added",
                "feature_id": f"{ub['id']}:step_{s_cj + 1}",
                "parent_axis_id": ub["id"],
                "coaxial_step": True,
                "axis": [round(x, 6) for x in uc["axis"]],
                "after_center": sc["center"],
                "after_diameter_mm": round(sc["_diameter"], 4),
                "after_depth_mm": round(sc["_depth"], 4),
            })

        for s_bi, s_cj in seg_matches:
            sb = ub["segments"][s_bi]
            sc = uc["segments"][s_cj]
            vol_b = math.pi * (sb["_radius"] ** 2) * sb["_depth"]
            vol_c = math.pi * (sc["_radius"] ** 2) * sc["_depth"]
            explained_vol_delta += vol_sign * (vol_c - vol_b)

            seg_id = ub["id"] if len(ub["segments"]) == 1 and len(uc["segments"]) == 1 else f"{ub['id']}:seg_{s_bi + 1}"

            d_dia = sc["_diameter"] - sb["_diameter"]
            if abs(d_dia) > DIAMETER_CHANGE_TOL_MM:
                events.append({
                    "event_type": f"{feature_kind}_diameter_changed",
                    "feature_id": seg_id,
                    "parent_axis_id": ub["id"],
                    "axis": [round(x, 6) for x in ub["axis"]],
                    "center": sc["center"],
                    "before_diameter_mm": round(sb["_diameter"], 4),
                    "after_diameter_mm": round(sc["_diameter"], 4),
                    "delta_diameter_mm": round(d_dia, 4),
                    "depth_mm": round(sc["_depth"], 4),
                })

            d_dep = sc["_depth"] - sb["_depth"]
            if abs(d_dep) > DEPTH_CHANGE_TOL_MM:
                events.append({
                    "event_type": f"{feature_kind}_depth_changed",
                    "feature_id": seg_id,
                    "parent_axis_id": ub["id"],
                    "axis": [round(x, 6) for x in ub["axis"]],
                    "center": sc["center"],
                    "diameter_mm": round(sc["_diameter"], 4),
                    "before_depth_mm": round(sb["_depth"], 4),
                    "after_depth_mm": round(sc["_depth"], 4),
                    "delta_depth_mm": round(d_dep, 4),
                    "before_axial_range_mm": [round(sb["_t_min"], 4), round(sb["_t_max"], 4)],
                    "after_axial_range_mm": [round(sc["_t_min"], 4), round(sc["_t_max"], 4)],
                })

    return events, matches, explained_vol_delta


def _compute_center_distance_changes(base_units, cand_units, matches, base_bolt_patterns):
    """Compute signed inter-axis perpendicular distance deltas between matched parallel hole axes."""
    if len(matches) < 2:
        return []

    # Identify hole raw indices that belong to regular bolt circles
    bolt_member_fids = set()
    for bp in base_bolt_patterns:
        for h_idx in bp.get("hole_indices", []):
            bolt_member_fids.add(h_idx)

    def _is_bolt_member(unit):
        return any(fid in bolt_member_fids for fid in unit["face_indices"])

    # Determine purely geometric primary bore pair (two largest-diameter parallel non-bolt-circle bores
    # strictly larger than any third hole unit, or the sole two parallel holes on the part).
    primary_pair_indices = None
    non_bolt_matched = [
        (bi, cj) for bi, cj in matches if not _is_bolt_member(base_units[bi])
    ]
    non_bolt_matched.sort(
        key=lambda pair: (
            -round(base_units[pair[0]]["max_diameter_mm"], 2),
            -round(base_units[pair[0]]["total_depth_mm"], 2),
        )
    )
    if len(non_bolt_matched) >= 2:
        b0, c0 = non_bolt_matched[0]
        b1, c1 = non_bolt_matched[1]
        if _angle_between_unit_vectors_deg(base_units[b0]["axis"], base_units[b1]["axis"]) <= COAXIAL_ANGLE_TOL_DEG:
            d1 = base_units[b1]["max_diameter_mm"]
            strictly_larger = (
                len(non_bolt_matched) == 2
                or d1 > base_units[non_bolt_matched[2][0]]["max_diameter_mm"] + 1.0
            )
            if strictly_larger:
                primary_pair_indices = frozenset({b0, b1})

    changes = []
    sorted_matches = sorted(matches, key=lambda pair: pair[0])
    for idx_a in range(len(sorted_matches)):
        bi_a, cj_a = sorted_matches[idx_a]
        ub_a = base_units[bi_a]
        uc_a = cand_units[cj_a]
        for idx_b in range(idx_a + 1, len(sorted_matches)):
            bi_b, cj_b = sorted_matches[idx_b]
            ub_b = base_units[bi_b]
            uc_b = cand_units[cj_b]

            if _angle_between_unit_vectors_deg(ub_a["axis"], ub_b["axis"]) > COAXIAL_ANGLE_TOL_DEG:
                continue
            if _angle_between_unit_vectors_deg(uc_a["axis"], uc_b["axis"]) > COAXIAL_ANGLE_TOL_DEG:
                continue

            _, dist_before = _parallel_line_distance_and_vector(
                ub_a["anchor"], ub_a["axis"], ub_b["anchor"], ub_b["axis"]
            )
            _, dist_after = _parallel_line_distance_and_vector(
                uc_a["anchor"], uc_a["axis"], uc_b["anchor"], uc_b["axis"]
            )
            delta = dist_after - dist_before
            if abs(delta) <= CENTER_DISTANCE_TOL_MM:
                continue

            is_primary = (
                primary_pair_indices is not None
                and frozenset({bi_a, bi_b}) == primary_pair_indices
            )
            changes.append({
                "pair_id": f"geom:axis_pair_{bi_a + 1}_{bi_b + 1}",
                "axis_a_id": ub_a["id"],
                "axis_b_id": ub_b["id"],
                "axis_a_max_diameter_mm": round(ub_a["max_diameter_mm"], 4),
                "axis_b_max_diameter_mm": round(ub_b["max_diameter_mm"], 4),
                "axis_direction": [round(x, 6) for x in ub_a["axis"]],
                "before_distance_mm": round(dist_before, 4),
                "after_distance_mm": round(dist_after, 4),
                "delta_mm": round(delta, 4),
                "is_primary_bore_pair": is_primary,
            })

    changes.sort(
        key=lambda item: (
            0 if item["is_primary_bore_pair"] else 1,
            -abs(item["delta_mm"]),
            item["pair_id"],
        )
    )
    return changes


def _compare_bolt_patterns(base_bps, cand_bps, part_scale):
    """Compare detected bolt circles and emit bolt_pattern_changed events."""
    events = []
    matches, unm_b, unm_c = _match_bolt_patterns(base_bps, cand_bps, part_scale)

    for bi in unm_b:
        bb = base_bps[bi]
        events.append({
            "event_type": "bolt_pattern_changed",
            "change_kind": "removed",
            "feature_id": bb["id"],
            "axis": bb["axis"],
            "before_pcd_mm": round(float(bb["pcd"]), 4),
            "after_pcd_mm": None,
            "delta_pcd_mm": None,
            "before_count": int(bb["count"]),
            "after_count": 0,
            "delta_count": -int(bb["count"]),
            "before_hole_diameter_mm": round(float(bb["hole_diameter"]), 4),
            "after_hole_diameter_mm": None,
            "before_center": bb["center"],
            "after_center": None,
        })

    for cj in unm_c:
        bc = cand_bps[cj]
        events.append({
            "event_type": "bolt_pattern_changed",
            "change_kind": "added",
            "feature_id": bc["id"],
            "axis": bc["axis"],
            "before_pcd_mm": None,
            "after_pcd_mm": round(float(bc["pcd"]), 4),
            "delta_pcd_mm": None,
            "before_count": 0,
            "after_count": int(bc["count"]),
            "delta_count": int(bc["count"]),
            "before_hole_diameter_mm": None,
            "after_hole_diameter_mm": round(float(bc["hole_diameter"]), 4),
            "before_center": None,
            "after_center": bc["center"],
        })

    for bi, cj in matches:
        bb = base_bps[bi]
        bc = cand_bps[cj]
        d_pcd = float(bc["pcd"]) - float(bb["pcd"])
        d_cnt = int(bc["count"]) - int(bb["count"])
        d_dia = float(bc["hole_diameter"]) - float(bb["hole_diameter"])
        ax_b = _canonicalize_axis(tuple(bb["axis"]))
        ax_c = _canonicalize_axis(tuple(bc["axis"]))
        anc_b = _axis_anchor_3d(tuple(bb["center"]), ax_b)
        anc_c = _axis_anchor_3d(tuple(bc["center"]), ax_c)
        _, c_delta = _parallel_line_distance_and_vector(anc_b, ax_b, anc_c, ax_c)

        if (
            abs(d_pcd) > BOLT_PCD_CHANGE_TOL_MM
            or d_cnt != 0
            or abs(d_dia) > DIAMETER_CHANGE_TOL_MM
            or c_delta > BOLT_CENTER_CHANGE_TOL_MM
        ):
            events.append({
                "event_type": "bolt_pattern_changed",
                "change_kind": "modified",
                "feature_id": bb["id"],
                "axis": bb["axis"],
                "before_pcd_mm": round(float(bb["pcd"]), 4),
                "after_pcd_mm": round(float(bc["pcd"]), 4),
                "delta_pcd_mm": round(d_pcd, 4),
                "before_count": int(bb["count"]),
                "after_count": int(bc["count"]),
                "delta_count": d_cnt,
                "before_hole_diameter_mm": round(float(bb["hole_diameter"]), 4),
                "after_hole_diameter_mm": round(float(bc["hole_diameter"]), 4),
                "delta_hole_diameter_mm": round(d_dia, 4),
                "before_center": bb["center"],
                "after_center": bc["center"],
                "center_delta_mm": round(c_delta, 4),
            })

    return events


def _detect_unclassified_residual(base_snap, cand_snap, explained_vol_delta, cylinder_changes):
    """Detect residual geometry changes unexplained by classified hole/boss/pattern events."""
    actual_vol_delta = cand_snap["_volume"] - base_snap["_volume"]
    residual_vol = actual_vol_delta - explained_vol_delta
    vol_tol = max(RESIDUAL_VOL_MIN_MM3, RESIDUAL_VOL_REL_TOL * max(base_snap["_volume"], cand_snap["_volume"]))

    reasons = []
    if abs(residual_vol) > vol_tol:
        reasons.append(
            f"Unexplained residual volume delta {residual_vol:+.2f} mm^3 "
            f"(actual {actual_vol_delta:+.2f} mm^3 vs classified cylinder delta {explained_vol_delta:+.2f} mm^3)."
        )

    bb_size_delta = _vec_sub(cand_snap["_bb_size"], base_snap["_bb_size"])
    if max(abs(x) for x in bb_size_delta) > BBOX_SIZE_CHANGE_TOL_MM:
        reasons.append(
            f"Overall bounding-box dimensions changed by {[round(x, 3) for x in bb_size_delta]} mm."
        )

    if cand_snap["metrics"]["solid_count"] != base_snap["metrics"]["solid_count"]:
        reasons.append(
            f"Solid count changed from {base_snap['metrics']['solid_count']} to {cand_snap['metrics']['solid_count']}."
        )

    base_planes = set(base_snap["_non_hole_plane_keys"].keys())
    cand_planes = set(cand_snap["_non_hole_plane_keys"].keys())
    added_planes = sorted(cand_planes - base_planes)
    removed_planes = sorted(base_planes - cand_planes)
    if added_planes or removed_planes:
        reasons.append(
            f"Non-hole planar faces changed ({len(removed_planes)} removed, {len(added_planes)} added)."
        )

    # A depth swap can preserve volume, supporting planes and even total
    # area. Compare material on each plane in addition to the set of planes.
    changed_planes = [
        {"normal": list(k[1:4]), "offset_mm": k[4],
         "before_mm2": round(base_snap["_non_hole_plane_keys"][k], 4),
         "after_mm2": round(cand_snap["_non_hole_plane_keys"][k], 4)}
        for k in sorted(base_planes & cand_planes)
        if abs(cand_snap["_non_hole_plane_keys"][k] - base_snap["_non_hole_plane_keys"][k]) > 0.01
    ]
    if changed_planes:
        reasons.append(f"Non-circular trimmed area changed on {len(changed_planes)} plane(s).")
    area_delta = cand_snap["_area"] - base_snap["_area"]
    if not cylinder_changes and abs(area_delta) > 0.01:
        reasons.append(f"Unexplained surface area delta {area_delta:+.4f} mm^2.")

    base_other = base_snap["_non_hole_other_sigs"]
    cand_other = cand_snap["_non_hole_other_sigs"]
    if base_other != cand_other:
        reasons.append(
            f"Non-hole non-planar faces changed (baseline {len(base_other)} vs candidate {len(cand_other)})."
        )

    if cand_snap["_fillet_count"] != base_snap["_fillet_count"]:
        reasons.append(
            f"Detected fillet face count changed ({base_snap['_fillet_count']} -> {cand_snap['_fillet_count']})."
        )
    if cand_snap["_chamfer_count"] != base_snap["_chamfer_count"]:
        reasons.append(
            f"Detected chamfer face count changed ({base_snap['_chamfer_count']} -> {cand_snap['_chamfer_count']})."
        )

    if not reasons:
        return None

    return {
        "event_type": "unclassified_geometry_change",
        "feature_id": "geom:unclassified_residual",
        "actual_volume_delta_mm3": round(actual_vol_delta, 4),
        "explained_cylinder_volume_delta_mm3": round(explained_vol_delta, 4),
        "residual_volume_delta_mm3": round(residual_vol, 4),
        "surface_area_delta_mm2": round(area_delta, 4),
        "changed_plane_area_count": len(changed_planes),
        "plane_area_changes": changed_planes,
        "non_hole_planes_removed": len(removed_planes),
        "non_hole_planes_added": len(added_planes),
        "reasons": reasons,
    }


def _build_reinspection_outputs(events, center_distance_changes):
    """Build advisory reinspection candidates and blocked checksheet entries from STEP events."""
    candidates = []
    checklist = []

    for idx, cd in enumerate(center_distance_changes, start=1):
        if not cd.get("is_primary_bore_pair"):
            continue
        cid = f"reinsp:center_distance:{idx}"
        candidates.append({
            "candidate_id": cid,
            "category": "bore_center_distance",
            "affected_entity_id": cd["pair_id"],
            "description": (
                f"Verify center distance between {cd['axis_a_id']} and {cd['axis_b_id']}: "
                f"{cd['before_distance_mm']} -> {cd['after_distance_mm']} mm (delta {cd['delta_mm']:+.4f} mm)."
            ),
            "before_value": cd["before_distance_mm"],
            "after_value": cd["after_distance_mm"],
            "delta": cd["delta_mm"],
            "unit": "mm",
            "suggested_method": "CMM coordinate bore-axis distance measurement",
            "tolerance": None,
            "datum_reference": None,
            "specification_ref": None,
            "approval_blocked": True,
        })
        checklist.append({
            "item_id": f"chk:{cid}",
            "candidate_id": cid,
            "affected_entity_id": cd["pair_id"],
            "check": f"Measure center distance between {cd['axis_a_id']} and {cd['axis_b_id']} (nominal {cd['after_distance_mm']} mm)",
            "unit": "mm",
            "nominal_value": cd["after_distance_mm"],
            "tolerance": None,
            "datum_reference": None,
            "status": "blocked_pending_identity_and_tolerance",
            "auto_pass_allowed": False,
        })

    for idx, ev in enumerate(events, start=1):
        etype = ev["event_type"]
        fid = ev.get("feature_id", f"geom:event_{idx}")
        cid = f"reinsp:{etype}:{idx}"

        if etype in ("hole_position_changed", "boss_position_changed"):
            movement = "axial placement and opening side" if ev.get("axial_moves") else "lateral position"
            desc = f"Verify {movement} of {fid} (3D shift {ev['center_delta_mm']} mm)."
            before_v = ev["before_center"]
            after_v = ev["after_center"]
            delta_v = ev["center_delta_mm"]
            unit = "mm"
            method = "CMM true-position / axis coordinate check"
            nominal = None
        elif etype == "hole_diameter_changed":
            desc = (
                f"Verify diameter of {fid}: "
                f"{ev['before_diameter_mm']} -> {ev['after_diameter_mm']} mm (delta {ev['delta_diameter_mm']:+.4f} mm)."
            )
            before_v = ev["before_diameter_mm"]
            after_v = ev["after_diameter_mm"]
            delta_v = ev["delta_diameter_mm"]
            unit = "mm"
            method = "Calibrated bore gage or CMM cylinder diameter check"
            nominal = ev["after_diameter_mm"]
        elif etype == "hole_depth_changed":
            desc = (
                f"Verify depth of {fid}: "
                f"{ev['before_depth_mm']} -> {ev['after_depth_mm']} mm (delta {ev['delta_depth_mm']:+.4f} mm)."
            )
            before_v = ev["before_depth_mm"]
            after_v = ev["after_depth_mm"]
            delta_v = ev["delta_depth_mm"]
            unit = "mm"
            method = "Depth micrometer or CMM depth probe"
            nominal = ev["after_depth_mm"]
        elif etype == "bolt_pattern_changed":
            desc = (
                f"Verify bolt pattern {fid}: PCD {ev.get('before_pcd_mm')} -> {ev.get('after_pcd_mm')} mm, "
                f"count {ev.get('before_count')} -> {ev.get('after_count')}."
            )
            before_v = {"pcd_mm": ev.get("before_pcd_mm"), "count": ev.get("before_count")}
            after_v = {"pcd_mm": ev.get("after_pcd_mm"), "count": ev.get("after_count")}
            delta_v = ev.get("delta_pcd_mm")
            unit = "mm"
            method = "CMM bolt-circle PCD and hole-pattern position check"
            nominal = ev.get("after_pcd_mm")
        elif etype == "unclassified_geometry_change":
            desc = "Manual engineering review and 3D scan/CMM verification of unclassified residual geometry change."
            before_v = None
            after_v = None
            delta_v = ev.get("residual_volume_delta_mm3")
            unit = "mm3"
            method = "3D CAD overlay review and CMM/optical surface inspection"
            nominal = None
        else:
            desc = f"Verify {etype.replace('_', ' ')} on {fid}."
            before_v = ev.get("before_diameter_mm")
            after_v = ev.get("after_diameter_mm")
            delta_v = None
            unit = "mm"
            method = "CMM / dimensional verification"
            nominal = after_v if isinstance(after_v, (int, float)) else None

        candidates.append({
            "candidate_id": cid,
            "category": etype,
            "affected_entity_id": fid,
            "description": desc,
            "before_value": before_v,
            "after_value": after_v,
            "delta": delta_v,
            "unit": unit,
            "suggested_method": method,
            "tolerance": None,
            "datum_reference": None,
            "specification_ref": None,
            "approval_blocked": True,
        })
        checklist.append({
            "item_id": f"chk:{cid}",
            "candidate_id": cid,
            "affected_entity_id": fid,
            "check": desc,
            "unit": unit,
            "nominal_value": nominal,
            "tolerance": None,
            "datum_reference": None,
            "status": "blocked_pending_identity_and_tolerance",
            "auto_pass_allowed": False,
        })

    return candidates, checklist


def compare_step_files(baseline_path, candidate_path):
    """Compare two STEP files directly from 3D B-Rep geometry."""
    if not baseline_path or not candidate_path:
        return _error_result(
            INVALID_STEP_GEOMETRY,
            "Both baseline_file and candidate_file are required for STEP comparison.",
            "missing_input",
        )

    try:
        init_freecad()
        import FreeCAD  # type: ignore
        import Part  # type: ignore
    except Exception:
        return _delegate_to_freecad_subprocess({
            "baseline_file": os.path.abspath(baseline_path),
            "candidate_file": os.path.abspath(candidate_path),
        })

    base_snap, base_err = _extract_step_snapshot(baseline_path, FreeCAD, Part)
    if base_err is not None:
        return base_err

    cand_snap, cand_err = _extract_step_snapshot(candidate_path, FreeCAD, Part)
    if cand_err is not None:
        return cand_err

    warnings = []
    unit_consistent = (
        base_snap["unit"] == cand_snap["unit"]
        and base_snap["unit"] != "unknown"
    )
    if base_snap["unit"] != cand_snap["unit"]:
        warnings.append(
            f"STEP unit mismatch detected (baseline={base_snap['unit']}, candidate={cand_snap['unit']}); "
            f"verify unit scaling manually."
        )
    elif base_snap["unit"] == "unknown":
        warnings.append("STEP length unit declaration could not be confirmed from file text; FreeCAD kernel mm units assumed.")

    unit_check = {
        "baseline_unit": base_snap["unit"],
        "candidate_unit": cand_snap["unit"],
        "consistent": unit_consistent,
        "kernel_unit": "mm",
    }

    frame_check, frame_warnings = _check_coordinate_frame_consistency(base_snap, cand_snap)
    warnings.extend(frame_warnings)

    part_scale = max(base_snap["_bb_diag"], cand_snap["_bb_diag"], 20.0)

    # Compare holes, bosses, and bolt patterns (even when volume/area delta == 0!)
    hole_events, hole_matches, hole_vol_delta = _compare_feature_units(
        base_snap["_hole_units"],
        cand_snap["_hole_units"],
        "hole",
        part_scale,
        HOLE_MATCH_UNMATCHED_COST,
    )
    boss_events, _, boss_vol_delta = _compare_feature_units(
        base_snap["_boss_units"],
        cand_snap["_boss_units"],
        "boss",
        part_scale,
        BOSS_MATCH_UNMATCHED_COST,
    )
    bolt_events = _compare_bolt_patterns(
        base_snap["_bolt_patterns"],
        cand_snap["_bolt_patterns"],
        part_scale,
    )
    center_distance_changes = _compute_center_distance_changes(
        base_snap["_hole_units"],
        cand_snap["_hole_units"],
        hole_matches,
        base_snap["_bolt_patterns"],
    )

    explained_vol_delta = hole_vol_delta + boss_vol_delta
    residual_event = _detect_unclassified_residual(
        base_snap, cand_snap, explained_vol_delta, bool(hole_events or boss_events)
    )

    events = []
    events.extend(hole_events)
    events.extend(boss_events)
    events.extend(bolt_events)
    if residual_event is not None:
        events.append(residual_event)

    # Global deltas (after - before)
    bb_min_d = [round(cand_snap["_bb_min"][k] - base_snap["_bb_min"][k], 4) for k in range(3)]
    bb_max_d = [round(cand_snap["_bb_max"][k] - base_snap["_bb_max"][k], 4) for k in range(3)]
    bb_size_d = [round(cand_snap["_bb_size"][k] - base_snap["_bb_size"][k], 4) for k in range(3)]
    bb_center_d = [round(cand_snap["_bb_center"][k] - base_snap["_bb_center"][k], 4) for k in range(3)]
    com_d = [round(cand_snap["_com"][k] - base_snap["_com"][k], 4) for k in range(3)]

    deltas = {
        "volume_mm3": round(cand_snap["_volume"] - base_snap["_volume"], 4),
        "surface_area_mm2": round(cand_snap["_area"] - base_snap["_area"], 4),
        "face_count": cand_snap["metrics"]["face_count"] - base_snap["metrics"]["face_count"],
        "solid_count": cand_snap["metrics"]["solid_count"] - base_snap["metrics"]["solid_count"],
        "bounding_box_min_mm": bb_min_d,
        "bounding_box_max_mm": bb_max_d,
        "bounding_box_size_mm": bb_size_d,
        "bounding_box_center_mm": bb_center_d,
        "center_of_mass_mm": com_d,
        "center_of_mass_shift_mm": round(_vec_norm(_vec_sub(cand_snap["_com"], base_snap["_com"])), 4),
    }

    reinspection_candidates, checklist = _build_reinspection_outputs(events, center_distance_changes)
    geometry_change_count = len(events)
    reinspection_required = geometry_change_count > 0 or len(center_distance_changes) > 0

    return {
        "success": True,
        "analysis_source": "step_brep_diff",
        "unit_check": unit_check,
        "coordinate_frame_check": frame_check,
        "baseline": {
            **base_snap["metrics"],
            "hole_axis_count": len(base_snap["_hole_units"]),
            "boss_axis_count": len(base_snap["_boss_units"]),
            "bolt_pattern_count": len(base_snap["_bolt_patterns"]),
            "surface_types": base_snap["_surface_types"],
            "hole_axes": [_public_unit(u) for u in base_snap["_hole_units"]],
        },
        "candidate": {
            **cand_snap["metrics"],
            "hole_axis_count": len(cand_snap["_hole_units"]),
            "boss_axis_count": len(cand_snap["_boss_units"]),
            "bolt_pattern_count": len(cand_snap["_bolt_patterns"]),
            "surface_types": cand_snap["_surface_types"],
            "hole_axes": [_public_unit(u) for u in cand_snap["_hole_units"]],
        },
        "deltas": deltas,
        "events": events,
        "center_distance_changes": center_distance_changes,
        "geometry_change_count": geometry_change_count,
        "reinspection_required": reinspection_required,
        "reinspection_candidates": reinspection_candidates,
        "checklist": checklist,
        "approval_blocked": True,
        "auto_pass_blocked": True,
        "blocking_reasons": [
            "part_identity_not_present_in_step_geometry",
            "revision_identity_not_present_in_step_geometry",
            "tolerance_and_datum_authority_not_present_in_step_geometry",
        ],
        "warnings": warnings,
    }


def _parse_cli_args(argv):
    args = [a for a in argv if a]
    baseline = None
    candidate = None
    i = 0
    while i < len(args):
        tok = args[i]
        if tok in ("--baseline", "--baseline-step") and i + 1 < len(args):
            baseline = args[i + 1]
            i += 2
            continue
        if tok in ("--candidate", "--candidate-step") and i + 1 < len(args):
            candidate = args[i + 1]
            i += 2
            continue
        if not tok.startswith("-"):
            if baseline is None:
                baseline = tok
            elif candidate is None:
                candidate = tok
        i += 1
    return baseline, candidate


def main():
    script_real = os.path.realpath(__file__)
    raw_args = []
    if len(sys.argv) > 1:
        if os.path.realpath(sys.argv[1]) == script_real:
            raw_args = sys.argv[2:]
        else:
            raw_args = sys.argv[1:]

    cli_base, cli_cand = _parse_cli_args(raw_args)
    if cli_base and cli_cand:
        baseline_file = cli_base
        candidate_file = cli_cand
    else:
        try:
            payload = read_input()
        except Exception as exc:
            respond_error("Failed to parse input JSON", str(exc))
            return
        baseline_file = payload.get("baseline_file") or payload.get("baseline_step")
        candidate_file = payload.get("candidate_file") or payload.get("candidate_step")
        if not baseline_file or not candidate_file:
            respond_error(
                "Both 'baseline_file' and 'candidate_file' are required in input",
                code=INVALID_STEP_GEOMETRY,
            )
            return

    try:
        result = compare_step_files(baseline_file, candidate_file)
    except Exception as exc:
        respond_error(
            f"Failed to compare STEP files: {exc}",
            details=traceback.format_exc()[-4000:] or str(exc),
            code=INVALID_STEP_GEOMETRY,
        )
        return

    if not result.get("success", False):
        respond_error(
            result.get("error", "STEP comparison failed"),
            details=result.get("details"),
            code=result.get("code"),
        )
        return

    sys.stdout.write("\n")
    json.dump(result, sys.stdout, indent=2)
    sys.stdout.write("\n")
    sys.stdout.flush()


# FreeCADCmd executes scripts under their stem name, not __main__.
if __name__ == "__main__" or (
    len(sys.argv) > 1
    and os.path.realpath(sys.argv[1]) == os.path.realpath(__file__)
):
    main()
