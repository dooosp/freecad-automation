#!/usr/bin/env python3
"""Standalone 3D B-Rep DFM Analyzer (DFM-01 through DFM-06).

Analyzes a real STEP (.step/.stp), FCStd (.fcstd final solid target), or
in-memory FreeCAD Part.Shape directly without requiring a TOML recipe.

Shares validated A2/A3 geometry extraction (`step_feature_detector.py`) and
process constraint tables / actionable issue schema (`dfm_checker.py`).

Input (JSON via stdin, or CLI path argument):
  {
    "file": "/path/to/model.step",
    "manufacturing": { "process": "machining", "access_axis": [0, 0, 1] },
    "rule_profile": { ... },
    "shop_profile": { ... }
  }
"""

import json
import math
import os
import subprocess
import sys
import traceback

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from _bootstrap import init_freecad, read_input, respond, respond_error
from dfm_checker import (
    DFMCheck,
    LEGACY_SCORE_IMPACT,
    PROCESS_CONSTRAINTS,
    _build_context_checks,
    _build_issue,
    _build_legacy_check,
    _material_name,
    _profile_process_constraints,
    _summarize_top_fixes,
)
from step_feature_detector import (
    FREECAD_RUNTIME_UNAVAILABLE,
    INVALID_STEP_GEOMETRY,
    OCCT_LINEAR_TOL_MM,
    _angle_between_unit_vectors_deg,
    _axes_collinear,
    _bbox_lower_bound_distance,
    _build_face_edge_adjacency,
    _canonicalize_axis,
    _collect_shape_sample_points,
    _error_result,
    _find_owning_solid_index,
    _normalize_vec,
    _orthonormal_basis,
    _point_to_line_distance_3d,
    _sample_shared_edge_normals,
    _sample_valid_face_uv_points,
    _shape_principal_axes_and_extents,
    _vec_add,
    _vec_cross,
    _vec_dot,
    _vec_norm,
    _vec_scale,
    _vec_sub,
    _vec_tuple,
    detect_bolt_patterns,
    detect_fillets_chamfers,
    extract_cylinders_from_step,
    find_central_bore,
    summarize_surface_types,
    validate_step_shape,
)


SUPPORTED_BREP_EXTENSIONS = (".step", ".stp", ".fcstd")
UNSUPPORTED_GEOMETRY = "UNSUPPORTED_GEOMETRY"

# Pre-defined B-Rep DFM geometric tolerances (mm / deg)
CONCAVE_CORNER_MIN_DEG = 75.0
CONCAVE_CORNER_MAX_DEG = 105.0
CONCAVE_CORNER_MIN_EDGE_LEN_MM = 0.5
INTERSECTING_HOLE_DIST_TOL_MM = 1e-2
COAXIAL_GROUP_ANGLE_TOL_DEG = 2.0
COAXIAL_GROUP_DIST_TOL_MM = 0.25
RAY_OCCLUSION_MIN_HIT_MM = 0.05
FREEFORM_SURFACE_TYPES = frozenset({"BSplineSurface", "BezierSurface", "OffsetSurface", "SurfaceOfExtrusion", "SurfaceOfRevolution"})
FREEFORM_WARN_AREA_RATIO = 0.15

DFM01_SCOPE_LIMITATION = (
    "DFM-01 measures hole-to-wall minimum material thickness from confirmed cylindrical holes "
    "to non-adjacent outer/pocket faces via B-Rep distToShape; it does not prove global minimum "
    "wall thickness across arbitrary non-hole webs or freeform regions."
)


def _resolve_freecad_cli_binary():
    """Find an executable FreeCADCmd binary for plain-Python subprocess delegation."""
    disable_defaults = os.environ.get("FCAD_DISABLE_DEFAULT_FREECAD_PATHS") == "1"
    for env_key in ("FREECAD_BIN", "FREECAD_CMD"):
        candidate = os.environ.get(env_key)
        if candidate:
            if os.access(candidate, os.X_OK):
                return candidate
            # Explicit override pointing to an invalid path must fail closed.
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
            "FreeCAD runtime is unavailable for 3D B-Rep DFM analysis.",
            "Neither in-process FreeCAD Python bindings nor an executable FreeCADCmd binary was found.",
        )
    try:
        proc = subprocess.run(
            [fc_bin, os.path.abspath(__file__)],
            input=json.dumps(payload),
            capture_output=True,
            text=True,
            timeout=120,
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


def _resolve_constraints(config):
    mfg = config.get("manufacturing") or {}
    requested_process = mfg.get("process", "machining")
    resolved_process = requested_process if requested_process in PROCESS_CONSTRAINTS else "machining"
    constraints = dict(PROCESS_CONSTRAINTS.get(requested_process, PROCESS_CONSTRAINTS["machining"]))

    profile_constraints = _profile_process_constraints(config, requested_process)
    if profile_constraints:
        constraints.update(profile_constraints)

    shop_profile = config.get("shop_profile")
    if shop_profile:
        proc_caps = (shop_profile.get("process_capabilities") or {}).get(requested_process, {})
        if proc_caps.get("min_wall_thickness_mm"):
            constraints["min_wall"] = proc_caps["min_wall_thickness_mm"]
        if proc_caps.get("max_drill_ratio"):
            constraints["max_drill_ratio"] = proc_caps["max_drill_ratio"]
        if proc_caps.get("hole_edge_factor"):
            constraints["hole_edge_factor"] = proc_caps["hole_edge_factor"]
        if proc_caps.get("hole_spacing_factor"):
            constraints["hole_spacing_factor"] = proc_caps["hole_spacing_factor"]

        tool_constraints = shop_profile.get("tool_constraints") or {}
        if tool_constraints.get("min_tool_diameter_mm"):
            constraints["min_tool_diameter"] = tool_constraints["min_tool_diameter_mm"]
        if tool_constraints.get("max_drill_depth_mm"):
            constraints["max_drill_depth"] = tool_constraints["max_drill_depth_mm"]
        if tool_constraints.get("min_internal_radius_mm"):
            constraints["min_internal_radius"] = tool_constraints["min_internal_radius_mm"]

    min_wall_override = mfg.get("min_wall_override", 0)
    if min_wall_override and min_wall_override > 0:
        constraints["min_wall"] = min_wall_override

    return requested_process, resolved_process, constraints


def _parse_access_axis(config):
    mfg = config.get("manufacturing") or {}
    raw = mfg.get("access_axis", config.get("access_axis"))
    if raw is None:
        return None
    if isinstance(raw, str):
        parts = [p.strip() for p in raw.split(",") if p.strip()]
        if len(parts) != 3:
            return None
        try:
            vec = (float(parts[0]), float(parts[1]), float(parts[2]))
        except ValueError:
            return None
        return _normalize_vec(vec)
    if isinstance(raw, (list, tuple)) and len(raw) == 3:
        try:
            vec = (float(raw[0]), float(raw[1]), float(raw[2]))
        except (TypeError, ValueError):
            return None
        return _normalize_vec(vec)
    return None


def _load_fcstd_final_shape(filepath, FreeCAD, Part, target_name=None):
    """Select the final solid target from an FCStd document without counting intermediate Boolean tools."""
    doc = FreeCAD.openDocument(filepath)
    try:
        shape_objs = []
        for obj in doc.Objects:
            sh = getattr(obj, "Shape", None)
            if sh is None:
                continue
            try:
                if sh.isNull() or not getattr(sh, "Solids", None) or float(sh.Volume) <= 0.0:
                    continue
            except Exception:
                continue
            shape_objs.append(obj)

        if not shape_objs:
            return None, _error_result(
                INVALID_STEP_GEOMETRY,
                f"No valid solid shape found in FCStd file: {filepath}",
                "no_solids",
            )

        shape_obj_names = {obj.Name for obj in shape_objs}

        # Exclude objects owned inside a PartDesign::Body when the Body itself is present.
        body_children = set()
        for obj in shape_objs:
            if getattr(obj, "TypeId", "") == "PartDesign::Body":
                for child in getattr(obj, "Group", []) or []:
                    body_children.add(child.Name)

        # Exclude intermediate Boolean/feature inputs consumed by a downstream Shape object.
        leaf_objs = []
        for obj in shape_objs:
            if obj.Name in body_children:
                continue
            consumed = any(
                getattr(parent, "Name", None) in shape_obj_names and getattr(parent, "Name", None) != obj.Name
                for parent in (getattr(obj, "InList", []) or [])
            )
            if not consumed:
                leaf_objs.append(obj)

        candidates = leaf_objs if leaf_objs else shape_objs

        if target_name:
            for obj in candidates:
                if obj.Name == target_name or getattr(obj, "Label", None) == target_name:
                    return obj.Shape.copy(), None

        if len(candidates) == 1:
            return candidates[0].Shape.copy(), None

        # Multiple independent top-level leaf solids: preserve all as a compound so multi-solid check fires honestly.
        compound = Part.makeCompound([obj.Shape.copy() for obj in candidates])
        return compound, None
    finally:
        try:
            FreeCAD.closeDocument(doc.Name)
        except Exception:
            pass


def _hole_feature_id(hole):
    return f"hole_f{hole['index']}"


def _hole_descriptor(hole):
    c = hole["center"]
    a = hole["axis"]
    return (
        f"{_hole_feature_id(hole)} "
        f"(D={hole['diameter']:.1f}mm, axis=[{a[0]:.3g},{a[1]:.3g},{a[2]:.3g}], "
        f"center=[{c[0]:.1f},{c[1]:.1f},{c[2]:.1f}])"
    )


def _hole_target_payload(hole):
    return {
        "feature_id": _hole_feature_id(hole),
        "face_indices": list(hole.get("face_indices", [hole["index"]])),
        "diameter_mm": hole["diameter"],
        "effective_length_mm": hole["height"],
        "axis": list(hole["axis"]),
        "center_mm": list(hole["center"]),
    }


def _group_coaxial_holes(confirmed_holes, face_to_solid):
    """Group coaxial confirmed internal holes in the same solid and identify counterbore entry seats."""
    cos_tol = math.cos(math.radians(COAXIAL_GROUP_ANGLE_TOL_DEG))
    groups = []  # each: {"axis": vec, "origin": vec, "solid_idx": int, "holes": [hole, ...]}

    for hole in confirmed_holes:
        s_idx = face_to_solid.get(hole["index"])
        ax = _canonicalize_axis(tuple(hole["axis"]))
        c3 = tuple(hole["center"])
        r = float(hole["radius"])
        placed = False
        for grp in groups:
            if grp["solid_idx"] != s_idx:
                continue
            if abs(_vec_dot(ax, grp["axis"])) < cos_tol:
                continue
            max_r = max(r, max(float(h["radius"]) for h in grp["holes"]))
            perp = _point_to_line_distance_3d(c3, grp["origin"], grp["axis"])
            if perp <= max(COAXIAL_GROUP_DIST_TOL_MM, 0.05 * max_r):
                grp["holes"].append(hole)
                placed = True
                break
        if not placed:
            groups.append({"axis": ax, "origin": c3, "solid_idx": s_idx, "holes": [hole]})

    hole_to_group = {}
    counterbore_hole_ids = set()

    for gid, grp in enumerate(groups):
        grp["group_id"] = gid
        for h in grp["holes"]:
            hole_to_group[h["index"]] = gid
        if len(grp["holes"]) < 2:
            continue
        # Within a coaxial bore assembly, a larger-radius segment with shorter axial height
        # than a coaxial smaller-radius hole is a counterbore / bearing seat.
        for h in grp["holes"]:
            r_h = float(h["radius"])
            len_h = float(h["height"])
            for other in grp["holes"]:
                if other["index"] == h["index"]:
                    continue
                if r_h > float(other["radius"]) + 0.1 and len_h < float(other["height"]) - 0.1:
                    counterbore_hole_ids.add(h["index"])
                    break

    return groups, hole_to_group, counterbore_hole_ids


def _verify_solid_material_segment(owner, p_a, p_b, ref_axis, ref_center, ref_height, FreeCAD):
    """Verify continuous solid material between closest points p_a and p_b.

    Handles boundary points returned by distToShape on parallel faces by nudging
    slightly along ref_axis toward ref_center while still rejecting open air gaps.
    """
    dist = _vec_norm(_vec_sub(p_b, p_a))
    if dist <= OCCT_LINEAR_TOL_MM:
        return False
    inside_tol = min(1e-4, dist * 0.05)
    axial_to_center = _vec_dot(_vec_sub(ref_center, p_a), ref_axis)
    nudge_mag = min(0.5, 0.1 * max(ref_height, 0.1), 0.25 * dist)
    nudge_vec = (
        _vec_scale(ref_axis, nudge_mag if axial_to_center >= 0 else -nudge_mag)
        if abs(axial_to_center) > 1e-4
        else (0.0, 0.0, 0.0)
    )
    for frac in (0.25, 0.5, 0.75):
        probe = _vec_add(p_a, _vec_scale(_vec_sub(p_b, p_a), frac))
        try:
            if owner.isInside(FreeCAD.Vector(*probe), inside_tol, False):
                continue
            if owner.isInside(FreeCAD.Vector(*probe), inside_tol, True):
                if _vec_norm(nudge_vec) > 1e-6:
                    nudged = _vec_add(probe, nudge_vec)
                    if owner.isInside(FreeCAD.Vector(*nudged), inside_tol, False):
                        continue
            return False
        except Exception:
            return False
    return True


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


def _measure_hole_to_outer_wall(
    hole,
    faces,
    face_bboxes,
    owner,
    owner_fids,
    face_neighbors,
    confirmed_hole_fids,
    same_coaxial_fids,
    cavity_cap_fids,
    chamfer_fids,
    FreeCAD,
):
    """Find nearest verified solid outer/pocket wall for a single confirmed internal hole.

    Excludes:
    - the hole's own faces and directly adjacent faces (entry/exit caps, blind bottoms, countersinks),
    - all faces belonging to the same coaxial stepped bore,
    - other confirmed holes and hole-cavity caps/shoulders,
    - rim edge-break chamfers directly touching the hole's entry/exit cap faces.
    """
    hole_fids = list(hole.get("face_indices", [hole["index"]]))
    hole_axis = _canonicalize_axis(tuple(hole["axis"]))
    hole_center = tuple(hole["center"])
    hole_height = float(hole.get("height", 0.0))

    direct_adj = set(hole_fids)
    for fid in hole_fids:
        for nb_idx, _ in face_neighbors.get(fid, []):
            direct_adj.add(nb_idx)

    # Rim chamfers touching the hole's entry/exit cap planes are edge-breaks, not primary structural walls.
    rim_chamfers = set()
    for cap_fid in direct_adj:
        if cap_fid in hole_fids:
            continue
        for nb_idx, _ in face_neighbors.get(cap_fid, []):
            if nb_idx in chamfer_fids:
                rim_chamfers.add(nb_idx)

    excluded = direct_adj | same_coaxial_fids | confirmed_hole_fids | cavity_cap_fids | rim_chamfers

    best = None
    candidates = sorted(
        (min(_bbox_lower_bound_distance(face_bboxes[fid], face_bboxes[i]) for fid in hole_fids), i)
        for i in owner_fids if i not in excluded
    )
    for min_bb, other_idx in candidates:
        current_cap = best["distance_mm"] if best is not None else float("inf")
        if min_bb >= current_cap:
            break

        other_face = faces[other_idx]
        min_dist = float("inf")
        best_pts = None
        for fid in hole_fids:
            try:
                d, sol_pts, _ = faces[fid].distToShape(other_face)
                if d < min_dist and sol_pts:
                    min_dist = float(d)
                    best_pts = sol_pts[0]
            except Exception:
                continue

        if best_pts is None or min_dist <= OCCT_LINEAR_TOL_MM or min_dist >= current_cap:
            continue

        p_h = _vec_tuple(best_pts[0])
        p_w = _vec_tuple(best_pts[1])
        dir_u = _normalize_vec(_vec_sub(p_w, p_h))
        if dir_u is None:
            continue
        # Lateral/radial wall clearance perpendicular to the hole axis.
        if abs(_vec_dot(dir_u, hole_axis)) >= 0.5:
            continue

        if not _verify_solid_material_segment(owner, p_h, p_w, hole_axis, hole_center, hole_height, FreeCAD):
            continue

        best = {
            "wall_face_index": other_idx,
            "wall_surface_type": type(other_face.Surface).__name__,
            "distance_mm": min_dist,
            "hole_point": p_h,
            "wall_point": p_w,
            "material_verified": True,
        }

    return best


def _check_brep_dfm01_and_dfm02(
    confirmed_holes,
    faces,
    face_bboxes,
    solids,
    face_to_solid,
    solid_to_fids,
    face_neighbors,
    coaxial_groups,
    hole_to_group,
    counterbore_hole_ids,
    central_bore_index,
    cavity_cap_fids,
    chamfer_fids,
    constraints,
    FreeCAD,
):
    """DFM-01 (hole-to-wall minimum thickness) and DFM-02 (hole-to-edge margin)."""
    checks = []
    min_wall = float(constraints["min_wall"])
    edge_factor = float(constraints["hole_edge_factor"])

    group_fids = {}
    for grp in coaxial_groups:
        fids = set()
        for h in grp["holes"]:
            fids.update(h.get("face_indices", [h["index"]]))
            for fid in h.get("face_indices", [h["index"]]):
                for nb_idx, _ in face_neighbors.get(fid, []):
                    if nb_idx in cavity_cap_fids:
                        fids.add(nb_idx)
        group_fids[grp["group_id"]] = fids

    confirmed_hole_fids = {
        fid for h in confirmed_holes for fid in h.get("face_indices", [h["index"]])
    }

    wall_measurements = {}

    for hole in confirmed_holes:
        s_idx = face_to_solid.get(hole["index"])
        if s_idx is None:
            continue
        owner = solids[s_idx]
        gid = hole_to_group[hole["index"]]
        wall_info = _measure_hole_to_outer_wall(
            hole,
            faces,
            face_bboxes,
            owner,
            solid_to_fids[s_idx],
            face_neighbors,
            confirmed_hole_fids,
            group_fids[gid],
            cavity_cap_fids,
            chamfer_fids,
            FreeCAD,
        )
        if wall_info is None:
            continue

        wall_measurements[hole["index"]] = wall_info
        dist = wall_info["distance_mm"]
        feat_id = _hole_feature_id(hole)
        desc = _hole_descriptor(hole)
        closest = {
            "from": [round(x, 3) for x in wall_info["hole_point"]],
            "to": [round(x, 3) for x in wall_info["wall_point"]],
        }
        common_ev = {
            "method": "brep_distToShape_material_verified",
            "unit": "mm",
            "target": _hole_target_payload(hole),
            "wall_face_index": wall_info["wall_face_index"],
            "wall_surface_type": wall_info["wall_surface_type"],
            "closest_points_mm": closest,
            "material_verified": True,
            "scope_note": DFM01_SCOPE_LIMITATION,
        }

        # --- DFM-01: Hole-to-wall minimum thickness ---
        if dist < min_wall - 1e-6:
            deficit = min_wall - dist
            checks.append(DFMCheck(
                "DFM-01",
                "error",
                f"Wall thickness {dist:.1f}mm < min {min_wall:.1f}mm between {desc} and wall face #{wall_info['wall_face_index']}",
                feature=feat_id,
                recommendation=(
                    f"Increase wall thickness by at least {deficit:.1f} mm between {feat_id} and face #{wall_info['wall_face_index']} "
                    f"(move hole inward, reduce diameter, or thicken the local wall to >= {min_wall:.1f} mm)."
                ),
                feature_type="hole",
                actual_value=dist,
                actual_unit="mm",
                required_value=min_wall,
                required_unit="mm",
                delta=dist - min_wall,
                confidence="high",
                evidence={
                    **common_ev,
                    "measurement": "wall_thickness",
                    "measured_value": round(dist, 3),
                    "threshold_value": round(min_wall, 3),
                    "delta": round(dist - min_wall, 3),
                    "confidence": "high",
                },
            ))
        elif dist < min_wall * 1.5 - 1e-6:
            preferred = min_wall * 1.5
            improvement = preferred - dist
            checks.append(DFMCheck(
                "DFM-01",
                "warning",
                f"Wall thickness {dist:.1f}mm is marginal (min {min_wall:.1f}mm, preferred {preferred:.1f}mm) at {desc}",
                feature=feat_id,
                recommendation=(
                    f"Increase wall thickness by at least {improvement:.1f} mm to reach the preferred "
                    f"{preferred:.1f} mm margin at {feat_id}."
                ),
                feature_type="hole",
                actual_value=dist,
                actual_unit="mm",
                required_value=preferred,
                required_unit="mm",
                delta=dist - preferred,
                confidence="high",
                evidence={
                    **common_ev,
                    "measurement": "wall_thickness",
                    "measured_value": round(dist, 3),
                    "threshold_value": round(preferred, 3),
                    "delta": round(dist - preferred, 3),
                    "confidence": "high",
                },
            ))

        # --- DFM-02: Hole-to-edge distance (skips coaxial counterbore entry seats and central bore) ---
        if hole["index"] in counterbore_hole_ids:
            continue
        if central_bore_index is not None and hole["index"] == central_bore_index:
            continue

        req_edge = edge_factor * float(hole["diameter"])
        if dist < req_edge - 1e-6:
            deficit = req_edge - dist
            checks.append(DFMCheck(
                "DFM-02",
                "error",
                f"Hole {desc} edge distance {dist:.1f}mm < required {req_edge:.1f}mm ({edge_factor:g}x dia {hole['diameter']:.1f}mm)",
                feature=feat_id,
                recommendation=(
                    f"Increase edge clearance at {feat_id} by at least {deficit:.1f} mm (to >= {req_edge:.1f} mm) "
                    f"by shifting the hole away from wall face #{wall_info['wall_face_index']} or widening the local flange."
                ),
                feature_type="hole",
                actual_value=dist,
                actual_unit="mm",
                required_value=req_edge,
                required_unit="mm",
                delta=dist - req_edge,
                confidence="high",
                evidence={
                    "measurement": "hole_edge_distance",
                    "method": "brep_distToShape_material_verified",
                    "unit": "mm",
                    "target": _hole_target_payload(hole),
                    "wall_face_index": wall_info["wall_face_index"],
                    "wall_surface_type": wall_info["wall_surface_type"],
                    "closest_points_mm": closest,
                    "material_verified": True,
                    "edge_distance_mm": round(dist, 3),
                    "required_mm": round(req_edge, 3),
                    "measured_value": round(dist, 3),
                    "threshold_value": round(req_edge, 3),
                    "delta": round(dist - req_edge, 3),
                    "diameter_mm": hole["diameter"],
                    "confidence": "high",
                },
            ))

    return checks, wall_measurements


def _check_brep_dfm03(
    confirmed_holes,
    faces,
    face_bboxes,
    solids,
    face_to_solid,
    face_neighbors,
    hole_to_group,
    constraints,
    FreeCAD,
):
    """DFM-03: Non-coaxial hole-to-hole remaining material spacing, distinguishing intersecting holes."""
    # Report the thinnest verified web once per distinct pair of axes. A
    # larger seat is part of the same drill, but can be closest to another
    # drill. Keep intersections separate from remaining material warnings.
    findings = {}
    spacing_factor = float(constraints["hole_spacing_factor"])

    n = len(confirmed_holes)
    for i in range(n):
        h1 = confirmed_holes[i]
        s1 = face_to_solid.get(h1["index"])
        if s1 is None:
            continue

        for j in range(i + 1, n):
            h2 = confirmed_holes[j]
            if face_to_solid.get(h2["index"]) != s1:
                continue
            # Never treat coaxial step segments as two separate holes.
            if hole_to_group[h1["index"]] == hole_to_group[h2["index"]]:
                continue
            pair = tuple(sorted((hole_to_group[h1["index"]], hole_to_group[h2["index"]])))

            fids1 = list(h1.get("face_indices", [h1["index"]]))
            fids2 = list(h2.get("face_indices", [h2["index"]]))
            ref_dia = min(float(h1["diameter"]), float(h2["diameter"]))
            min_spacing = spacing_factor * ref_dia

            # Check direct shared edge (intersecting holes) before distToShape.
            shares_edge = False
            for fid1 in fids1:
                nbs = {nb for nb, _ in face_neighbors.get(fid1, [])}
                if any(fid2 in nbs for fid2 in fids2):
                    shares_edge = True
                    break

            if not shares_edge:
                bb_lb = min(
                    _bbox_lower_bound_distance(face_bboxes[a], face_bboxes[b])
                    for a in fids1
                    for b in fids2
                )
                if bb_lb >= min_spacing:
                    continue

            min_dist = float("inf")
            best_pts = None
            for a in fids1:
                for b in fids2:
                    try:
                        d, sol_pts, _ = faces[a].distToShape(faces[b])
                        if d < min_dist and sol_pts:
                            min_dist = float(d)
                            best_pts = sol_pts[0]
                    except Exception:
                        continue

            if best_pts is None:
                continue

            p1 = _vec_tuple(best_pts[0])
            p2 = _vec_tuple(best_pts[1])
            pair_id = f"{_hole_feature_id(h1)},{_hole_feature_id(h2)}"
            closest = {
                "from": [round(x, 3) for x in p1],
                "to": [round(x, 3) for x in p2],
            }

            if shares_edge or min_dist <= INTERSECTING_HOLE_DIST_TOL_MM:
                findings[pair, "intersection"] = DFMCheck(
                    "DFM-03",
                    "info",
                    f"Intersecting holes detected between {_hole_descriptor(h1)} and {_hole_descriptor(h2)} (dist={min_dist:.3f}mm); check intersection burrs and drill sequence",
                    feature=pair_id,
                    recommendation=(
                        f"Confirm the intersection between {_hole_feature_id(h1)} and {_hole_feature_id(h2)} is intentional "
                        f"and plan deburring / pilot-hole drilling order."
                    ),
                    feature_type="hole_pair",
                    actual_value=0.0 if shares_edge else min_dist,
                    actual_unit="mm",
                    required_value=min_spacing,
                    required_unit="mm",
                    delta=0.0,
                    confidence="high",
                    evidence={
                        "measurement": "hole_spacing",
                        "method": "brep_distToShape_intersection_check",
                        "unit": "mm",
                        "interaction_kind": "intersecting_holes",
                        "targets": [_hole_target_payload(h1), _hole_target_payload(h2)],
                        "closest_points_mm": closest,
                        "measured_value": round(0.0 if shares_edge else min_dist, 3),
                        "threshold_value": round(min_spacing, 3),
                        "delta": 0.0,
                        "confidence": "high",
                    },
                )
                continue

            if min_dist >= min_spacing - 1e-6:
                continue
            prior = findings.get((pair, "web"))
            if prior is not None and prior.actual_value <= min_dist:
                continue

            # Verify actual solid material remaining between the two holes (reject air gaps across slots/channels).
            owner = solids[s1]
            ax1 = _canonicalize_axis(tuple(h1["axis"]))
            mat_ok = _verify_solid_material_segment(
                owner, p1, p2, ax1, tuple(h1["center"]), float(h1.get("height", 0.0)), FreeCAD
            )
            if not mat_ok:
                continue

            deficit = min_spacing - min_dist
            findings[pair, "web"] = DFMCheck(
                "DFM-03",
                "warning",
                f"Hole spacing {min_dist:.1f}mm between {_hole_descriptor(h1)} and {_hole_descriptor(h2)} < recommended {min_spacing:.1f}mm ({spacing_factor:g}x dia {ref_dia:.1f}mm)",
                feature=pair_id,
                recommendation=(
                    f"Increase the solid ligament between {_hole_feature_id(h1)} and {_hole_feature_id(h2)} "
                    f"by at least {deficit:.1f} mm to reach {min_spacing:.1f} mm."
                ),
                feature_type="hole_pair",
                actual_value=min_dist,
                actual_unit="mm",
                required_value=min_spacing,
                required_unit="mm",
                delta=min_dist - min_spacing,
                confidence="high",
                evidence={
                    "measurement": "hole_spacing",
                    "method": "brep_distToShape_material_verified",
                    "unit": "mm",
                    "interaction_kind": "near_non_intersecting",
                    "material_verified": True,
                    "targets": [_hole_target_payload(h1), _hole_target_payload(h2)],
                    "closest_points_mm": closest,
                    "edge_gap_mm": round(min_dist, 3),
                    "required_mm": round(min_spacing, 3),
                    "measured_value": round(min_dist, 3),
                    "threshold_value": round(min_spacing, 3),
                    "delta": round(min_dist - min_spacing, 3),
                    "confidence": "high",
                },
            )

    return list(findings.values())


def _face_inward_tangent_from_edge(face, edge, t_mid, midpoint, face_normal, FreeCAD):
    """Find unit tangent vector lying in planar face pointing inward from shared edge."""
    try:
        edge_dir = _normalize_vec(_vec_tuple(edge.tangentAt(t_mid)))
    except Exception:
        return None
    if edge_dir is None:
        return None
    cand = _normalize_vec(_vec_cross(face_normal, edge_dir))
    if cand is None:
        return None

    for eps in (0.1, 0.02, 0.005):
        p_pos = _vec_add(midpoint, _vec_scale(cand, eps))
        p_neg = _vec_sub(midpoint, _vec_scale(cand, eps))
        try:
            in_pos = bool(face.isInside(FreeCAD.Vector(*p_pos), 1e-4, True))
            in_neg = bool(face.isInside(FreeCAD.Vector(*p_neg), 1e-4, True))
        except Exception:
            continue
        if in_pos and not in_neg:
            return cand
        if in_neg and not in_pos:
            return _vec_scale(cand, -1.0)
    return None


def _check_brep_dfm04(shape, faces, solids, face_to_solid, face_neighbors, FreeCAD):
    """DFM-04: Detect sharp concave 75-105 deg planar-planar internal edges with material-side verification.

    Excludes convex exterior edges and filleted/chamfered corners.
    """
    seen_pairs = set()
    concave_edges = []

    for f1_idx, face1 in enumerate(faces):
        if type(face1.Surface).__name__ != "Plane":
            continue
        s_idx = face_to_solid.get(f1_idx)
        if s_idx is None:
            continue
        owner = solids[s_idx]

        for f2_idx, edge in face_neighbors.get(f1_idx, []):
            if f2_idx <= f1_idx:
                continue
            face2 = faces[f2_idx]
            if type(face2.Surface).__name__ != "Plane":
                continue
            if face_to_solid.get(f2_idx) != s_idx:
                continue
            elen = float(getattr(edge, "Length", 0.0))
            if elen < CONCAVE_CORNER_MIN_EDGE_LEN_MM:
                continue
            # Only inspect straight planar intersection edges.
            if type(getattr(edge, "Curve", None)).__name__ != "Line":
                continue

            try:
                t0, t1 = float(edge.FirstParameter), float(edge.LastParameter)
                t_mid = (t0 + t1) * 0.5
                mid = _vec_tuple(edge.valueAt(t_mid))
            except Exception:
                continue

            pair_key = (f1_idx, f2_idx, round(mid[0], 2), round(mid[1], 2), round(mid[2], 2))
            if pair_key in seen_pairs:
                continue
            seen_pairs.add(pair_key)

            stats = _sample_shared_edge_normals(face1, face2, edge)
            if stats is None:
                continue
            alpha = stats["avg_angle_deg"]
            if not (CONCAVE_CORNER_MIN_DEG <= alpha <= CONCAVE_CORNER_MAX_DEG):
                continue

            mid_sample = stats["samples"][len(stats["samples"]) // 2]
            n1 = mid_sample[1]
            n2 = mid_sample[2]

            tan1 = _face_inward_tangent_from_edge(face1, edge, t_mid, mid, n1, FreeCAD)
            tan2 = _face_inward_tangent_from_edge(face2, edge, t_mid, mid, n2, FreeCAD)
            if tan1 is None or tan2 is None:
                continue

            # Vector concavity check: concave internal corner folds faces toward each other's outward normals.
            if _vec_dot(tan1, n2) <= 0.2 or _vec_dot(tan2, n1) <= 0.2:
                continue

            # Independent 3D solid material-side cross-check:
            # - air wedge between the two faces (mid + eps * normalize(tan1 + tan2)) is OUTSIDE solid
            # - solid material behind both walls (mid + eps * normalize(n1 - n2) & mid + eps * normalize(n2 - n1)) is INSIDE solid
            bisect_air = _normalize_vec(_vec_add(tan1, tan2))
            side_mat1 = _normalize_vec(_vec_sub(n1, n2))
            side_mat2 = _normalize_vec(_vec_sub(n2, n1))
            if bisect_air is None or side_mat1 is None or side_mat2 is None:
                continue

            material_concave = False
            for eps in (min(0.2, 0.1 * elen), min(0.05, 0.05 * elen), 0.01):
                if eps <= 1e-4:
                    continue
                tol = min(1e-5, eps * 0.05)
                try:
                    p_air = FreeCAD.Vector(*_vec_add(mid, _vec_scale(bisect_air, eps)))
                    p_m1 = FreeCAD.Vector(*_vec_add(mid, _vec_scale(side_mat1, eps)))
                    p_m2 = FreeCAD.Vector(*_vec_add(mid, _vec_scale(side_mat2, eps)))
                    in_air = bool(owner.isInside(p_air, tol, False))
                    in_m1 = bool(owner.isInside(p_m1, tol, False))
                    in_m2 = bool(owner.isInside(p_m2, tol, False))
                except Exception:
                    continue
                if (not in_air) and in_m1 and in_m2:
                    material_concave = True
                    break

            if not material_concave:
                continue

            concave_edges.append({
                "face_indices": [f1_idx, f2_idx],
                "dihedral_angle_deg": round(alpha, 2),
                "length_mm": round(elen, 3),
                "midpoint_mm": [round(mid[0], 3), round(mid[1], 3), round(mid[2], 3)],
                "material_verified": True,
            })

    if not concave_edges:
        return [], concave_edges

    count = len(concave_edges)
    angles = [e["dihedral_angle_deg"] for e in concave_edges]
    check = DFMCheck(
        "DFM-04",
        "warning",
        f"Detected {count} sharp concave internal planar corner edge(s) ({min(angles):.1f}-{max(angles):.1f} deg) without fillet/chamfer relief",
        feature=f"concave_corners_{count}",
        recommendation=(
            f"Add internal corner fillets (R >= 0.5 mm or matching end-mill radius) or relief cuts "
            f"along the {count} sharp concave internal edge(s) to reduce tool load and stress concentration."
        ),
        feature_type="internal_corner",
        actual_value=count,
        actual_unit="count",
        required_value=0,
        required_unit="count",
        delta=count,
        confidence="high",
        evidence={
            "measurement": "sharp_concave_internal_corners",
            "method": "brep_concave_dihedral_material_verified",
            "unit": "count",
            "measured_value": count,
            "threshold_value": 0,
            "delta": count,
            "angle_range_deg": [round(min(angles), 2), round(max(angles), 2)],
            "material_verified": True,
            "corners": concave_edges[:20],
            "confidence": "high",
        },
    )
    return [check], concave_edges


def _check_brep_dfm05_and_tool_limits(confirmed_holes, constraints, has_shop_profile=False):
    """DFM-05 (per-diameter effective L/D ratio without double-counting split faces or coaxial steps)
    plus optional shop_profile DFM-07 / DFM-08 tool limits.
    """
    checks = []
    max_ratio = float(constraints["max_drill_ratio"])
    min_tool_dia = constraints.get("min_tool_diameter") if has_shop_profile else None
    max_drill_depth = constraints.get("max_drill_depth") if has_shop_profile else None

    for hole in confirmed_holes:
        dia = float(hole["diameter"])
        depth = float(hole["height"])
        if dia <= 1e-6 or depth <= 1e-6:
            continue

        feat_id = _hole_feature_id(hole)
        desc = _hole_descriptor(hole)
        ratio = depth / dia

        if ratio > max_ratio + 1e-6:
            max_depth = max_ratio * dia
            depth_excess = depth - max_depth
            rec_dia = depth / max_ratio
            dia_increase = rec_dia - dia
            ratio_excess = ratio - max_ratio
            checks.append(DFMCheck(
                "DFM-05",
                "warning",
                f"Drill ratio {ratio:.1f}:1 for {desc} exceeds max {max_ratio:g}:1 (depth={depth:.1f}mm, dia={dia:.1f}mm)",
                feature=feat_id,
                recommendation=(
                    f"Reduce effective hole depth by at least {depth_excess:.1f} mm, or increase diameter by at least "
                    f"{dia_increase:.1f} mm (to >= {rec_dia:.1f} mm) so {feat_id} meets the {max_ratio:g}:1 limit."
                ),
                feature_type="hole",
                actual_value=ratio,
                actual_unit="ratio",
                required_value=max_ratio,
                required_unit="ratio",
                delta=ratio_excess,
                confidence="high",
                evidence={
                    "measurement": "drill_ratio",
                    "method": "brep_cylinder_axial_projection",
                    "unit": "ratio",
                    "target": _hole_target_payload(hole),
                    "depth_status": "measured",
                    "depth_mm": round(depth, 3),
                    "diameter_mm": round(dia, 3),
                    "ratio": round(ratio, 3),
                    "max_ratio": round(max_ratio, 3),
                    "ratio_excess": round(ratio_excess, 3),
                    "max_depth_mm": round(max_depth, 3),
                    "depth_excess_mm": round(depth_excess, 3),
                    "recommended_min_diameter_mm": round(rec_dia, 3),
                    "measured_value": round(ratio, 3),
                    "threshold_value": round(max_ratio, 3),
                    "delta": round(ratio_excess, 3),
                    "merged_face_count": hole.get("merged_face_count", 1),
                    "confidence": "high",
                },
            ))

        if min_tool_dia and dia < float(min_tool_dia) - 1e-6:
            req_d = float(min_tool_dia)
            checks.append(DFMCheck(
                "DFM-07",
                "error",
                f"Hole {desc} diameter {dia:.1f}mm < minimum tool diameter {req_d:.1f}mm",
                feature=feat_id,
                recommendation=f"Increase {feat_id} diameter to at least {req_d:.1f} mm.",
                feature_type="hole",
                actual_value=dia,
                actual_unit="mm",
                required_value=req_d,
                required_unit="mm",
                delta=dia - req_d,
                confidence="high",
                evidence={
                    "measurement": "tool_diameter",
                    "method": "brep_cylinder_radius",
                    "unit": "mm",
                    "target": _hole_target_payload(hole),
                    "measured_value": round(dia, 3),
                    "threshold_value": round(req_d, 3),
                    "delta": round(dia - req_d, 3),
                    "confidence": "high",
                },
            ))

        if max_drill_depth and depth > float(max_drill_depth) + 1e-6:
            req_depth = float(max_drill_depth)
            checks.append(DFMCheck(
                "DFM-08",
                "error",
                f"Hole {desc} depth {depth:.1f}mm exceeds maximum drill depth {req_depth:.1f}mm",
                feature=feat_id,
                recommendation=f"Reduce {feat_id} depth by at least {depth - req_depth:.1f} mm.",
                feature_type="hole",
                actual_value=depth,
                actual_unit="mm",
                required_value=req_depth,
                required_unit="mm",
                delta=depth - req_depth,
                confidence="high",
                evidence={
                    "measurement": "drill_depth",
                    "method": "brep_cylinder_axial_projection",
                    "unit": "mm",
                    "target": _hole_target_payload(hole),
                    "measured_value": round(depth, 3),
                    "threshold_value": round(req_depth, 3),
                    "delta": round(depth - req_depth, 3),
                    "confidence": "high",
                },
            ))

    return checks


def _ray_hits_solid_length(owner, p_start, direction, max_len, Part, FreeCAD):
    """Exact OCCT B-Rep line-segment intersection length against solid owner."""
    p_end = _vec_add(p_start, _vec_scale(direction, max_len))
    try:
        seg = Part.makeLine(FreeCAD.Vector(*p_start), FreeCAD.Vector(*p_end))
        common = seg.common(owner)
        return float(getattr(common, "Length", 0.0))
    except Exception:
        return 0.0


def _parallel_ray_lengths(owner, starts, direction, max_len, Part, FreeCAD):
    """Intersect a parallel bundle in one BOP, assigning each edge to its source ray."""
    if not starts:
        return []
    try:
        rays = [Part.makeLine(FreeCAD.Vector(*p), FreeCAD.Vector(*_vec_add(p, _vec_scale(direction, max_len))))
                for p in starts]
        hit = Part.makeCompound(rays).common(owner)
        lengths = [0.0] * len(starts)
        for edge in hit.Edges:
            p = _vec_tuple(edge.CenterOfMass)
            distances = [_point_to_line_distance_3d(p, q, direction) for q in starts]
            idx = min(range(len(starts)), key=distances.__getitem__)
            if distances[idx] > 1e-5:
                raise ValueError("Unresolved ray intersection")
            lengths[idx] += edge.Length
        return lengths
    except Exception:
        return [_ray_hits_solid_length(owner, p, direction, max_len, Part, FreeCAD) for p in starts]


def _check_brep_dfm06(
    shape,
    faces,
    solids,
    face_to_solid,
    coaxial_groups,
    access_axis,
    Part,
    FreeCAD,
):
    """DFM-06: Distinguish coaxial accessible steps (info) vs trapped coaxial undercuts (warning)
    and access-axis ray occlusion (verified undercut) vs unspecified-axis overhang candidates.
    """
    checks = []
    bb = shape.BoundBox
    ray_len = max(math.sqrt(bb.XLength ** 2 + bb.YLength ** 2 + bb.ZLength ** 2) + 20.0, 50.0)

    # --- Part A: Coaxial diameter changes (accessible counterbore step vs trapped internal undercut) ---
    for grp in coaxial_groups:
        holes = grp["holes"]
        if len(holes) < 2:
            continue
        s_idx = grp["solid_idx"]
        if s_idx is None:
            continue
        owner = solids[s_idx]
        ax = grp["axis"]
        e1, e2 = _orthonormal_basis(ax)

        # Group coaxial segments by distinct radius (ignoring split segments of the exact same radius).
        distinct_r_groups = []
        for h in holes:
            r = float(h["radius"])
            matched = None
            for dr in distinct_r_groups:
                if abs(dr["radius"] - r) <= 0.1:
                    matched = dr
                    break
            if matched is None:
                distinct_r_groups.append({"radius": r, "holes": [h]})
            else:
                matched["holes"].append(h)

        if len(distinct_r_groups) < 2:
            continue

        distinct_r_groups.sort(key=lambda g: g["radius"], reverse=True)
        smallest_r = distinct_r_groups[-1]["radius"]
        step_count = len(distinct_r_groups) - 1

        # Test axial accessibility of each enlarged diameter segment along +ax and -ax.
        trapped_segments = []
        accessible_segments = []

        for seg_grp in distinct_r_groups[:-1]:
            r_big = seg_grp["radius"]
            r_probe = 0.5 * (smallest_r + r_big)
            if r_probe <= smallest_r + 0.05:
                r_probe = r_big - min(0.25, 0.1 * r_big)
            for h in seg_grp["holes"]:
                c3 = tuple(h["center"])
                starts = []
                for deg in (0.0, 90.0, 180.0, 270.0):
                    rad = math.radians(deg)
                    radial = _vec_add(_vec_scale(e1, math.cos(rad)), _vec_scale(e2, math.sin(rad)))
                    starts.append(_vec_add(c3, _vec_scale(radial, r_probe)))

                def occluded(direction):
                    hits = _parallel_ray_lengths(owner, starts, direction, ray_len, Part, FreeCAD)
                    return sum(d > RAY_OCCLUSION_MIN_HIT_MM for d in hits) >= 3

                occluded_plus = occluded(ax)
                occluded_minus = occluded(_vec_scale(ax, -1.0))
                if occluded_plus and occluded_minus:
                    trapped_segments.append((h, ["+axis", "-axis"]))
                else:
                    open_dirs = []
                    if not occluded_plus:
                        open_dirs.append("+axis")
                    if not occluded_minus:
                        open_dirs.append("-axis")
                    accessible_segments.append((h, open_dirs))

        smaller_rep = distinct_r_groups[-1]["holes"][0]
        for h_trapped, occ_dirs in trapped_segments:
            pair_id = f"{_hole_feature_id(h_trapped)},{_hole_feature_id(smaller_rep)}"
            checks.append(DFMCheck(
                "DFM-06",
                "warning",
                f"Internal coaxial undercut detected at {_hole_descriptor(h_trapped)} (occluded from both axial directions by smaller coaxial bore D={smaller_rep['diameter']:.1f}mm)",
                feature=pair_id,
                recommendation=(
                    f"Redesign the trapped internal groove/chamber at {_hole_feature_id(h_trapped)} or plan a dedicated "
                    f"internal grooving / T-slot tool with adequate neck clearance through D={smaller_rep['diameter']:.1f}mm."
                ),
                feature_type="undercut",
                actual_value=step_count,
                actual_unit="count",
                required_value=0,
                required_unit="count",
                delta=step_count,
                confidence="high",
                evidence={
                    "measurement": "coaxial_ray_occlusion",
                    "method": "brep_coaxial_ray_occlusion",
                    "unit": "count",
                    "undercut_kind": "coaxial_internal_undercut",
                    "occluded_directions": occ_dirs,
                    "targets": [_hole_target_payload(h_trapped), _hole_target_payload(smaller_rep)],
                    "measured_value": step_count,
                    "threshold_value": 0,
                    "delta": step_count,
                    "confidence": "high",
                },
            ))

        for h_acc, open_dirs in accessible_segments:
            pair_id = f"{_hole_feature_id(h_acc)},{_hole_feature_id(smaller_rep)}"
            checks.append(DFMCheck(
                "DFM-06",
                "info",
                f"Accessible coaxial diameter step (counterbore/seat): {_hole_descriptor(h_acc)} and {_hole_descriptor(smaller_rep)} (open along {', '.join(open_dirs)})",
                feature=pair_id,
                recommendation="Coaxial diameter step is axially accessible; verify counterbore tool clearance and shoulder flatness.",
                feature_type="undercut",
                actual_value=step_count,
                actual_unit="count",
                required_value=1,
                required_unit="count",
                delta=step_count - 1,
                confidence="high",
                evidence={
                    "measurement": "coaxial_step_count",
                    "method": "brep_coaxial_ray_occlusion",
                    "unit": "count",
                    "step_kind": "accessible_coaxial_step",
                    "accessible_directions": open_dirs,
                    "targets": [_hole_target_payload(h_acc), _hole_target_payload(smaller_rep)],
                    "measured_value": step_count,
                    "threshold_value": 1,
                    "delta": step_count - 1,
                    "confidence": "high",
                },
            ))

    # --- Part B: Directional access-axis ray occlusion OR unspecified-axis partial-occlusion overhang scan ---
    if access_axis is not None:
        all_pts = _collect_shape_sample_points(shape)
        t_min_part = min(_vec_dot(p, access_axis) for p in all_pts) if all_pts else 0.0
        occluded_faces = []

        for f_idx, face in enumerate(faces):
            s_idx = face_to_solid.get(f_idx)
            if s_idx is None:
                continue
            owner = solids[s_idx]
            samples = _sample_valid_face_uv_points(face, Part, FreeCAD, max_points=3)
            if not samples:
                continue
            hit_lengths = []
            for u, v, pt in samples:
                # Ignore bottom-most external resting base face on t == t_min_part.
                if _vec_dot(pt, access_axis) <= t_min_part + 0.5:
                    continue
                try:
                    n_out = _normalize_vec(_vec_tuple(face.normalAt(u, v)))
                except Exception:
                    continue
                if n_out is None:
                    continue
                # Downward-facing / overhang surface relative to access_axis.
                if _vec_dot(n_out, access_axis) >= -0.15:
                    continue
                p_air = _vec_add(pt, _vec_scale(n_out, 0.05))
                hit_len = _ray_hits_solid_length(owner, p_air, access_axis, ray_len, Part, FreeCAD)
                if hit_len > RAY_OCCLUSION_MIN_HIT_MM:
                    hit_lengths.append(hit_len)

            if hit_lengths:
                occluded_faces.append({
                    "face_index": f_idx,
                    "surface_type": type(face.Surface).__name__,
                    "max_occluder_depth_mm": round(max(hit_lengths), 3),
                })

        if occluded_faces:
            count = len(occluded_faces)
            checks.append(DFMCheck(
                "DFM-06",
                "warning",
                f"Detected {count} face(s) occluded along specified access axis [{access_axis[0]:.3g},{access_axis[1]:.3g},{access_axis[2]:.3g}] (overhang / undercut)",
                feature=f"occluded_faces_{count}",
                recommendation=(
                    "Re-orient setup, add a secondary machining setup, or remove the overhanging lip / T-slot "
                    "so all machined faces are reachable along the planned approach axis."
                ),
                feature_type="undercut",
                actual_value=count,
                actual_unit="count",
                required_value=0,
                required_unit="count",
                delta=count,
                confidence="high",
                evidence={
                    "measurement": "access_axis_occlusion",
                    "method": "brep_access_axis_ray_occlusion",
                    "unit": "count",
                    "undercut_kind": "access_axis_occlusion",
                    "access_axis": [round(x, 6) for x in access_axis],
                    "occluded_faces": occluded_faces[:20],
                    "measured_value": count,
                    "threshold_value": 0,
                    "delta": count,
                    "confidence": "high",
                },
            ))
    else:
        # Without an explicit access axis, detect partially occluded planar cavities/floors
        # (e.g., T-slot floor visible through a narrow neck while shaded beneath overhanging shoulders)
        # as unverified undercut risk candidates.
        candidate_floors = []
        for f_idx, face in enumerate(faces):
            if type(face.Surface).__name__ != "Plane":
                continue
            s_idx = face_to_solid.get(f_idx)
            if s_idx is None:
                continue
            owner = solids[s_idx]
            u0, u1, v0, v1 = face.ParameterRange
            if abs(u1 - u0) < 1e-3 or abs(v1 - v0) < 1e-3:
                continue
            n_out = _normalize_vec(_vec_tuple(face.normalAt(u0, v0)))
            if n_out is None:
                continue
            # A planar face at the support plane of the bounding box cannot
            # be occluded in its outward direction.
            far_corner = (bb.XMax if n_out[0] >= 0 else bb.XMin,
                          bb.YMax if n_out[1] >= 0 else bb.YMin,
                          bb.ZMax if n_out[2] >= 0 else bb.ZMin)
            if _vec_dot(_vec_sub(far_corner, _vec_tuple(face.CenterOfMass)), n_out) <= 0.05:
                continue
            starts = []
            for uf in (0.15, 0.35, 0.5, 0.65, 0.85):
                u = u0 + (u1 - u0) * uf
                for vf in (0.15, 0.35, 0.5, 0.65, 0.85):
                    v = v0 + (v1 - v0) * vf
                    try:
                        pt_vec = face.valueAt(u, v)
                        if not face.isInside(pt_vec, 1e-4, True):
                            continue
                    except Exception:
                        continue
                    starts.append(_vec_add(_vec_tuple(pt_vec), _vec_scale(n_out, 0.05)))

            lengths = _parallel_ray_lengths(owner, starts, n_out, ray_len, Part, FreeCAD)
            occluded_count = sum(d > RAY_OCCLUSION_MIN_HIT_MM for d in lengths)
            visible_count = len(lengths) - occluded_count

            if visible_count > 0 and occluded_count > 0:
                candidate_floors.append({
                    "face_index": f_idx,
                    "visible_samples": visible_count,
                    "occluded_samples": occluded_count,
                    "max_occluder_depth_mm": round(max(lengths), 3),
                })

        if candidate_floors:
            count = len(candidate_floors)
            checks.append(DFMCheck(
                "DFM-06",
                "warning",
                f"Detected {count} partially occluded planar cavity/overhang candidate(s) (approach axis unspecified; verify undercut access)",
                feature=f"undercut_candidates_{count}",
                recommendation=(
                    "Specify --access-axis to run exact directional occlusion verification, and review the "
                    "overhanging cavity faces for T-slot or multi-setup accessibility."
                ),
                feature_type="undercut",
                actual_value=count,
                actual_unit="count",
                required_value=0,
                required_unit="count",
                delta=count,
                confidence="medium",
                evidence={
                    "measurement": "partial_normal_occlusion_candidate",
                    "method": "brep_unverified_overhang_scan",
                    "unit": "count",
                    "undercut_kind": "unverified_undercut_candidate",
                    "candidate_faces": candidate_floors[:20],
                    "measured_value": count,
                    "threshold_value": 0,
                    "delta": count,
                    "confidence": "medium",
                },
            ))

    return checks


def _assess_unverified_geometry(shape, faces, solids, cylinders, access_axis):
    """Identify geometry conditions that prevent full 100-score B-Rep DFM certification."""
    reasons = []
    unverified_penalty = 0

    if len(solids) > 1:
        reasons.append({
            "reason": "multiple_solids",
            "solid_count": len(solids),
            "detail": (
                f"Model contains {len(solids)} solids (assembly/multi-body); single-part B-Rep DFM rules "
                "cannot certify inter-body clearance or assembly manufacturability."
            ),
        })
        unverified_penalty += 20

    total_area = max(float(getattr(shape, "Area", 0.0)), 1e-6)
    freeform_faces = [f for f in faces if type(f.Surface).__name__ in FREEFORM_SURFACE_TYPES]
    freeform_area = sum(float(getattr(f, "Area", 0.0)) for f in freeform_faces)
    freeform_ratio = freeform_area / total_area
    if freeform_faces and freeform_ratio > FREEFORM_WARN_AREA_RATIO:
        reasons.append({
            "reason": "excessive_freeform_surfaces",
            "freeform_face_count": len(freeform_faces),
            "freeform_area_ratio": round(freeform_ratio, 4),
            "detail": (
                f"{len(freeform_faces)} freeform surface(s) cover {freeform_ratio * 100:.1f}% of total area; "
                "analytic cylinder/plane DFM checks cannot fully certify freeform walls or blends."
            ),
        })
        unverified_penalty += 20

    ambiguous_cyls = [c for c in cylinders if not c.get("classification_verified", False)]
    if ambiguous_cyls:
        reasons.append({
            "reason": "ambiguous_cylinder_classification",
            "ambiguous_count": len(ambiguous_cyls),
            "detail": (
                f"{len(ambiguous_cyls)} cylindrical face(s) had ambiguous normal/solid verification "
                "and were excluded from confirmed hole checks."
            ),
        })
        unverified_penalty += 10

    if access_axis is None:
        reasons.append({
            "reason": "access_axis_unspecified",
            "detail": (
                "No machining approach axis (--access-axis) was supplied; directional undercut occlusion "
                "(DFM-06) cannot be fully certified for a specific setup."
            ),
        })
        unverified_penalty += 5

    if any(r["reason"] in ("multiple_solids", "excessive_freeform_surfaces") for r in reasons):
        confidence = "low"
    elif reasons:
        confidence = "medium"
    else:
        confidence = "high"

    return reasons, unverified_penalty, confidence


def _find_dfm_excluded_central_bore_index(central_bore, cylinders):
    """Return central bore index to exclude from peripheral drill DFM-02/DFM-03 rules.

    Only excludes a true central bore that is coaxial with a detected bolt circle
    (reference='bolt_circle') or coaxial with an external cylindrical outer body
    (flange/bushing/hub). Never excludes off-center mounting holes in a rectangular plate.
    """
    if not central_bore:
        return None
    if central_bore.get("central_bore_reference") == "bolt_circle":
        return central_bore["index"]
    cb_axis = _canonicalize_axis(tuple(central_bore["axis"]))
    cb_center = tuple(central_bore["center"])
    for cyl in cylinders:
        if cyl.get("radial_sense") != "external" or not cyl.get("is_full_cylinder"):
            continue
        if not cyl.get("classification_verified", True):
            continue
        if float(cyl["radius"]) <= float(central_bore["radius"]) + 0.1:
            continue
        ext_axis = _canonicalize_axis(tuple(cyl["axis"]))
        if abs(_vec_dot(cb_axis, ext_axis)) >= math.cos(math.radians(2.0)):
            if _point_to_line_distance_3d(cb_center, tuple(cyl["center"]), ext_axis) <= 0.5:
                return central_bore["index"]
    return None


def run_brep_dfm_on_shape(shape, config=None, *, source_path=None, analysis_source="step_brep", _features=None):
    """Run B-Rep DFM-01..06 directly on an in-memory FreeCAD Part.Shape."""
    import FreeCAD
    import Part

    cfg = dict(config or {})
    validation_err = validate_step_shape(shape, source_path or "<in-memory-shape>")
    if validation_err is not None:
        return validation_err

    requested_process, resolved_process, constraints = _resolve_constraints(cfg)
    access_axis = _parse_access_axis(cfg)
    has_shop_profile = bool(cfg.get("shop_profile"))

    faces = list(getattr(shape, "Faces", []) or [])
    solids = list(getattr(shape, "Solids", []) or [])
    face_bboxes = [f.BoundBox for f in faces]
    solid_face_lists = [list(getattr(s, "Faces", []) or []) for s in solids]
    face_to_solid = {}
    solid_to_fids = {s_idx: [] for s_idx in range(len(solids))}
    for f_idx, face in enumerate(faces):
        s_idx = _find_owning_solid_index(face, solid_face_lists)
        if s_idx is not None:
            face_to_solid[f_idx] = s_idx
            solid_to_fids[s_idx].append(f_idx)

    # Share A2/A3 verified geometry extraction.
    face_neighbors = _build_face_edge_adjacency(faces)
    if _features is None:
        cylinders = extract_cylinders_from_step(shape)
        surface_types = summarize_surface_types(shape)
        central_bore = find_central_bore(cylinders, shape.BoundBox, bolt_circles=detect_bolt_patterns(cylinders),
                                         shape=shape) if len(solids) == 1 else None
        fillets, chamfers = detect_fillets_chamfers(shape, cylinders=cylinders, face_neighbors=face_neighbors)
    else:
        # Only used in-process on the same shape. Never sourced from config or CLI JSON.
        cylinders = _features["cylinders"]
        surface_types = _features["surface_types"]
        central_bore = _features["central_bore"]
        fillets, chamfers = _features["fillets"], _features["chamfers"]

    confirmed_holes = [
        c for c in cylinders
        if c.get("is_hole") and c.get("radial_sense", "internal") == "internal" and c.get("classification_verified", True)
    ]
    confirmed_hole_fids = {fid for h in confirmed_holes for fid in h.get("face_indices", [h["index"]])}
    cavity_cap_fids = _identify_hole_cavity_planar_faces(faces, face_neighbors, confirmed_hole_fids)
    chamfer_fids = {c["index"] for c in chamfers}

    coaxial_groups, hole_to_group, counterbore_hole_ids = _group_coaxial_holes(confirmed_holes, face_to_solid)
    central_bore_index = _find_dfm_excluded_central_bore_index(central_bore, cylinders)

    all_checks = []
    all_checks.extend(_build_context_checks(cfg, requested_process, resolved_process))

    c_01_02, _ = _check_brep_dfm01_and_dfm02(
        confirmed_holes,
        faces,
        face_bboxes,
        solids,
        face_to_solid,
        solid_to_fids,
        face_neighbors,
        coaxial_groups,
        hole_to_group,
        counterbore_hole_ids,
        central_bore_index,
        cavity_cap_fids,
        chamfer_fids,
        constraints,
        FreeCAD,
    )
    all_checks.extend(c_01_02)

    all_checks.extend(_check_brep_dfm03(
        confirmed_holes,
        faces,
        face_bboxes,
        solids,
        face_to_solid,
        face_neighbors,
        hole_to_group,
        constraints,
        FreeCAD,
    ))

    c_04, _ = _check_brep_dfm04(shape, faces, solids, face_to_solid, face_neighbors, FreeCAD)
    all_checks.extend(c_04)

    all_checks.extend(_check_brep_dfm05_and_tool_limits(confirmed_holes, constraints, has_shop_profile=has_shop_profile))

    all_checks.extend(_check_brep_dfm06(
        shape,
        faces,
        solids,
        face_to_solid,
        coaxial_groups,
        access_axis,
        Part,
        FreeCAD,
    ))

    unverified_geometry, unverified_penalty, overall_confidence = _assess_unverified_geometry(
        shape, faces, solids, cylinders, access_axis
    )

    issues = [_build_issue(check, cfg, requested_process) for check in all_checks]
    checks = [_build_legacy_check(check, issue) for check, issue in zip(all_checks, issues)]

    errors = sum(1 for c in all_checks if c.severity == "error")
    warnings = sum(1 for c in all_checks if c.severity == "warning")
    infos = sum(1 for c in all_checks if c.severity == "info")

    error_penalty = errors * LEGACY_SCORE_IMPACT["error"]
    warning_penalty = warnings * LEGACY_SCORE_IMPACT["warning"]
    raw_score = max(0, 100 - error_penalty - warning_penalty)
    # Never report 100/100 when geometry verification is incomplete/unverified.
    score = max(0, min(raw_score, 100 - unverified_penalty)) if unverified_geometry else raw_score

    severity_counts = {"critical": 0, "major": 0, "minor": 0, "info": 0}
    for issue in issues:
        severity_counts[issue["severity"]] = severity_counts.get(issue["severity"], 0) + 1

    score_impact = {
        "error_penalty": error_penalty,
        "warning_penalty": warning_penalty,
        "unverified_penalty": unverified_penalty,
        "total_penalty": 100 - score,
    }

    bb = shape.BoundBox
    measured_holes = [
        {
            **_hole_target_payload(h),
            "is_counterbore": h["index"] in counterbore_hole_ids,
            "is_central_bore": central_bore_index is not None and h["index"] == central_bore_index,
            "coaxial_group_id": hole_to_group[h["index"]],
        }
        for h in confirmed_holes
    ]

    scope_limitations = [DFM01_SCOPE_LIMITATION]
    if access_axis is None:
        scope_limitations.append(
            "Directional undercut occlusion (DFM-06) was not certified for a fixed setup because --access-axis was not supplied."
        )

    return {
        "success": True,
        "analysis_engine": "brep_3d",
        "analysis_source": analysis_source,
        "geometry_verified": True if not unverified_geometry else "partial",
        "overall_confidence": overall_confidence,
        "unverified_geometry": unverified_geometry,
        "scope_limitations": scope_limitations,
        "process": requested_process,
        "resolved_process": resolved_process,
        "material": _material_name(cfg),
        "rule_profile": {
            "id": (cfg.get("rule_profile") or {}).get("id"),
            "label": (cfg.get("rule_profile") or {}).get("label"),
        } if cfg.get("rule_profile") else None,
        "model_summary": {
            "solid_count": len(solids),
            "face_count": len(faces),
            "edge_count": len(getattr(shape, "Edges", []) or []),
            "volume_mm3": round(float(shape.Volume), 3),
            "area_mm2": round(float(shape.Area), 3),
            "bounding_box_mm": {
                "x": round(float(bb.XLength), 3),
                "y": round(float(bb.YLength), 3),
                "z": round(float(bb.ZLength), 3),
            },
            "surface_types": surface_types,
            "confirmed_hole_count": len(confirmed_holes),
            "fillet_count": len(fillets),
            "chamfer_count": len(chamfers),
            "access_axis": [round(x, 6) for x in access_axis] if access_axis is not None else None,
        },
        "measured_features": {
            "holes": measured_holes,
        },
        "checks": checks,
        "issues": issues,
        "summary": {
            "errors": errors,
            "warnings": warnings,
            "info": infos,
            "total": len(all_checks),
            "severity_counts": severity_counts,
            "top_fixes": _summarize_top_fixes(issues),
            "score_impact": score_impact,
        },
        "score": score,
    }


def run_brep_dfm(filepath, config=None):
    """Load a STEP/STP/FCStd file and execute standalone 3D B-Rep DFM checks."""
    cfg = dict(config or {})
    if not filepath or not isinstance(filepath, str):
        return _error_result(INVALID_STEP_GEOMETRY, "CAD model file path is required.", "missing_path")

    ext = os.path.splitext(filepath)[1].lower()
    if ext not in SUPPORTED_BREP_EXTENSIONS:
        return _error_result(
            UNSUPPORTED_GEOMETRY,
            f"Unsupported CAD format for B-Rep DFM: '{ext or 'unknown'}' (supported: .step, .stp, .fcstd)",
            "unsupported_extension",
        )

    try:
        FreeCAD = init_freecad()
        import Part
    except Exception as exc:
        # Plain Python invocation without FreeCAD bindings: try FreeCADCmd subprocess delegation.
        payload = dict(cfg)
        payload["file"] = filepath
        delegated = _delegate_to_freecad_subprocess(payload)
        if delegated.get("code") == FREECAD_RUNTIME_UNAVAILABLE and not delegated.get("details"):
            delegated["details"] = str(exc)
        return delegated

    if not os.path.isfile(filepath):
        return _error_result(INVALID_STEP_GEOMETRY, f"CAD file not found: {filepath}", "missing_file")

    try:
        if ext in (".step", ".stp"):
            shape = Part.read(filepath)
            analysis_source = "step_brep"
        else:
            shape, fc_err = _load_fcstd_final_shape(filepath, FreeCAD, Part, target_name=cfg.get("final"))
            if fc_err is not None:
                return fc_err
            analysis_source = "fcstd_brep"
    except Exception as exc:
        return _error_result(
            INVALID_STEP_GEOMETRY,
            f"Failed to read CAD file: {filepath}",
            str(exc),
        )

    try:
        return run_brep_dfm_on_shape(shape, cfg, source_path=filepath, analysis_source=analysis_source)
    except Exception as exc:
        return _error_result(
            INVALID_STEP_GEOMETRY,
            f"Failed to execute B-Rep DFM on {filepath}: {exc}",
            traceback.format_exc()[-4000:] or str(exc),
        )


def _parse_cli_args(argv):
    """Parse optional CLI invocation: brep_dfm.py <model.step|stp|fcstd> [--process P] [--access-axis x,y,z]."""
    args = [a for a in argv if a]
    filepath = None
    process = None
    access_axis = None
    i = 0
    while i < len(args):
        tok = args[i]
        if tok == "--process" and i + 1 < len(args):
            process = args[i + 1]
            i += 2
            continue
        if tok == "--access-axis" and i + 1 < len(args):
            access_axis = args[i + 1]
            i += 2
            continue
        if not tok.startswith("-") and filepath is None:
            filepath = tok
        i += 1
    return filepath, process, access_axis


def main():
    # Support both positional file CLI and standard stdin JSON contract.
    script_real = os.path.realpath(__file__)
    raw_args = []
    if len(sys.argv) > 1:
        if os.path.realpath(sys.argv[1]) == script_real:
            raw_args = sys.argv[2:]
        else:
            raw_args = sys.argv[1:]

    cli_file, cli_process, cli_axis = _parse_cli_args(raw_args)
    if cli_file:
        config = {"manufacturing": {"process": cli_process or "machining"}}
        if cli_axis:
            config["manufacturing"]["access_axis"] = cli_axis
        filepath = cli_file
    else:
        try:
            config = read_input()
        except Exception as exc:
            respond_error("Failed to parse input JSON", str(exc))
            return
        filepath = config.get("file") or config.get("step_file") or config.get("model_file")
        if not filepath:
            respond_error("'file' field required in input", code=INVALID_STEP_GEOMETRY)
            return

    result = run_brep_dfm(filepath, config)
    if not result.get("success", False):
        respond_error(
            result.get("error", "B-Rep DFM analysis failed"),
            details=result.get("details"),
            code=result.get("code"),
        )
        return

    json.dump(result, sys.stdout, indent=2)
    sys.stdout.write("\n")
    sys.stdout.flush()
    sys.exit(0 if result["summary"]["errors"] == 0 else 1)


# FreeCADCmd executes scripts under their stem name, not __main__.
if __name__ == "__main__" or (
    len(sys.argv) > 1
    and os.path.realpath(sys.argv[1]) == os.path.realpath(__file__)
):
    main()
