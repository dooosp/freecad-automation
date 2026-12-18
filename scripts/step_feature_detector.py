"""
STEP Feature Detector for FreeCAD Studio.

Analyzes a STEP file and auto-generates a basic config:
- Detects cylinders (holes, bores, shafts)
- Detects bolt hole patterns
- Estimates part type (flange, shaft, bracket, block)
- Generates suggested TOML config for drawing/DFM/tolerance

Input (JSON via stdin):
{
  "file": "/path/to/model.step"
}

Output (JSON via stdout):
{
  "success": true,
  "part_type": "flange",
  "bounding_box": { "x": 200, "y": 200, "z": 30 },
  "features": {
    "cylinders": [...],
    "bolt_circles": [...],
    "central_bore": {...},
    "fillets": [...],
    "chamfers": [...]
  },
  "suggested_config": { ... }
}
"""

import os
import sys
import math
import traceback

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from _bootstrap import init_freecad, read_input, respond, respond_error


INVALID_STEP_GEOMETRY = "INVALID_STEP_GEOMETRY"
FREECAD_RUNTIME_UNAVAILABLE = "FREECAD_RUNTIME_UNAVAILABLE"
_FULL_CYLINDER_MIN_DEG = 355.0
_GEOM_EPS = 1e-6


def _error_result(code, message, details=None):
    payload = {
        "success": False,
        "code": str(code),
        "error": str(message),
    }
    if details is not None:
        payload["details"] = details
    return payload


def _vec_tuple(vec):
    return (float(vec.x), float(vec.y), float(vec.z))


def _vec_sub(a, b):
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def _vec_add(a, b):
    return (a[0] + b[0], a[1] + b[1], a[2] + b[2])


def _vec_scale(v, s):
    return (v[0] * s, v[1] * s, v[2] * s)


def _vec_dot(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _vec_cross(a, b):
    return (
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    )


def _vec_norm(v):
    return math.sqrt(v[0] * v[0] + v[1] * v[1] + v[2] * v[2])


def _normalize_vec(v):
    n = _vec_norm(v)
    if n <= 1e-12:
        return None
    return (v[0] / n, v[1] / n, v[2] / n)


def _canonicalize_axis(a):
    """Canonical sign for an axis unit vector so parallel antiparallel axes match."""
    u = _normalize_vec(a)
    if u is None:
        return (0.0, 0.0, 1.0)
    for comp in u:
        if abs(comp) > 1e-7:
            return u if comp > 0 else (-u[0], -u[1], -u[2])
    return (0.0, 0.0, 1.0)


def _orthonormal_basis(axis):
    """Return orthonormal vectors (e1, e2) perpendicular to unit vector axis."""
    ref = (1.0, 0.0, 0.0) if abs(axis[0]) < 0.9 else (0.0, 1.0, 0.0)
    e1 = _normalize_vec(_vec_cross(axis, ref))
    e2 = _normalize_vec(_vec_cross(axis, e1))
    return e1, e2


def _merge_angular_intervals(intervals):
    """Merge circular intervals in [0, 360] and return total covered span in degrees."""
    cleaned = []
    for a, b in intervals:
        lo = max(0.0, min(360.0, float(a)))
        hi = max(0.0, min(360.0, float(b)))
        if hi - lo > 1e-6:
            cleaned.append((lo, hi))
    if not cleaned:
        return 0.0
    cleaned.sort(key=lambda pair: (pair[0], pair[1]))
    merged = [cleaned[0]]
    for lo, hi in cleaned[1:]:
        prev_lo, prev_hi = merged[-1]
        if lo <= prev_hi + 1e-3:
            merged[-1] = (prev_lo, max(prev_hi, hi))
        else:
            merged.append((lo, hi))
    total = sum(hi - lo for lo, hi in merged)
    return min(360.0, total)


def _resolve_radial_classification(normal_votes, solid_votes):
    """Cross-check outward normal votes against owning-solid isInside probe votes."""
    if not normal_votes or len(normal_votes) != len(solid_votes):
        return "ambiguous", False, "low"
    agreed = []
    for n_vote, s_vote in zip(normal_votes, solid_votes):
        if n_vote not in ("internal", "external") or s_vote not in ("internal", "external"):
            return "ambiguous", False, "low"
        if n_vote != s_vote:
            return "ambiguous", False, "low"
        agreed.append(n_vote)
    unique = set(agreed)
    if len(unique) != 1:
        return "ambiguous", False, "low"
    return next(iter(unique)), True, "high"


def _arc_intervals_in_frame(face, origin, axis, e1, e2, u0, u1, v_mid):
    """Map a cylindrical face's u-parameter arc into [0, 360] intervals in common (e1, e2) frame."""
    raw_span_deg = abs(u1 - u0) * 180.0 / math.pi
    if raw_span_deg >= 359.5:
        return [(0.0, 360.0)]

    def angle_at(u_val):
        pt = _vec_tuple(face.valueAt(u_val, v_mid))
        q = _vec_add(origin, _vec_scale(axis, _vec_dot(_vec_sub(pt, origin), axis)))
        radial_out = _vec_sub(pt, q)
        x = _vec_dot(radial_out, e1)
        y = _vec_dot(radial_out, e2)
        deg = math.degrees(math.atan2(y, x)) % 360.0
        return deg

    a0 = angle_at(u0)
    am = angle_at((u0 + u1) * 0.5)
    a1 = angle_at(u1)

    # Determine whether u0 -> am -> a1 sweeps counterclockwise (+) or clockwise (-) in (e1, e2).
    ccw_0m = (am - a0) % 360.0
    ccw_m1 = (a1 - am) % 360.0
    ccw_total = ccw_0m + ccw_m1
    if abs(ccw_total - raw_span_deg) <= 2.0:
        start, end = a0, a0 + ccw_total
    else:
        cw_0m = (a0 - am) % 360.0
        cw_m1 = (am - a1) % 360.0
        cw_total = cw_0m + cw_m1
        start, end = a1, a1 + cw_total

    if end <= 360.0 + 1e-6:
        return [(start, min(360.0, end))]
    return [(start, 360.0), (0.0, min(360.0, end - 360.0))]


def _sample_valid_face_uv_points(face, Part, FreeCAD, max_points=5):
    """Sample valid interior (u, v, P) points away from trimmed boundaries."""
    u0, u1, v0, v1 = face.ParameterRange
    tol = 1e-4
    edges = list(getattr(face, "Edges", []) or [])

    def edge_clearance(pt):
        if not edges:
            return 1.0
        vtx = Part.Vertex(FreeCAD.Vector(*pt))
        min_d = float("inf")
        for edge in edges:
            try:
                d = edge.distToShape(vtx)[0]
                if d < min_d:
                    min_d = d
            except Exception:
                continue
        return min_d

    candidates = []
    u_fracs = (0.5, 0.25, 0.75, 0.15, 0.85, 0.37, 0.63)
    v_fracs = (0.5, 0.25, 0.75, 0.15, 0.85, 0.37, 0.63)
    for uf in u_fracs:
        u = u0 + (u1 - u0) * uf
        for vf in v_fracs:
            v = v0 + (v1 - v0) * vf
            try:
                pt_vec = face.valueAt(u, v)
                if not face.isInside(pt_vec, tol, True):
                    continue
                pt = _vec_tuple(pt_vec)
                clearance = edge_clearance(pt)
                if clearance > 1e-3:
                    candidates.append((clearance, u, v, pt))
            except Exception:
                continue

    if not candidates:
        # Fallback: tessellation triangle centroids projected back to the surface.
        try:
            radius = getattr(face.Surface, "Radius", 1.0)
            verts, tris = face.tessellate(max(radius * 0.1, 0.25))
            for tri in tris[:64]:
                v0p, v1p, v2p = verts[tri[0]], verts[tri[1]], verts[tri[2]]
                cx = (v0p.x + v1p.x + v2p.x) / 3.0
                cy = (v0p.y + v1p.y + v2p.y) / 3.0
                cz = (v0p.z + v1p.z + v2p.z) / 3.0
                pt_vec = FreeCAD.Vector(cx, cy, cz)
                u, v = face.Surface.parameter(pt_vec)
                snapped = face.valueAt(u, v)
                if face.isInside(snapped, tol, True):
                    pt = _vec_tuple(snapped)
                    candidates.append((edge_clearance(pt), u, v, pt))
        except Exception:
            pass

    if not candidates:
        return []

    # Prefer points farthest from trimmed boundary edges while preserving UV diversity.
    candidates.sort(key=lambda item: -item[0])
    selected = []
    for clearance, u, v, pt in candidates:
        if len(selected) >= max_points:
            break
        if all(_vec_norm(_vec_sub(pt, prev[2])) > 1e-3 for prev in selected):
            selected.append((u, v, pt))
    return selected


def _project_face_axial_range(face, origin, axis, sample_pts=None):
    """Compute true trimmed axial [t_min, t_max] along axis using discretized edges and samples."""
    ts = []
    for edge in getattr(face, "Edges", []) or []:
        try:
            length = float(getattr(edge, "Length", 0.0))
            if length > 1e-7:
                pts = edge.discretize(Number=17)
            else:
                pts = [v.Point for v in edge.Vertexes]
            for p in pts:
                ts.append(_vec_dot(_vec_sub(_vec_tuple(p), origin), axis))
        except Exception:
            for v in getattr(edge, "Vertexes", []) or []:
                ts.append(_vec_dot(_vec_sub(_vec_tuple(v.Point), origin), axis))
    for p in sample_pts or []:
        ts.append(_vec_dot(_vec_sub(p, origin), axis))
    if not ts:
        return 0.0, 0.0
    return min(ts), max(ts)


def _find_owning_solid_index(face, solid_face_lists):
    for s_idx, s_faces in enumerate(solid_face_lists):
        if any(face.isSame(sf) for sf in s_faces):
            return s_idx
    return None


def _probe_solid_radial_sense(owner, pt, r_inward, radius, height, FreeCAD):
    """Probe owning solid at P + eps*r (toward axis) and P - eps*r (away from axis)."""
    if owner is None:
        return "ambiguous"
    local_scale = min(radius, height) if height > 1e-4 else radius
    base_eps = min(0.05 * local_scale, 0.1)
    if base_eps <= 1e-5:
        base_eps = max(0.05 * local_scale, 2e-5)

    for factor in (1.0, 0.2, 0.04):
        eps = base_eps * factor
        inside_tol = min(1e-5, eps * 0.05)
        if eps <= inside_tol * 5.0:
            continue
        p_plus = FreeCAD.Vector(*_vec_add(pt, _vec_scale(r_inward, eps)))
        p_minus = FreeCAD.Vector(*_vec_sub(pt, _vec_scale(r_inward, eps)))
        try:
            in_plus = bool(owner.isInside(p_plus, inside_tol, False))
            in_minus = bool(owner.isInside(p_minus, inside_tol, False))
        except Exception:
            continue
        if not in_plus and in_minus:
            return "internal"
        if in_plus and not in_minus:
            return "external"
    return "ambiguous"


def _faces_share_edge(face_a, face_b):
    edges_b = list(getattr(face_b, "Edges", []) or [])
    for ea in getattr(face_a, "Edges", []) or []:
        for eb in edges_b:
            try:
                if ea.isSame(eb):
                    return True
            except Exception:
                continue
    return False


def _axes_collinear(origin_a, axis_a, origin_b, axis_b, radius):
    if abs(_vec_dot(axis_a, axis_b)) < 1.0 - 1e-5:
        return False
    delta = _vec_sub(origin_b, origin_a)
    proj = _vec_scale(axis_a, _vec_dot(delta, axis_a))
    perp = _vec_norm(_vec_sub(delta, proj))
    return perp <= max(1e-2, 1e-3 * radius)


def _merge_split_cylinder_records(raw_records, faces):
    """Merge connected split cylindrical faces sharing axis, radius, axial span, and radial sense."""
    n = len(raw_records)
    if n <= 1:
        return raw_records

    adj = {i: set() for i in range(n)}
    for i in range(n):
        ra = raw_records[i]
        if not ra["_can_merge"]:
            continue
        for j in range(i + 1, n):
            rb = raw_records[j]
            if not rb["_can_merge"]:
                continue
            if ra["_solid_index"] != rb["_solid_index"]:
                continue
            if ra["radial_sense"] != rb["radial_sense"]:
                continue
            rad_tol = max(1e-3, 1e-4 * max(ra["_radius"], rb["_radius"]))
            if abs(ra["_radius"] - rb["_radius"]) > rad_tol:
                continue
            if not _axes_collinear(ra["_origin"], ra["_axis"], rb["_origin"], rb["_axis"], ra["_radius"]):
                continue
            # Compare axial intervals in ra's canonical frame
            orig = ra["_origin"]
            ax = ra["_axis"]
            b_t0, b_t1 = _project_face_axial_range(faces[rb["index"]], orig, ax, rb["_sample_pts"])
            a_t0, a_t1 = ra["_t_min"], ra["_t_max"]
            if abs(a_t0 - b_t0) > 5e-2 or abs(a_t1 - b_t1) > 5e-2:
                continue
            if not _faces_share_edge(faces[ra["index"]], faces[rb["index"]]):
                continue
            adj[i].add(j)
            adj[j].add(i)

    visited = set()
    merged_records = []
    for i in range(n):
        if i in visited:
            continue
        stack = [i]
        comp = []
        visited.add(i)
        while stack:
            cur = stack.pop()
            comp.append(cur)
            for nxt in adj[cur]:
                if nxt not in visited:
                    visited.add(nxt)
                    stack.append(nxt)
        comp.sort()
        if len(comp) == 1:
            merged_records.append(raw_records[comp[0]])
            continue

        primary = raw_records[comp[0]]
        origin = primary["_origin"]
        axis = primary["_axis"]
        e1, e2 = _orthonormal_basis(axis)

        angular_intervals = []
        t_mins = []
        t_maxs = []
        total_area = 0.0
        weighted_com_t = 0.0
        face_indices = []

        for idx in comp:
            rec = raw_records[idx]
            face = faces[rec["index"]]
            face_indices.append(rec["index"])
            u0, u1, v0, v1 = face.ParameterRange
            v_mid = (v0 + v1) * 0.5
            angular_intervals.extend(_arc_intervals_in_frame(face, origin, axis, e1, e2, u0, u1, v_mid))
            ft0, ft1 = _project_face_axial_range(face, origin, axis, rec["_sample_pts"])
            t_mins.append(ft0)
            t_maxs.append(ft1)
            area = max(float(getattr(face, "Area", 0.0)), 1e-9)
            com_t = _vec_dot(_vec_sub(_vec_tuple(face.CenterOfMass), origin), axis)
            total_area += area
            weighted_com_t += area * com_t

        span_deg = _merge_angular_intervals(angular_intervals)
        t_min = min(t_mins)
        t_max = max(t_maxs)
        height = max(0.0, t_max - t_min)
        center_t = weighted_com_t / total_area if total_area > 0 else (t_min + t_max) * 0.5
        center = _vec_add(origin, _vec_scale(axis, center_t))
        is_full = span_deg >= _FULL_CYLINDER_MIN_DEG
        radial_sense = primary["radial_sense"]
        verified = primary["classification_verified"]
        is_hole = radial_sense == "internal" and verified and is_full
        cyl_kind = f"{radial_sense}_{'full' if is_full else 'partial'}" if verified else "ambiguous"

        merged_records.append({
            "index": face_indices[0],
            "face_indices": face_indices,
            "merged_face_count": len(face_indices),
            "radius": round(primary["_radius"], 3),
            "diameter": round(primary["_radius"] * 2.0, 3),
            "center": [round(center[0], 3), round(center[1], 3), round(center[2], 3)],
            "axis": [round(axis[0], 6), round(axis[1], 6), round(axis[2], 6)],
            "height": round(height, 3),
            "axial_range": [round(t_min, 3), round(t_max, 3)],
            "angular_span_deg": round(span_deg, 2),
            "is_full_cylinder": is_full,
            "is_partial": not is_full,
            "radial_sense": radial_sense,
            "cylinder_kind": cyl_kind,
            "classification_verified": verified,
            "classification_confidence": primary["classification_confidence"],
            "is_hole": is_hole,
        })

    return merged_records


def _strip_internal_fields(record):
    return {k: v for k, v in record.items() if not k.startswith("_")}


def summarize_surface_types(shape):
    """Count surface types across all faces so non-cylinders are reported separately."""
    counts = {}
    for face in getattr(shape, "Faces", []) or []:
        sname = type(face.Surface).__name__
        counts[sname] = counts.get(sname, 0) + 1
    return counts


def validate_step_shape(shape, filepath):
    """Validate that a loaded STEP shape is a non-null, valid solid with positive volume."""
    if shape is None:
        return _error_result(INVALID_STEP_GEOMETRY, f"Loaded STEP shape is null: {filepath}", "null_shape")
    try:
        if shape.isNull():
            return _error_result(INVALID_STEP_GEOMETRY, f"Loaded STEP shape is null: {filepath}", "null_shape")
    except Exception as exc:
        return _error_result(INVALID_STEP_GEOMETRY, f"Failed to check STEP null state: {filepath}", str(exc))

    faces = list(getattr(shape, "Faces", []) or [])
    if not faces:
        return _error_result(INVALID_STEP_GEOMETRY, f"Loaded STEP shape has no faces: {filepath}", "no_faces")

    solids = list(getattr(shape, "Solids", []) or [])
    if not solids:
        return _error_result(INVALID_STEP_GEOMETRY, f"Loaded STEP shape has no solids: {filepath}", "no_solids")

    try:
        is_valid = bool(shape.isValid())
    except Exception as exc:
        return _error_result(INVALID_STEP_GEOMETRY, f"Loaded STEP validity check failed: {filepath}", str(exc))
    if not is_valid:
        return _error_result(INVALID_STEP_GEOMETRY, f"Loaded STEP shape is invalid: {filepath}", "invalid_shape")

    try:
        volume = float(shape.Volume)
    except Exception as exc:
        return _error_result(INVALID_STEP_GEOMETRY, f"Loaded STEP volume check failed: {filepath}", str(exc))
    if not math.isfinite(volume) or volume <= 0.0:
        return _error_result(
            INVALID_STEP_GEOMETRY,
            f"Loaded STEP shape has non-positive volume ({volume}): {filepath}",
            "non_positive_volume",
        )

    return None


def extract_cylinders_from_step(shape, *, cylinders_only=True, merge_split_faces=True):
    """Extract cylindrical faces from a STEP shape using verified normal and solid probes.

    By default only genuine Cylinder surfaces are extracted (cylinders_only=True);
    Cones, Tori, and BSplineSurfaces are excluded from cylinders.
    """
    import FreeCAD
    import Part

    faces = list(getattr(shape, "Faces", []) or [])
    solids = list(getattr(shape, "Solids", []) or [])
    solid_face_lists = [list(getattr(s, "Faces", []) or []) for s in solids]

    raw_records = []
    for i, face in enumerate(faces):
        surf = face.Surface
        sname = type(surf).__name__
        if cylinders_only and sname != "Cylinder":
            continue
        if not hasattr(surf, "Radius"):
            continue
        if sname != "Cylinder":
            # Legacy opt-out path (cylinders_only=False) keeps non-cylinder radius surfaces separate from verified holes.
            origin = _vec_tuple(surf.Center) if hasattr(surf, "Center") else _vec_tuple(face.CenterOfMass)
            axis = _canonicalize_axis(_vec_tuple(surf.Axis)) if hasattr(surf, "Axis") else (0.0, 0.0, 1.0)
            t_min, t_max = _project_face_axial_range(face, origin, axis)
            raw_records.append({
                "index": i,
                "face_indices": [i],
                "merged_face_count": 1,
                "radius": round(float(surf.Radius), 3),
                "diameter": round(float(surf.Radius) * 2.0, 3),
                "center": [round(origin[0], 3), round(origin[1], 3), round(origin[2], 3)],
                "axis": [round(axis[0], 6), round(axis[1], 6), round(axis[2], 6)],
                "height": round(max(0.0, t_max - t_min), 3),
                "axial_range": [round(t_min, 3), round(t_max, 3)],
                "angular_span_deg": 0.0,
                "is_full_cylinder": False,
                "is_partial": True,
                "radial_sense": "ambiguous",
                "cylinder_kind": "ambiguous",
                "classification_verified": False,
                "classification_confidence": "low",
                "is_hole": False,
                "surface_type": sname,
                "_can_merge": False,
            })
            continue

        origin = _vec_tuple(surf.Center)
        axis = _canonicalize_axis(_vec_tuple(surf.Axis))
        radius = float(surf.Radius)
        u0, u1, v0, v1 = face.ParameterRange
        span_deg = min(360.0, abs(u1 - u0) * 180.0 / math.pi)

        samples = _sample_valid_face_uv_points(face, Part, FreeCAD, max_points=5)
        sample_pts = [pt for _, _, pt in samples]
        t_min, t_max = _project_face_axial_range(face, origin, axis, sample_pts)
        height = max(0.0, t_max - t_min)

        # Project face.CenterOfMass onto the cylinder axis line.
        com = _vec_tuple(face.CenterOfMass)
        center_t = _vec_dot(_vec_sub(com, origin), axis)
        center = _vec_add(origin, _vec_scale(axis, center_t))

        solid_idx = _find_owning_solid_index(face, solid_face_lists)
        owner = solids[solid_idx] if solid_idx is not None else None

        normal_votes = []
        solid_votes = []
        for u, v, pt in samples:
            q = _vec_add(origin, _vec_scale(axis, _vec_dot(_vec_sub(pt, origin), axis)))
            r_inward = _normalize_vec(_vec_sub(q, pt))
            if r_inward is None:
                continue
            try:
                n_out = _normalize_vec(_vec_tuple(face.normalAt(u, v)))
            except Exception:
                n_out = None
            if n_out is None:
                normal_votes.append("ambiguous")
            else:
                dot_nr = _vec_dot(n_out, r_inward)
                if dot_nr > 0.5:
                    normal_votes.append("internal")
                elif dot_nr < -0.5:
                    normal_votes.append("external")
                else:
                    normal_votes.append("ambiguous")
            solid_votes.append(_probe_solid_radial_sense(owner, pt, r_inward, radius, height, FreeCAD))

        radial_sense, verified, confidence = _resolve_radial_classification(normal_votes, solid_votes)
        is_full = span_deg >= _FULL_CYLINDER_MIN_DEG
        is_hole = radial_sense == "internal" and verified and is_full
        cyl_kind = f"{radial_sense}_{'full' if is_full else 'partial'}" if verified else "ambiguous"

        raw_records.append({
            "index": i,
            "face_indices": [i],
            "merged_face_count": 1,
            "radius": round(radius, 3),
            "diameter": round(radius * 2.0, 3),
            "center": [round(center[0], 3), round(center[1], 3), round(center[2], 3)],
            "axis": [round(axis[0], 6), round(axis[1], 6), round(axis[2], 6)],
            "height": round(height, 3),
            "axial_range": [round(t_min, 3), round(t_max, 3)],
            "angular_span_deg": round(span_deg, 2),
            "is_full_cylinder": is_full,
            "is_partial": not is_full,
            "radial_sense": radial_sense,
            "cylinder_kind": cyl_kind,
            "classification_verified": verified,
            "classification_confidence": confidence,
            "is_hole": is_hole,
            "_can_merge": verified and not is_full and solid_idx is not None,
            "_solid_index": solid_idx,
            "_origin": origin,
            "_axis": axis,
            "_radius": radius,
            "_t_min": t_min,
            "_t_max": t_max,
            "_sample_pts": sample_pts,
        })

    if merge_split_faces:
        raw_records = _merge_split_cylinder_records(raw_records, faces)

    return [_strip_internal_fields(rec) for rec in raw_records]


def detect_bolt_patterns(cylinders):
    """Find bolt hole patterns: same Z, same radius, 3+ holes on a circle."""
    bolt_circles = []

    # Group by axis direction and radius
    groups = {}
    for cyl in cylinders:
        if not cyl["is_hole"]:
            continue
        key = (round(cyl["radius"], 1), round(cyl["axis"][2], 0))
        if key not in groups:
            groups[key] = []
        groups[key].append(cyl)

    for (radius, _), holes in groups.items():
        if len(holes) < 3:
            continue

        # Check if holes are on a circle (same distance from center)
        centers_2d = [(h["center"][0], h["center"][1]) for h in holes]
        # Find center of the pattern
        cx = sum(p[0] for p in centers_2d) / len(centers_2d)
        cy = sum(p[1] for p in centers_2d) / len(centers_2d)

        distances = [math.sqrt((p[0] - cx) ** 2 + (p[1] - cy) ** 2) for p in centers_2d]
        avg_dist = sum(distances) / len(distances)

        if avg_dist < 1:
            continue  # All at center, not a pattern

        # Check uniformity
        max_dev = max(abs(d - avg_dist) for d in distances)
        if max_dev / avg_dist < 0.1:  # Within 10% deviation
            bolt_circles.append({
                "count": len(holes),
                "hole_radius": radius,
                "hole_diameter": round(radius * 2, 3),
                "pcd": round(avg_dist * 2, 3),
                "center": [round(cx, 3), round(cy, 3)],
                "holes": holes,
            })

    return bolt_circles


def find_central_bore(cylinders, bbox):
    """Find the central bore (largest hole near center)."""
    center_x = (bbox.XMin + bbox.XMax) / 2
    center_y = (bbox.YMin + bbox.YMax) / 2

    central_holes = []
    for cyl in cylinders:
        if not cyl["is_hole"]:
            continue
        dist = math.sqrt((cyl["center"][0] - center_x) ** 2 + (cyl["center"][1] - center_y) ** 2)
        if dist < min(bbox.XLength, bbox.YLength) * 0.15:
            central_holes.append(cyl)

    if not central_holes:
        return None

    # Return largest
    central_holes.sort(key=lambda c: c["radius"], reverse=True)
    return central_holes[0]


def detect_fillets_chamfers(shape):
    """Detect fillet and chamfer edges."""
    fillets = []
    chamfers = []

    for i, edge in enumerate(shape.Edges):
        curve = edge.Curve
        if hasattr(curve, 'Radius'):
            # Small radius arcs are likely fillets
            if curve.Radius < 20:
                fillets.append({
                    "index": i,
                    "radius": round(curve.Radius, 3),
                })

    return fillets, chamfers


def estimate_part_type(bbox, central_bore, bolt_circles, cylinders):
    """Estimate part type from geometric features."""
    x, y, z = bbox.XLength, bbox.YLength, bbox.ZLength
    aspect_xy = max(x, y) / max(min(x, y), 1)
    aspect_z = max(x, y) / max(z, 1)

    if central_bore and bolt_circles:
        return "flange"
    if aspect_z > 3 and aspect_xy < 1.5:
        return "shaft"
    if aspect_z > 2 and aspect_xy > 2:
        return "bracket"
    if central_bore:
        return "bushing"
    return "block"


def generate_config(part_type, bbox, features):
    """Generate a suggested TOML config from detected features."""
    config = {
        "name": f"imported_{part_type}",
        "export": {"step": True, "stl": True},
        "drawing": {
            "scale": "auto",
            "title": f"Imported {part_type.title()}",
        },
        "manufacturing": {
            "process": "machining",
        },
    }

    # Add tolerance for bolt patterns
    if features.get("bolt_circles"):
        bc = features["bolt_circles"][0]
        config["tolerance"] = {
            "pairs": [{
                "bore": bc["hole_diameter"],
                "shaft": bc["hole_diameter"],
                "spec": "H7/g6",
            }]
        }

    return config


def analyze_step(filepath):
    """Main analysis pipeline. Returns structured dict on both success and failure."""
    try:
        init_freecad()
        import Part
        from _shapes import get_metadata
    except Exception as exc:
        return _error_result(
            FREECAD_RUNTIME_UNAVAILABLE,
            "FreeCAD not available",
            f"step_feature_detector.py requires FreeCAD Python bindings ({exc})",
        )

    if not filepath or not os.path.isfile(filepath):
        return _error_result(
            INVALID_STEP_GEOMETRY,
            f"STEP file not found: {filepath}",
            "missing_file",
        )

    try:
        shape = Part.read(filepath)
    except Exception as exc:
        return _error_result(
            INVALID_STEP_GEOMETRY,
            f"Failed to read STEP file: {filepath}",
            str(exc),
        )

    invalid_error = validate_step_shape(shape, filepath)
    if invalid_error is not None:
        return invalid_error

    try:
        bbox = shape.BoundBox
        solids = list(getattr(shape, "Solids", []) or [])
        compounds = list(getattr(shape, "Compounds", []) or [])
        body_count = len(solids)
        import_kind = "assembly" if body_count > 1 else "part"

        # Extract features
        cylinders = extract_cylinders_from_step(shape, cylinders_only=True, merge_split_faces=True)
        surface_types = summarize_surface_types(shape)
        bolt_circles = detect_bolt_patterns(cylinders)
        central_bore = find_central_bore(cylinders, bbox)
        fillets, chamfers = detect_fillets_chamfers(shape)

        # Estimate part type
        part_type = estimate_part_type(bbox, central_bore, bolt_circles, cylinders)

        features = {
            "cylinders": cylinders,
            "bolt_circles": bolt_circles,
            "central_bore": central_bore,
            "fillets": fillets,
            "chamfers": chamfers,
            "surface_types": surface_types,
            "face_count": len(shape.Faces),
            "edge_count": len(shape.Edges),
        }

        # Generate suggested config
        suggested_config = generate_config(part_type, bbox, features)
        warnings = []
        if body_count > 1:
            warnings.append("Multiple solid bodies were detected; review assembly assumptions before continuing.")
        if len(compounds) > 0 and body_count > 1:
            warnings.append("Compound geometry was detected; imported assembly structure may be partial.")
        ambiguous_count = sum(1 for c in cylinders if not c.get("classification_verified", False))
        if ambiguous_count > 0:
            warnings.append(
                f"{ambiguous_count} cylindrical face(s) had ambiguous normal/solid verification and were excluded from confirmed holes."
            )

        confidence_score = 0.82
        if body_count > 1:
            confidence_score = 0.7
        if len(compounds) > 0 and body_count > 1:
            confidence_score = min(confidence_score, 0.66)
        if ambiguous_count > 0:
            confidence_score = min(confidence_score, 0.58)

        return {
            "success": True,
            "model_metadata": get_metadata(shape),
            "part_type": part_type,
            "part_kind": import_kind,
            "body_count": body_count,
            "bounding_box": {
                "x": round(bbox.XLength, 2),
                "y": round(bbox.YLength, 2),
                "z": round(bbox.ZLength, 2),
            },
            "volume": round(shape.Volume, 2),
            "area": round(shape.Area, 2),
            "features": features,
            "bootstrap_warnings": warnings,
            "confidence_map": {
                "overall": {
                    "level": "high" if confidence_score >= 0.75 else "medium",
                    "score": confidence_score,
                    "rationale": "STEP bootstrap confidence is derived from direct shape interrogation without reconstructing design intent.",
                },
                "feature_extraction": {
                    "level": "medium" if ambiguous_count > 0 else "high",
                    "score": 0.62 if ambiguous_count > 0 else 0.86,
                    "rationale": "Cylinder features were classified with outward-normal and owning-solid containment cross-checks.",
                },
            },
            "import_diagnostics": {
                "format": "step",
                "import_kind": import_kind,
                "body_count": body_count,
                "conditions": {
                    "empty_import": False,
                    "partial_import": False,
                    "unsupported_import": False,
                    "unstable_import": False,
                },
                "part_vs_assembly": {
                    "classification": import_kind,
                    "source": "solid-body-count",
                    "confidence": 0.78 if import_kind == "part" else 0.68,
                },
                "unit_assumption": {
                    "unit": "mm",
                    "source": "step-default",
                    "assumed": True,
                    "confidence": 0.72,
                    "rationale": "STEP imports default to millimeter assumptions unless stronger unit metadata is available.",
                },
                "warnings": warnings,
            },
            "suggested_config": suggested_config,
        }
    except Exception as exc:
        return _error_result(
            INVALID_STEP_GEOMETRY,
            f"Failed to analyze STEP shape: {filepath}",
            traceback.format_exc()[-4000:] or str(exc),
        )


def main():
    try:
        input_data = read_input()
    except Exception as e:
        respond_error("Failed to parse input", str(e))

    filepath = input_data.get("file")
    if not filepath:
        respond_error("'file' field required in input")

    result = analyze_step(filepath)
    if not result.get("success", False):
        respond_error(
            result.get("error", "STEP analysis failed"),
            details=result.get("details"),
            code=result.get("code"),
        )
    respond(result)


# FreeCADCmd executes the selected file under its stem, not __main__. Match
# the invoked filename so ordinary imports still remain side-effect free.
if __name__ == "__main__" or (
    len(sys.argv) > 1
    and os.path.realpath(sys.argv[1]) == os.path.realpath(__file__)
):
    main()
