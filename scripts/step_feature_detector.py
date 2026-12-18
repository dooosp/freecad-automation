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

# Pre-defined geometric tolerances (mm / deg) anchored to OCCT precision (1e-7 mm)
# and STEP AP214/AP203 export/import round-trip drift (~1e-4 to 1e-2 mm).
OCCT_LINEAR_TOL_MM = 1e-4
COAXIAL_DIST_TOL_MM = 0.25
BOLT_RADIUS_TOL_MM = 0.15
BOLT_RADIUS_REL_TOL = 0.02
BOLT_AXIS_ANGLE_TOL_DEG = 1.5
BOLT_PLANE_OFFSET_TOL_MM = 2.0
BOLT_MIN_PCD_MM = 2.0
BOLT_MAX_REL_DEVIATION = 0.05
BOLT_MAX_RMS_REL_DEVIATION = 0.03
BOLT_FULL_ANGLE_TOL_DEG = 5.0
BOLT_PARTIAL_ANGLE_TOL_DEG = 3.0
CENTRAL_BORE_AXIS_ANGLE_TOL_DEG = 2.0
CENTRAL_BORE_PATTERN_DIST_RATIO = 0.15
CENTRAL_BORE_PART_DIST_RATIO = 0.15
FILLET_MAX_SPAN_DEG = 200.0
FILLET_G1_MAX_ANGLE_DEG = 10.0
CHAMFER_ANGLE_MIN_DEG = 20.0
CHAMFER_ANGLE_MAX_DEG = 70.0
CHAMFER_MIN_NEIGHBOR_ANGLE_DEG = 35.0
CHAMFER_MAX_ANGLE_SUM_ERR_DEG = 15.0
CHAMFER_MAX_WIDTH_RATIO = 0.25
CHAMFER_MIN_WIDTH_MM = 0.05
SHAFT_MIN_EXT_CYL_AREA_RATIO = 0.40
SHAFT_MIN_LD_RATIO = 2.0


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
    # Clamp STEP round-trip micro-noise around 0 before picking canonical sign.
    cleaned = tuple(0.0 if abs(c) < 1e-6 else c for c in u)
    u = _normalize_vec(cleaned) or u
    for comp in u:
        if abs(comp) > 1e-5:
            res = u if comp > 0 else (-u[0], -u[1], -u[2])
            return tuple(0.0 if abs(c) < 1e-6 else c for c in res)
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


def _radial_epsilon(radius, height):
    local_scale = min(radius, height) if height > 1e-4 else radius
    base_eps = min(0.05 * local_scale, 0.1)
    if base_eps <= 1e-5:
        base_eps = max(0.05 * local_scale, 2e-5)
    return base_eps


def _probe_solid_radial_sense(owner, pt, r_inward, radius, height, FreeCAD):
    """Probe owning solid at P + eps*r (toward axis) and P - eps*r (away from axis)."""
    if owner is None:
        return "ambiguous"
    base_eps = _radial_epsilon(radius, height)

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


def _radial_votes(owner, probes, radius, height, FreeCAD, Part):
    """Keep a scalar isInside cross-check and batch the other OCCT point pairs.

    Classifying every point separately rebuilds the solid classifier repeatedly.
    Fall back to the original multi-epsilon probe on ambiguous intersections.
    """
    def scalar(pair):
        return _probe_solid_radial_sense(owner, *pair, radius, height, FreeCAD)

    if owner is None or len(probes) < 3:
        return [scalar(pair) for pair in probes]
    first = scalar(probes[0])
    if first == "ambiguous":
        return [first] * len(probes)
    eps = _radial_epsilon(radius, height)
    points = [FreeCAD.Vector(*_vec_add(p, _vec_scale(r, sign * eps)))
              for p, r in probes[1:] for sign in (1, -1)]
    try:
        interior = Part.makeCompound([Part.Vertex(p) for p in points]).common(owner)
        hits = [v.Point for v in interior.Vertexes]
        inside = [any((p - h).Length < 1e-7 for h in hits) for p in points]
    except Exception:
        return [first] + [scalar(pair) for pair in probes[1:]]
    votes = [first]
    for i, pair in enumerate(probes[1:]):
        plus, minus = inside[2*i:2*i+2]
        if plus == minus:
            votes.append(scalar(pair))
        else:
            votes.append("external" if plus else "internal")
    return votes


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
            "solid_index": primary["_solid_index"],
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
        probes = []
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
            probes.append((pt, r_inward))

        solid_votes = _radial_votes(owner, probes, radius, height, FreeCAD, Part)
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
            "solid_index": solid_idx,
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


def _point_to_line_distance_3d(point, line_origin, line_axis):
    """3D perpendicular distance from point to infinite line (line_origin, line_axis)."""
    delta = _vec_sub(point, line_origin)
    proj = _vec_scale(line_axis, _vec_dot(delta, line_axis))
    return _vec_norm(_vec_sub(delta, proj))


def _angle_between_unit_vectors_deg(a, b):
    cos_val = max(-1.0, min(1.0, _vec_dot(a, b)))
    return math.degrees(math.acos(cos_val))


def _solve_linear_3x3(mat, rhs):
    """Solve 3x3 linear system with partial pivoting; returns None if singular."""
    a = [list(map(float, row)) + [float(rhs[i])] for i, row in enumerate(mat)]
    for col in range(3):
        pivot = max(range(col, 3), key=lambda r: abs(a[r][col]))
        if abs(a[pivot][col]) < 1e-12:
            return None
        if pivot != col:
            a[col], a[pivot] = a[pivot], a[col]
        piv_val = a[col][col]
        for j in range(col, 4):
            a[col][j] /= piv_val
        for r in range(3):
            if r == col:
                continue
            factor = a[r][col]
            for j in range(col, 4):
                a[r][j] -= factor * a[col][j]
    return (a[0][3], a[1][3], a[2][3])


def _circumcircle_3pts_2d(p1, p2, p3):
    """Exact 2D circumcircle (cx, cy, R) of 3 non-collinear points, or None."""
    x1, y1 = p1
    x2, y2 = p2
    x3, y3 = p3
    d12 = (x2 - x1) ** 2 + (y2 - y1) ** 2
    d23 = (x3 - x2) ** 2 + (y3 - y2) ** 2
    d31 = (x1 - x3) ** 2 + (y1 - y3) ** 2
    max_sq = max(d12, d23, d31)
    if max_sq < 1e-9:
        return None
    det = 2.0 * (x1 * (y2 - y3) + x2 * (y3 - y1) + x3 * (y1 - y2))
    if abs(det) <= 1e-3 * max_sq:
        return None
    s1 = x1 * x1 + y1 * y1
    s2 = x2 * x2 + y2 * y2
    s3 = x3 * x3 + y3 * y3
    cx = (s1 * (y2 - y3) + s2 * (y3 - y1) + s3 * (y1 - y2)) / det
    cy = (s1 * (x3 - x2) + s2 * (x1 - x3) + s3 * (x2 - x1)) / det
    r = math.hypot(x1 - cx, y1 - cy)
    if not math.isfinite(r) or r <= 1e-6:
        return None
    return cx, cy, r


def _fit_circle_2d_lsq(points_2d):
    """Least-squares 2D circle fit (Kasa initialization + Gauss-Newton geometric refinement).

    Returns dict {cx, cy, radius, residual_rms_mm, residual_max_mm, relative_deviation, rms_relative_deviation}
    or None if points are collinear or degenerate.
    """
    n = len(points_2d)
    if n < 3:
        return None

    mx = sum(p[0] for p in points_2d) / n
    my = sum(p[1] for p in points_2d) / n
    uv = [(p[0] - mx, p[1] - my) for p in points_2d]

    # Reject collinear / near-collinear configurations via 2x2 covariance eigenvalues.
    sxx = sum(u * u for u, _ in uv)
    syy = sum(v * v for _, v in uv)
    sxy = sum(u * v for u, v in uv)
    trace = sxx + syy
    if trace <= 1e-9:
        return None
    disc = math.sqrt(max(0.0, (sxx - syy) ** 2 + 4.0 * sxy * sxy))
    lam_max = 0.5 * (trace + disc)
    lam_min = 0.5 * (trace - disc)
    if lam_max <= 1e-9 or (lam_min / lam_max) < 1e-4:
        return None

    # Kasa algebraic circle initialization: 2*u*a + 2*v*b + c = u^2 + v^2
    suu = sum(u * u for u, _ in uv)
    svv = sum(v * v for _, v in uv)
    suv = sum(u * v for u, v in uv)
    su = sum(u for u, _ in uv)
    sv = sum(v for _, v in uv)
    su3 = sum(u * (u * u + v * v) for u, v in uv)
    sv3 = sum(v * (u * u + v * v) for u, v in uv)
    sr2 = sum(u * u + v * v for u, v in uv)

    mat = [
        [2.0 * suu, 2.0 * suv, su],
        [2.0 * suv, 2.0 * svv, sv],
        [2.0 * su, 2.0 * sv, float(n)],
    ]
    sol = _solve_linear_3x3(mat, [su3, sv3, sr2])
    if sol is None:
        return None
    a, b, c = sol
    r_sq = a * a + b * b + c
    if r_sq <= 1e-9:
        return None
    r = math.sqrt(r_sq)

    # Gauss-Newton geometric refinement minimizing sum((d_i - R)^2)
    for _ in range(12):
        dists = [math.hypot(u - a, v - b) for u, v in uv]
        if any(d < 1e-9 for d in dists):
            break
        r = sum(dists) / n
        j00 = j01 = j11 = 0.0
        g0 = g1 = 0.0
        mean_ux = sum((u - a) / d for (u, _), d in zip(uv, dists)) / n
        mean_vy = sum((v - b) / d for (_, v), d in zip(uv, dists)) / n
        for (u, v), d in zip(uv, dists):
            jx = -((u - a) / d - mean_ux)
            jy = -((v - b) / d - mean_vy)
            res = d - r
            j00 += jx * jx
            j01 += jx * jy
            j11 += jy * jy
            g0 += jx * res
            g1 += jy * res
        det = j00 * j11 - j01 * j01
        if abs(det) < 1e-12:
            break
        da = -(j11 * g0 - j01 * g1) / det
        db = -(-j01 * g0 + j00 * g1) / det
        a += da
        b += db
        if math.hypot(da, db) < 1e-10:
            break

    cx = mx + a
    cy = my + b
    dists = [math.hypot(p[0] - cx, p[1] - cy) for p in points_2d]
    r = sum(dists) / n
    if not math.isfinite(r) or r <= 1e-6:
        return None
    residuals = [abs(d - r) for d in dists]
    max_res = max(residuals)
    rms_res = math.sqrt(sum(e * e for e in residuals) / n)
    return {
        "cx": cx,
        "cy": cy,
        "radius": r,
        "residual_rms_mm": rms_res,
        "residual_max_mm": max_res,
        "relative_deviation": max_res / r,
        "rms_relative_deviation": rms_res / r,
    }


def _check_bolt_angular_regularity(points_2d, cx, cy):
    """Validate angular distribution so arbitrary 3-point sets or rectangles are rejected.

    Accepts:
    - Full regular N-hole circle (N >= 3): all N gaps within tolerance of 360/N.
    - Partial regular circle with one omitted position, or two isolated
      omissions when at least 80% of the pitch positions are populated.
    """
    n = len(points_2d)
    if n < 3:
        return False, "too_few", []
    angles = sorted(math.degrees(math.atan2(p[1] - cy, p[0] - cx)) % 360.0 for p in points_2d)
    gaps = [
        (angles[(i + 1) % n] - angles[i]) % 360.0
        for i in range(n)
    ]
    if any(g < 1.0 for g in gaps):
        return False, "overlapping_angles", gaps

    # Case 1: Full regular bolt circle (N slots, all occupied)
    full_pitch = 360.0 / n
    full_tol = min(BOLT_FULL_ANGLE_TOL_DEG, 0.15 * full_pitch)
    if max(abs(g - full_pitch) for g in gaps) <= full_tol:
        return True, "full_regular", gaps

    for missing in (1, 2):
        if n < 4 * missing:
            continue
        part_pitch = 360.0 / (n + missing)
        part_tol = min(BOLT_PARTIAL_ANGLE_TOL_DEG, 0.10 * part_pitch)
        sorted_gaps = sorted(gaps)
        small_ok = all(abs(g - part_pitch) <= part_tol for g in sorted_gaps[:-missing])
        large_ok = all(abs(g - 2.0 * part_pitch) <= part_tol for g in sorted_gaps[-missing:])
        if small_ok and large_ok:
            return True, "partial_regular" if missing == 1 else "partial_two_missing", gaps

    return False, "irregular", gaps


def _evaluate_bolt_subset(sub_holes, sub_pts, group_axis, e1, e2):
    """Fit and validate a candidate bolt circle subset on an axis-perpendicular plane."""
    fit = _fit_circle_2d_lsq(sub_pts)
    if fit is None:
        return None
    avg_hole_r = sum(float(h["radius"]) for h in sub_holes) / len(sub_holes)
    pcd = fit["radius"] * 2.0
    if pcd < max(BOLT_MIN_PCD_MM, avg_hole_r * 2.0 + 0.5):
        return None
    if fit["relative_deviation"] >= BOLT_MAX_REL_DEVIATION:
        return None
    if fit["rms_relative_deviation"] >= BOLT_MAX_RMS_REL_DEVIATION:
        return None
    reg_ok, reg_kind, gaps = _check_bolt_angular_regularity(sub_pts, fit["cx"], fit["cy"])
    if not reg_ok:
        return None

    plane_ts = [_vec_dot(tuple(h["center"]), group_axis) for h in sub_holes]
    avg_plane_t = sum(plane_ts) / len(plane_ts)
    c3d = _vec_add(
        _vec_add(_vec_scale(e1, fit["cx"]), _vec_scale(e2, fit["cy"])),
        _vec_scale(group_axis, avg_plane_t),
    )
    hole_indices = [h["index"] for h in sub_holes]
    return {
        "count": len(sub_holes),
        "solid_index": sub_holes[0].get("solid_index"),
        "hole_radius": round(avg_hole_r, 3),
        "hole_diameter": round(avg_hole_r * 2.0, 3),
        "pcd": round(pcd, 3),
        "center": [round(c3d[0], 3), round(c3d[1], 3), round(c3d[2], 3)],
        "axis": [round(group_axis[0], 6), round(group_axis[1], 6), round(group_axis[2], 6)],
        "axial_plane_offset_mm": round(avg_plane_t, 3),
        "residual_rms_mm": round(fit["residual_rms_mm"], 4),
        "residual_max_mm": round(fit["residual_max_mm"], 4),
        "relative_deviation": round(fit["relative_deviation"], 5),
        "angular_gaps_deg": [round(g, 2) for g in gaps],
        "pattern_regularity": reg_kind,
        "hole_indices": hole_indices,
        "holes": sub_holes,
        "_fit_rms_rel": fit["rms_relative_deviation"],
        "_fit_max_rel": fit["relative_deviation"],
        "_hole_idx_set": frozenset(hole_indices),
    }


def detect_bolt_patterns(cylinders):
    """Detect multi-axis bolt hole circles using 3D axis normalization, plane grouping,
    coaxial deduplication, 2D least-squares fitting, angular regularity, and subset dedup.
    """
    confirmed_holes = []
    for cyl in cylinders:
        if not cyl.get("is_hole"):
            continue
        if cyl.get("radial_sense", "internal") != "internal":
            continue
        if not cyl.get("classification_verified", True):
            continue
        axis = _canonicalize_axis(tuple(cyl["axis"]))
        confirmed_holes.append((cyl, axis))

    if len(confirmed_holes) < 3:
        return []

    axis_cos_min = math.cos(math.radians(BOLT_AXIS_ANGLE_TOL_DEG))

    # Step 1: Cluster confirmed internal holes by canonical axis direction and hole radius.
    ar_clusters = []
    for cyl, axis in confirmed_holes:
        r = float(cyl["radius"])
        placed = False
        for cluster in ar_clusters:
            if cluster["solid_index"] != cyl.get("solid_index"):
                continue
            rep_axis = cluster["axis"]
            rep_r = cluster["avg_r"]
            r_tol = max(BOLT_RADIUS_TOL_MM, BOLT_RADIUS_REL_TOL * max(r, rep_r))
            if abs(_vec_dot(axis, rep_axis)) >= axis_cos_min and abs(r - rep_r) <= r_tol:
                cluster["items"].append((cyl, axis))
                n_items = len(cluster["items"])
                cluster["avg_r"] = sum(float(c["radius"]) for c, _ in cluster["items"]) / n_items
                # Recompute canonical average axis aligned to first member
                ax0 = cluster["items"][0][1]
                ax_sum = (0.0, 0.0, 0.0)
                for _, ax in cluster["items"]:
                    aligned = ax if _vec_dot(ax, ax0) >= 0 else _vec_scale(ax, -1.0)
                    ax_sum = _vec_add(ax_sum, aligned)
                cluster["axis"] = _canonicalize_axis(ax_sum)
                placed = True
                break
        if not placed:
            ar_clusters.append({"solid_index": cyl.get("solid_index"), "axis": axis, "avg_r": r, "items": [(cyl, axis)]})

    bolt_circles = []
    for cluster in ar_clusters:
        if len(cluster["items"]) < 3:
            continue
        group_axis = cluster["axis"]
        e1, e2 = _orthonormal_basis(group_axis)

        # Step 2: Partition by axial plane offset along group_axis.
        with_t = sorted(
            [(_vec_dot(tuple(c["center"]), group_axis), c) for c, _ in cluster["items"]],
            key=lambda pair: pair[0],
        )
        plane_groups = [[with_t[0]]]
        for item in with_t[1:]:
            if abs(item[0] - plane_groups[-1][-1][0]) <= BOLT_PLANE_OFFSET_TOL_MM:
                plane_groups[-1].append(item)
            else:
                plane_groups.append([item])

        for pgroup in plane_groups:
            if len(pgroup) < 3:
                continue

            # Step 3: Deduplicate coaxial holes projected onto (e1, e2).
            deduped = []
            for _, cyl in pgroup:
                c3 = tuple(cyl["center"])
                p2d = (_vec_dot(c3, e1), _vec_dot(c3, e2))
                coax_tol = max(COAXIAL_DIST_TOL_MM, 0.25 * float(cyl["radius"]))
                merged_idx = None
                for k, (existing_cyl, existing_p2d) in enumerate(deduped):
                    if math.hypot(p2d[0] - existing_p2d[0], p2d[1] - existing_p2d[1]) <= coax_tol:
                        merged_idx = k
                        break
                if merged_idx is None:
                    deduped.append((cyl, p2d))
                else:
                    existing_cyl, _ = deduped[merged_idx]
                    if float(cyl.get("height", 0.0)) > float(existing_cyl.get("height", 0.0)) + 1e-3:
                        deduped[merged_idx] = (cyl, p2d)

            if len(deduped) < 3:
                continue

            group_holes = [item[0] for item in deduped]
            group_pts = [item[1] for item in deduped]

            # Step 4: Try full group first; if rejected (e.g. extra unrelated holes or concentric circles),
            # run bounded triple-seeded consensus search with subset deduplication.
            full_cand = _evaluate_bolt_subset(group_holes, group_pts, group_axis, e1, e2)
            if full_cand is not None:
                bolt_circles.append(_strip_internal_fields(full_cand))
                continue

            k_count = len(group_holes)
            if k_count < 4 or k_count > 28:
                continue

            max_span = max(
                math.hypot(group_pts[i][0] - group_pts[j][0], group_pts[i][1] - group_pts[j][1])
                for i in range(k_count)
                for j in range(i + 1, k_count)
            )
            seen_subsets = set()
            candidates = []

            for i in range(k_count):
                for j in range(i + 1, k_count):
                    for k in range(j + 1, k_count):
                        circ = _circumcircle_3pts_2d(group_pts[i], group_pts[j], group_pts[k])
                        if circ is None:
                            continue
                        cx, cy, r_est = circ
                        if r_est < BOLT_MIN_PCD_MM * 0.5 or r_est > max_span * 4.0:
                            continue
                        inliers = [
                            m for m, pt in enumerate(group_pts)
                            if abs(math.hypot(pt[0] - cx, pt[1] - cy) - r_est) / r_est < BOLT_MAX_REL_DEVIATION
                        ]
                        if len(inliers) < 3:
                            continue
                        key = tuple(inliers)
                        if key in seen_subsets:
                            continue
                        seen_subsets.add(key)
                        cand = _evaluate_bolt_subset(
                            [group_holes[m] for m in inliers],
                            [group_pts[m] for m in inliers],
                            group_axis,
                            e1,
                            e2,
                        )
                        if cand is not None:
                            candidates.append(cand)

            # Rank by maximal supporting hole count, then tighter residual fit, and eliminate subsets/overlaps.
            candidates.sort(key=lambda c: (-c["count"], c["_fit_rms_rel"], c["_fit_max_rel"], c["pcd"]))
            accepted_sets = []
            for cand in candidates:
                idx_set = cand["_hole_idx_set"]
                if any(idx_set.issubset(acc) or len(idx_set & acc) >= 2 for acc in accepted_sets):
                    continue
                accepted_sets.append(idx_set)
                bolt_circles.append(_strip_internal_fields(cand))

    bolt_circles.sort(key=lambda bc: (-bc["count"], bc["pcd"], bc["hole_diameter"]))
    # Two adjacent steps on the same set of axes describe one pattern.
    # Keep the smaller pilot diameter and never merge remote planes.
    distinct = []
    for circle in bolt_circles:
        if not any(_same_stepped_pattern(prev, circle) for prev in distinct):
            distinct.append(circle)
    return distinct


def _same_stepped_pattern(a, b):
    if (a["count"] != b["count"] or a["holes"][0].get("solid_index") != b["holes"][0].get("solid_index")
            or abs(a["pcd"] - b["pcd"]) > COAXIAL_DIST_TOL_MM
            or abs(_vec_dot(a["axis"], b["axis"])) < math.cos(math.radians(BOLT_AXIS_ANGLE_TOL_DEG))):
        return False
    for h in a["holes"]:
        if not any(
            _point_to_line_distance_3d(k["center"], h["center"], h["axis"]) <= COAXIAL_DIST_TOL_MM
            and abs(abs(_vec_dot(_vec_sub(h["center"], k["center"]), h["axis"]))
                    - (h["height"] + k["height"]) / 2) <= COAXIAL_DIST_TOL_MM
            for k in b["holes"]
        ):
            return False
    return True


def _collect_shape_sample_points(shape):
    """Collect rotation-invariant boundary points (discretized curved edges + vertices)."""
    pts = []
    for edge in getattr(shape, "Edges", []) or []:
        try:
            length = float(getattr(edge, "Length", 0.0))
            if length > 1e-6:
                cname = type(getattr(edge, "Curve", None)).__name__
                if cname == "Line":
                    for v in edge.Vertexes:
                        pts.append(_vec_tuple(v.Point))
                else:
                    for p in edge.discretize(Number=17):
                        pts.append(_vec_tuple(p))
            else:
                for v in edge.Vertexes:
                    pts.append(_vec_tuple(v.Point))
        except Exception:
            for v in getattr(edge, "Vertexes", []) or []:
                pts.append(_vec_tuple(v.Point))
    if not pts:
        for v in getattr(shape, "Vertexes", []) or []:
            pts.append(_vec_tuple(v.Point))
    return pts


def _shape_principal_axes_and_extents(shape, sample_pts=None):
    """Compute rotation-invariant principal axes of inertia and projected extents."""
    solids = list(getattr(shape, "Solids", []) or [])
    axes = []
    if solids:
        try:
            # Prefer largest solid's PrincipalProperties for single/dominant body orientation.
            main_solid = max(solids, key=lambda s: float(getattr(s, "Volume", 0.0)))
            pp = main_solid.PrincipalProperties
            for key in ("FirstAxisOfInertia", "SecondAxisOfInertia", "ThirdAxisOfInertia"):
                v = pp.get(key) if isinstance(pp, dict) else None
                if v is not None:
                    u = _normalize_vec(_vec_tuple(v))
                    if u is not None:
                        axes.append(u)
        except Exception:
            axes = []

    if len(axes) != 3:
        axes = [(1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0)]

    pts = sample_pts if sample_pts is not None else _collect_shape_sample_points(shape)
    if not pts:
        bb = shape.BoundBox
        return axes, sorted([float(bb.XLength), float(bb.YLength), float(bb.ZLength)])

    extents = []
    for ax in axes:
        ts = [_vec_dot(p, ax) for p in pts]
        extents.append(max(ts) - min(ts))
    return axes, sorted(extents)


def _shape_center_of_mass(shape, bbox):
    solids = list(getattr(shape, "Solids", []) or []) if shape is not None else []
    if solids:
        total_vol = 0.0
        weighted = (0.0, 0.0, 0.0)
        for s in solids:
            try:
                vol = float(s.Volume)
                com = _vec_tuple(s.CenterOfMass)
                if vol > 0 and all(math.isfinite(x) for x in com):
                    total_vol += vol
                    weighted = _vec_add(weighted, _vec_scale(com, vol))
            except Exception:
                continue
        if total_vol > 0:
            return _vec_scale(weighted, 1.0 / total_vol)
    return (
        (float(bbox.XMin) + float(bbox.XMax)) * 0.5,
        (float(bbox.YMin) + float(bbox.YMax)) * 0.5,
        (float(bbox.ZMin) + float(bbox.ZMax)) * 0.5,
    )


def find_central_bore(cylinders, bbox, bolt_circles=None, shape=None):
    """Find central bore using 3D perpendicular distance and axis alignment against
    detected bolt patterns (priority 1) or 3D part center (priority 2).
    """
    bolt_hole_ids = set()
    for bc in bolt_circles or []:
        for hid in bc.get("hole_indices", []):
            bolt_hole_ids.add(hid)
        for h in bc.get("holes", []):
            if "index" in h:
                bolt_hole_ids.add(h["index"])

    candidates = []
    for cyl in cylinders:
        if not cyl.get("is_hole"):
            continue
        if cyl.get("radial_sense", "internal") != "internal":
            continue
        if not cyl.get("classification_verified", True):
            continue
        if cyl.get("index") in bolt_hole_ids:
            continue
        candidates.append(cyl)

    if not candidates:
        return None

    axis_cos_min = math.cos(math.radians(CENTRAL_BORE_AXIS_ANGLE_TOL_DEG))

    # Priority 1: Coaxial with a detected bolt circle's 3D center and axis.
    pattern_matches = []
    for bc in bolt_circles or []:
        bc_c = bc.get("center") or [0.0, 0.0, 0.0]
        bc_center = (float(bc_c[0]), float(bc_c[1]), float(bc_c[2]) if len(bc_c) >= 3 else 0.0)
        bc_axis = _canonicalize_axis(tuple(bc.get("axis", (0.0, 0.0, 1.0))))
        dist_limit = max(2.0, CENTRAL_BORE_PATTERN_DIST_RATIO * (float(bc.get("pcd", 0.0)) * 0.5))
        for cyl in candidates:
            cyl_axis = _canonicalize_axis(tuple(cyl["axis"]))
            align = abs(_vec_dot(cyl_axis, bc_axis))
            if align < axis_cos_min:
                continue
            perp = _point_to_line_distance_3d(bc_center, tuple(cyl["center"]), cyl_axis)
            if perp <= dist_limit:
                pattern_matches.append((float(cyl["radius"]), -perp, align, perp, cyl))

    if pattern_matches:
        pattern_matches.sort(key=lambda item: (item[0], item[1]), reverse=True)
        _, _, align, perp, winner = pattern_matches[0]
        enriched = dict(winner)
        enriched["central_bore_reference"] = "bolt_circle"
        enriched["axis_alignment"] = round(align, 6)
        enriched["center_distance_3d_mm"] = round(perp, 4)
        return enriched

    # Priority 2: Aligned near 3D part center (rotation-invariant when shape is available).
    part_center = _shape_center_of_mass(shape, bbox)
    sample_pts = _collect_shape_sample_points(shape) if shape is not None else None
    principal_axes = (
        _shape_principal_axes_and_extents(shape, sample_pts)[0]
        if shape is not None
        else [(1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0)]
    )
    bbox_corners = [
        (x, y, z)
        for x in (float(bbox.XMin), float(bbox.XMax))
        for y in (float(bbox.YMin), float(bbox.YMax))
        for z in (float(bbox.ZMin), float(bbox.ZMax))
    ]

    part_matches = []
    for cyl in candidates:
        cyl_axis = _canonicalize_axis(tuple(cyl["axis"]))
        e1, e2 = _orthonormal_basis(cyl_axis)
        pts_for_span = sample_pts if sample_pts else bbox_corners
        s1_vals = [_vec_dot(p, e1) for p in pts_for_span]
        s2_vals = [_vec_dot(p, e2) for p in pts_for_span]
        min_transverse = min(max(s1_vals) - min(s1_vals), max(s2_vals) - min(s2_vals))
        perp = _point_to_line_distance_3d(part_center, tuple(cyl["center"]), cyl_axis)
        if min_transverse > 1e-6 and perp <= CENTRAL_BORE_PART_DIST_RATIO * min_transverse:
            principal_align = max(abs(_vec_dot(cyl_axis, pax)) for pax in principal_axes)
            part_matches.append((float(cyl["radius"]), -perp, principal_align, perp, cyl))

    if not part_matches:
        return None

    part_matches.sort(key=lambda item: (item[0], item[1]), reverse=True)
    _, _, align, perp, winner = part_matches[0]
    enriched = dict(winner)
    enriched["central_bore_reference"] = "part_center"
    enriched["axis_alignment"] = round(align, 6)
    enriched["center_distance_3d_mm"] = round(perp, 4)
    return enriched


def _build_face_edge_adjacency(faces):
    """Map every topological edge to its incident faces using spatial bucketing + isSame.

    Returns:
      face_neighbors: dict[face_idx -> list[(neighbor_face_idx, shared_edge)]]
      seam_edge_count: int (for diagnostics)
    """
    buckets = {}
    unique_edges = []  # each: {"edge": Edge, "face_counts": {face_idx: count}}

    for f_idx, face in enumerate(faces):
        for edge in getattr(face, "Edges", []) or []:
            try:
                elen = float(getattr(edge, "Length", 0.0))
                if elen <= OCCT_LINEAR_TOL_MM:
                    continue
                com = edge.CenterOfMass
                key = (round(elen, 1), round(com.x, 1), round(com.y, 1), round(com.z, 1))
            except Exception:
                continue

            matched = None
            for uid in buckets.get(key, ()):
                try:
                    if edge.isSame(unique_edges[uid]["edge"]):
                        matched = uid
                        break
                except Exception:
                    continue
            if matched is None:
                # Also check neighboring quantized buckets when edge center lies near 0.05 rounding boundary.
                for uid, rec in enumerate(unique_edges):
                    try:
                        if abs(rec["length"] - elen) <= 1e-2 and edge.isSame(rec["edge"]):
                            matched = uid
                            break
                    except Exception:
                        continue
            if matched is None:
                uid = len(unique_edges)
                unique_edges.append({"edge": edge, "length": elen, "face_counts": {f_idx: 1}})
                buckets.setdefault(key, []).append(uid)
            else:
                fc = unique_edges[matched]["face_counts"]
                fc[f_idx] = fc.get(f_idx, 0) + 1

    face_neighbors = {i: [] for i in range(len(faces))}
    for rec in unique_edges:
        fc = rec["face_counts"]
        # Exclude seam edges (single face closed on itself or edge appearing twice on the same face)
        # and free boundary edges.
        if len(fc) < 2:
            continue
        non_seam_faces = [fi for fi, cnt in fc.items() if cnt == 1]
        if len(non_seam_faces) < 2:
            continue
        edge = rec["edge"]
        for idx_a in range(len(non_seam_faces)):
            fa = non_seam_faces[idx_a]
            for idx_b in range(idx_a + 1, len(non_seam_faces)):
                fb = non_seam_faces[idx_b]
                face_neighbors[fa].append((fb, edge))
                face_neighbors[fb].append((fa, edge))
    return face_neighbors


def _sample_shared_edge_normals(face_a, face_b, edge):
    """Sample outward normal angles between face_a and face_b at interior points of shared edge."""
    try:
        t0, t1 = float(edge.FirstParameter), float(edge.LastParameter)
        if not (math.isfinite(t0) and math.isfinite(t1)) or abs(t1 - t0) < 1e-9:
            return None
    except Exception:
        return None

    samples = []
    for frac in (0.25, 0.5, 0.75):
        t = t0 + (t1 - t0) * frac
        try:
            pt_vec = edge.valueAt(t)
            ua, va = face_a.Surface.parameter(pt_vec)
            ub, vb = face_b.Surface.parameter(pt_vec)
            na = _normalize_vec(_vec_tuple(face_a.normalAt(ua, va)))
            nb = _normalize_vec(_vec_tuple(face_b.normalAt(ub, vb)))
            if na is None or nb is None:
                continue
            ang = _angle_between_unit_vectors_deg(na, nb)
            samples.append((_vec_tuple(pt_vec), na, nb, ang))
        except Exception:
            continue

    if not samples:
        return None
    angles = [s[3] for s in samples]
    return {
        "avg_angle_deg": sum(angles) / len(angles),
        "max_angle_deg": max(angles),
        "min_angle_deg": min(angles),
        "samples": samples,
    }


def _are_coaxial_same_cylinders(face_a, face_b):
    sa, sb = face_a.Surface, face_b.Surface
    if type(sa).__name__ != "Cylinder" or type(sb).__name__ != "Cylinder":
        return False
    ra, rb = float(sa.Radius), float(sb.Radius)
    if abs(ra - rb) > max(1e-3, 1e-4 * max(ra, rb)):
        return False
    ax_a = _canonicalize_axis(_vec_tuple(sa.Axis))
    ax_b = _canonicalize_axis(_vec_tuple(sb.Axis))
    return _axes_collinear(_vec_tuple(sa.Center), ax_a, _vec_tuple(sb.Center), ax_b, ra)


def _are_coaxial_same_toroids(face_a, face_b):
    sa, sb = face_a.Surface, face_b.Surface
    if type(sa).__name__ != "Toroid" or type(sb).__name__ != "Toroid":
        return False
    if abs(float(sa.MajorRadius) - float(sb.MajorRadius)) > 1e-2:
        return False
    if abs(float(sa.MinorRadius) - float(sb.MinorRadius)) > 1e-2:
        return False
    ax_a = _canonicalize_axis(_vec_tuple(sa.Axis))
    ax_b = _canonicalize_axis(_vec_tuple(sb.Axis))
    if abs(_vec_dot(ax_a, ax_b)) < 1.0 - 1e-4:
        return False
    return _vec_norm(_vec_sub(_vec_tuple(sa.Center), _vec_tuple(sb.Center))) <= 1e-2


def _measure_plane_chamfer_width(face, n_chamfer, n_main):
    """Measure exact bevel width across a planar chamfer perpendicular to its hinge edge."""
    slope_raw = _vec_sub(n_main, _vec_scale(n_chamfer, _vec_dot(n_main, n_chamfer)))
    d_slope = _normalize_vec(slope_raw)
    if d_slope is None:
        return None
    pts = []
    for edge in getattr(face, "Edges", []) or []:
        try:
            elen = float(getattr(edge, "Length", 0.0))
            if elen > 1e-6:
                for p in edge.discretize(Number=9):
                    pts.append(_vec_tuple(p))
            else:
                for v in edge.Vertexes:
                    pts.append(_vec_tuple(v.Point))
        except Exception:
            for v in getattr(edge, "Vertexes", []) or []:
                pts.append(_vec_tuple(v.Point))
    if not pts:
        return None
    proj = [_vec_dot(p, d_slope) for p in pts]
    return max(proj) - min(proj)


def _measure_cone_chamfer_width(face):
    """Measure exact slant bevel width along the cone generator (meridian) direction."""
    u0, u1, v0, v1 = face.ParameterRange
    u_mid = (u0 + u1) * 0.5
    try:
        p0 = _vec_tuple(face.valueAt(u_mid, v0))
        p1 = _vec_tuple(face.valueAt(u_mid, v1))
        width = _vec_norm(_vec_sub(p1, p0))
        if math.isfinite(width) and width > 1e-6:
            return width
    except Exception:
        pass
    return None


def _cone_neighbor_normals_at_shared_meridian(cone_face, nb1, nb2):
    """Evaluate cone and both neighbor outward normals along a common cone meridian u."""
    try:
        p1_mid = nb1["samples"][len(nb1["samples"]) // 2][0]
        n1_mid = nb1["samples"][len(nb1["samples"]) // 2][2]
        import FreeCAD
        u_ref, _ = cone_face.Surface.parameter(FreeCAD.Vector(*p1_mid))
        # Pick sample on edge2 whose cone u-parameter is closest to u_ref, or evaluate directly.
        best_n2 = None
        best_du = float("inf")
        edge2 = nb2["edge"]
        t0, t1 = float(edge2.FirstParameter), float(edge2.LastParameter)
        for k in range(9):
            t = t0 + (t1 - t0) * (k / 8.0)
            pt_vec = edge2.valueAt(t)
            u2, _ = cone_face.Surface.parameter(pt_vec)
            du = abs((u2 - u_ref + math.pi) % (2.0 * math.pi) - math.pi)
            if du < best_du:
                ub, vb = nb2["face"].Surface.parameter(pt_vec)
                n2 = _normalize_vec(_vec_tuple(nb2["face"].normalAt(ub, vb)))
                if n2 is not None:
                    best_du = du
                    best_n2 = n2
        if best_n2 is not None:
            return n1_mid, best_n2
    except Exception:
        pass
    return nb1["samples"][len(nb1["samples"]) // 2][2], nb2["samples"][len(nb2["samples"]) // 2][2]


def detect_fillets_chamfers(shape, cylinders=None, face_neighbors=None, min_part_dim=None):
    """Detect face-level G1 fillets (partial Cylinder/Toroid) and narrow Plane/Cone chamfers.

    - Fillets: curvature angular span <= 200 deg, >= 2 distinct non-coaxial adjacent main faces
      with G1 normal continuity (<= 10 deg), excluding seam edges and full bores/cylinders.
    - Chamfers: narrow Plane/Cone faces bridging >= 2 distinct non-coplanar adjacent main faces
      at bevel angles in [20, 70] deg and bevel width <= 0.25 * min_part_dim, recording both
      actual bevel face width (bevel_width_mm) and leg length (leg_size_mm / leg_sizes_mm).
    """
    faces = list(getattr(shape, "Faces", []) or [])
    if not faces:
        return [], []

    if cylinders is None:
        try:
            cylinders = extract_cylinders_from_step(shape, cylinders_only=True, merge_split_faces=True)
        except Exception:
            cylinders = []

    full_cylinder_face_indices = set()
    for cyl in cylinders:
        if cyl.get("is_full_cylinder"):
            for fid in cyl.get("face_indices", [cyl["index"]]):
                full_cylinder_face_indices.add(fid)

    if face_neighbors is None:
        face_neighbors = _build_face_edge_adjacency(faces)

    if min_part_dim is None:
        _, extents = _shape_principal_axes_and_extents(shape)
        min_part_dim = extents[0] if extents and extents[0] > 1e-4 else min(
            float(shape.BoundBox.XLength),
            float(shape.BoundBox.YLength),
            float(shape.BoundBox.ZLength),
        )

    fillets = []
    chamfers = []

    for i, face in enumerate(faces):
        surf = face.Surface
        sname = type(surf).__name__
        neighbors = face_neighbors.get(i, [])
        if not neighbors:
            continue

        # --- 1) G1 Fillet detection: partial Cylinder or Toroid ---
        if sname in ("Cylinder", "Toroid"):
            if i in full_cylinder_face_indices:
                continue
            u0, u1, v0, v1 = face.ParameterRange
            if sname == "Cylinder":
                curv_span_deg = abs(u1 - u0) * 180.0 / math.pi
                fillet_radius = float(surf.Radius)
            else:
                # OCCT Toroid: u = major revolution angle, v = minor cross-section profile angle.
                curv_span_deg = abs(v1 - v0) * 180.0 / math.pi
                fillet_radius = float(surf.MinorRadius)

            if curv_span_deg > FILLET_MAX_SPAN_DEG or curv_span_deg < 5.0:
                continue

            g1_neighbors = {}
            for nb_idx, edge in neighbors:
                nb_face = faces[nb_idx]
                if sname == "Cylinder" and _are_coaxial_same_cylinders(face, nb_face):
                    continue
                if sname == "Toroid" and _are_coaxial_same_toroids(face, nb_face):
                    continue
                stats = _sample_shared_edge_normals(face, nb_face, edge)
                if stats is None:
                    continue
                if stats["max_angle_deg"] <= FILLET_G1_MAX_ANGLE_DEG:
                    mid_sample = stats["samples"][len(stats["samples"]) // 2]
                    prev = g1_neighbors.get(nb_idx)
                    if prev is None or stats["max_angle_deg"] < prev["max_angle_deg"]:
                        g1_neighbors[nb_idx] = {
                            "max_angle_deg": stats["max_angle_deg"],
                            "avg_angle_deg": stats["avg_angle_deg"],
                            "nb_normal": mid_sample[2],
                        }

            if len(g1_neighbors) >= 2:
                # Ensure the fillet blends between non-coplanar adjacent surfaces.
                nb_items = list(g1_neighbors.values())
                has_angled_pair = False
                for a_idx in range(len(nb_items)):
                    for b_idx in range(a_idx + 1, len(nb_items)):
                        if _angle_between_unit_vectors_deg(nb_items[a_idx]["nb_normal"], nb_items[b_idx]["nb_normal"]) >= 15.0:
                            has_angled_pair = True
                            break
                    if has_angled_pair:
                        break
                if has_angled_pair:
                    rec = {
                        "index": i,
                        "radius": round(fillet_radius, 3),
                        "surface_type": sname,
                        "angular_span_deg": round(curv_span_deg, 2),
                        "max_g1_angle_deg": round(max(v["max_angle_deg"] for v in nb_items), 3),
                        "adjacent_face_indices": sorted(g1_neighbors.keys()),
                    }
                    if sname == "Toroid":
                        rec["major_radius"] = round(float(surf.MajorRadius), 3)
                    fillets.append(rec)
            continue

        # --- 2) Chamfer detection: narrow Plane or Cone bridging two angled main faces ---
        if sname not in ("Plane", "Cone"):
            continue

        angled_neighbors = {}
        for nb_idx, edge in neighbors:
            nb_face = faces[nb_idx]
            stats = _sample_shared_edge_normals(face, nb_face, edge)
            if stats is None:
                continue
            avg_ang = stats["avg_angle_deg"]
            if not (CHAMFER_ANGLE_MIN_DEG <= avg_ang <= CHAMFER_ANGLE_MAX_DEG):
                continue
            if (stats["max_angle_deg"] - stats["min_angle_deg"]) > 5.0:
                continue
            prev = angled_neighbors.get(nb_idx)
            edge_len = float(getattr(edge, "Length", 0.0))
            if prev is None or edge_len > prev["edge_length"]:
                angled_neighbors[nb_idx] = {
                    "face_idx": nb_idx,
                    "face": nb_face,
                    "edge": edge,
                    "edge_length": edge_len,
                    "angle_deg": avg_ang,
                    "samples": stats["samples"],
                }

        if len(angled_neighbors) < 2:
            continue

        nb_list = sorted(angled_neighbors.values(), key=lambda x: -x["edge_length"])
        best_pair = None
        for idx_a in range(len(nb_list)):
            for idx_b in range(idx_a + 1, len(nb_list)):
                nb1, nb2 = nb_list[idx_a], nb_list[idx_b]
                if sname == "Plane":
                    n_c = nb1["samples"][len(nb1["samples"]) // 2][1]
                    n1 = nb1["samples"][len(nb1["samples"]) // 2][2]
                    n2 = nb2["samples"][len(nb2["samples"]) // 2][2]
                else:
                    n1, n2 = _cone_neighbor_normals_at_shared_meridian(face, nb1, nb2)
                    n_c = None

                alpha = _angle_between_unit_vectors_deg(n1, n2)
                if alpha < CHAMFER_MIN_NEIGHBOR_ANGLE_DEG:
                    continue
                theta1, theta2 = nb1["angle_deg"], nb2["angle_deg"]
                if abs(alpha - (theta1 + theta2)) > CHAMFER_MAX_ANGLE_SUM_ERR_DEG:
                    continue

                if sname == "Plane":
                    bevel_width = _measure_plane_chamfer_width(face, n_c, n1)
                else:
                    bevel_width = _measure_cone_chamfer_width(face)

                if bevel_width is None or bevel_width < CHAMFER_MIN_WIDTH_MM:
                    continue
                if min_part_dim > 1e-4 and bevel_width > CHAMFER_MAX_WIDTH_RATIO * min_part_dim:
                    continue

                # Law of sines relates actual bevel face width W to cut leg lengths L1, L2
                # without conflating bevel width (e.g. 2.828mm for C2) with leg length (2.0mm).
                sin_sum = math.sin(math.radians(theta1 + theta2))
                if abs(sin_sum) > 1e-4:
                    leg1 = bevel_width * math.sin(math.radians(theta2)) / sin_sum
                    leg2 = bevel_width * math.sin(math.radians(theta1)) / sin_sum
                else:
                    leg1 = bevel_width * math.cos(math.radians(theta1))
                    leg2 = bevel_width * math.cos(math.radians(theta2))

                leg_size = (leg1 + leg2) * 0.5 if abs(leg1 - leg2) <= 0.1 else min(leg1, leg2)
                score = abs(alpha - (theta1 + theta2))
                if best_pair is None or score < best_pair["score"]:
                    best_pair = {
                        "score": score,
                        "record": {
                            "index": i,
                            "surface_type": sname,
                            "bevel_width_mm": round(bevel_width, 3),
                            "leg_size_mm": round(leg_size, 3),
                            "leg_sizes_mm": [round(leg1, 3), round(leg2, 3)],
                            "angle_deg": round(min(theta1, theta2), 2),
                            "neighbor_angles_deg": [round(theta1, 2), round(theta2, 2)],
                            "width_to_min_dim_ratio": round(bevel_width / max(min_part_dim, 1e-6), 4),
                            "adjacent_face_indices": sorted([nb1["face_idx"], nb2["face_idx"]]),
                        },
                    }

        if best_pair is not None:
            chamfers.append(best_pair["record"])

    return fillets, chamfers


def _bbox_lower_bound_distance(bb_a, bb_b):
    dx = max(0.0, float(bb_a.XMin) - float(bb_b.XMax), float(bb_b.XMin) - float(bb_a.XMax))
    dy = max(0.0, float(bb_a.YMin) - float(bb_b.YMax), float(bb_b.YMin) - float(bb_a.YMax))
    dz = max(0.0, float(bb_a.ZMin) - float(bb_b.ZMax), float(bb_b.ZMin) - float(bb_a.ZMax))
    return math.sqrt(dx * dx + dy * dy + dz * dz)


def identify_hole_wall_pairs(shape, cylinders, face_neighbors=None, fillets=None, chamfers=None):
    """Identify nearest solid-material lateral wall faces for each confirmed internal hole (A4 handoff).

    Distinguishes primary structural walls (wall_kind='outer_wall') from edge-break features
    (fillets/chamfers -> wall_kind='edge_feature') and neighboring holes ('hole_to_hole'),
    so an edge chamfer near a hole rim never hides the primary outer wall distance.
    """
    import FreeCAD

    faces = list(getattr(shape, "Faces", []) or [])
    solids = list(getattr(shape, "Solids", []) or [])
    if not faces or not solids or not cylinders:
        return []

    if face_neighbors is None:
        face_neighbors = _build_face_edge_adjacency(faces)

    edge_feature_fids = set()
    for f in fillets or []:
        if "index" in f:
            edge_feature_fids.add(f["index"])
    for c in chamfers or []:
        if "index" in c:
            edge_feature_fids.add(c["index"])

    solid_face_lists = [list(getattr(s, "Faces", []) or []) for s in solids]
    face_to_solid = {}
    solid_to_fids = {s_idx: [] for s_idx in range(len(solids))}
    for f_idx, face in enumerate(faces):
        s_idx = _find_owning_solid_index(face, solid_face_lists)
        if s_idx is not None:
            face_to_solid[f_idx] = s_idx
            solid_to_fids[s_idx].append(f_idx)

    confirmed_holes = [
        c for c in cylinders
        if c.get("is_hole") and c.get("radial_sense", "internal") == "internal" and c.get("classification_verified", True)
    ]
    if not confirmed_holes:
        return []

    confirmed_hole_fids = {
        fid for c in confirmed_holes for fid in c.get("face_indices", [c["index"]])
    }
    hole_by_fid = {}
    for c in confirmed_holes:
        for fid in c.get("face_indices", [c["index"]]):
            hole_by_fid[fid] = c

    face_bboxes = [f.BoundBox for f in faces]
    pairs = []

    for cyl in confirmed_holes:
        hole_fids = list(cyl.get("face_indices", [cyl["index"]]))
        owner_idx = face_to_solid.get(hole_fids[0])
        if owner_idx is None:
            continue
        owner = solids[owner_idx]
        hole_axis = _canonicalize_axis(tuple(cyl["axis"]))
        hole_center = tuple(cyl["center"])
        hole_radius = float(cyl["radius"])
        hole_height = max(float(cyl.get("height", 0.0)), 0.1)

        excluded = set(hole_fids)
        for fid in hole_fids:
            for nb_idx, _ in face_neighbors.get(fid, []):
                excluded.add(nb_idx)

        best_by_kind = {"outer_wall": None, "edge_feature": None, "hole_to_hole": None}

        candidates = sorted(
            (min(_bbox_lower_bound_distance(face_bboxes[fid], face_bboxes[i]) for fid in hole_fids), i)
            for i in solid_to_fids[owner_idx] if i not in excluded
        )
        for min_bb_lb, other_idx in candidates:
            is_other_hole = other_idx in confirmed_hole_fids
            if is_other_hole:
                other_cyl = hole_by_fid.get(other_idx)
                if other_cyl is not None:
                    other_axis = _canonicalize_axis(tuple(other_cyl["axis"]))
                    if _axes_collinear(hole_center, hole_axis, tuple(other_cyl["center"]), other_axis, max(hole_radius, float(other_cyl["radius"]))):
                        continue
                wall_kind = "hole_to_hole"
            elif other_idx in edge_feature_fids:
                wall_kind = "edge_feature"
            else:
                wall_kind = "outer_wall"

            current_best = best_by_kind[wall_kind]
            current_cap = current_best["_raw_dist"] if current_best is not None else float("inf")
            if min_bb_lb >= current_cap:
                continue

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
            # Require predominantly lateral/radial direction perpendicular to the hole axis.
            if abs(_vec_dot(dir_u, hole_axis)) >= 0.5:
                continue

            # Verify continuous solid material along the hole-to-wall segment.
            # When parallel surfaces return endpoints on a shared cap plane, nudge slightly
            # along the hole axis toward hole_center to confirm interior solid material
            # while still rejecting open air gaps across U-channels/brackets.
            inside_tol = min(1e-4, min_dist * 0.05)
            axial_to_center = _vec_dot(_vec_sub(hole_center, p_h), hole_axis)
            nudge_mag = min(0.5, 0.1 * hole_height, 0.25 * min_dist)
            nudge_vec = (
                _vec_scale(hole_axis, nudge_mag if axial_to_center >= 0 else -nudge_mag)
                if abs(axial_to_center) > 1e-4
                else (0.0, 0.0, 0.0)
            )

            material_ok = True
            for frac in (0.25, 0.5, 0.75):
                probe = _vec_add(p_h, _vec_scale(_vec_sub(p_w, p_h), frac))
                try:
                    if owner.isInside(FreeCAD.Vector(*probe), inside_tol, False):
                        continue
                    if owner.isInside(FreeCAD.Vector(*probe), inside_tol, True):
                        nudged = _vec_add(probe, nudge_vec)
                        if _vec_norm(nudge_vec) > 1e-6 and owner.isInside(FreeCAD.Vector(*nudged), inside_tol, False):
                            continue
                    material_ok = False
                    break
                except Exception:
                    material_ok = False
                    break
            if not material_ok:
                continue

            entry = {
                "hole_face_index": cyl["index"],
                "hole_face_indices": hole_fids,
                "hole_diameter_mm": cyl["diameter"],
                "hole_axis": cyl["axis"],
                "hole_center": cyl["center"],
                "wall_face_index": other_idx,
                "wall_surface_type": type(other_face.Surface).__name__,
                "wall_kind": wall_kind,
                "distance_mm": round(min_dist, 3),
                "hole_point": [round(p_h[0], 3), round(p_h[1], 3), round(p_h[2], 3)],
                "wall_point": [round(p_w[0], 3), round(p_w[1], 3), round(p_w[2], 3)],
                "material_verified": True,
                "_raw_dist": min_dist,
            }
            best_by_kind[wall_kind] = entry

        best_outer = best_by_kind["outer_wall"]
        if best_outer is not None:
            pairs.append(_strip_internal_fields(best_outer))
        for secondary_kind in ("edge_feature", "hole_to_hole"):
            sec = best_by_kind[secondary_kind]
            if sec is not None and (best_outer is None or sec["_raw_dist"] < best_outer["_raw_dist"]):
                pairs.append(_strip_internal_fields(sec))

    pairs.sort(key=lambda item: (item["distance_mm"], item["hole_face_index"]))
    return pairs


def _compute_shaft_metrics(cylinders, bbox, shape=None, sample_pts=None):
    """Compute rotation-invariant external cylinder area ratio and dominant principal L/D."""
    ext_cyls = [
        c for c in cylinders
        if c.get("radial_sense") == "external"
        and c.get("is_full_cylinder", True)
        and c.get("classification_verified", True)
    ]
    if not ext_cyls:
        return 0.0, 0.0

    faces = list(getattr(shape, "Faces", []) or []) if shape is not None else []
    total_area = float(getattr(shape, "Area", 0.0)) if shape is not None else 0.0
    if total_area <= 1e-6:
        # Fallback surface area estimate for pure-Python callers without a FreeCAD shape.
        if len(ext_cyls) == 1:
            r0 = float(ext_cyls[0]["radius"])
            h0 = float(ext_cyls[0]["height"])
            total_area = 2.0 * math.pi * r0 * h0 + 2.0 * math.pi * r0 * r0
        else:
            x, y, z = float(bbox.XLength), float(bbox.YLength), float(bbox.ZLength)
            total_area = max(2.0 * (x * y + y * z + z * x), 1e-6)

    def cyl_area(cyl):
        if faces and cyl.get("face_indices"):
            area_sum = 0.0
            for fid in cyl["face_indices"]:
                if 0 <= fid < len(faces):
                    area_sum += float(getattr(faces[fid], "Area", 0.0))
            if area_sum > 0:
                return area_sum
        return 2.0 * math.pi * float(cyl["radius"]) * float(cyl.get("height", 0.0))

    # Group coaxial external full cylinders (supports stepped shafts).
    groups = []
    for cyl in ext_cyls:
        ax = _canonicalize_axis(tuple(cyl["axis"]))
        c3 = tuple(cyl["center"])
        r = float(cyl["radius"])
        placed = False
        for grp in groups:
            if abs(_vec_dot(ax, grp["axis"])) >= math.cos(math.radians(2.0)):
                if _point_to_line_distance_3d(c3, grp["origin"], grp["axis"]) <= max(0.5, 0.05 * max(r, grp["max_r"])):
                    grp["cyls"].append(cyl)
                    grp["area"] += cyl_area(cyl)
                    grp["max_r"] = max(grp["max_r"], r)
                    placed = True
                    break
        if not placed:
            groups.append({"axis": ax, "origin": c3, "max_r": r, "area": cyl_area(cyl), "cyls": [cyl]})

    dom = max(groups, key=lambda g: g["area"])
    area_ratio = dom["area"] / max(total_area, 1e-6)
    outer_dia = dom["max_r"] * 2.0
    if outer_dia <= 1e-6:
        return area_ratio, 0.0

    if shape is not None:
        pts = sample_pts if sample_pts is not None else _collect_shape_sample_points(shape)
        if pts:
            ts = [_vec_dot(p, dom["axis"]) for p in pts]
            length = max(ts) - min(ts)
        else:
            length = sum(float(c.get("height", 0.0)) for c in dom["cyls"])
    else:
        t_bounds = []
        for c in dom["cyls"]:
            ct = _vec_dot(tuple(c["center"]), dom["axis"])
            hh = float(c.get("height", 0.0)) * 0.5
            t_bounds.extend([ct - hh, ct + hh])
        length = max(t_bounds) - min(t_bounds) if t_bounds else 0.0

    return area_ratio, length / outer_dia


def estimate_part_type(bbox, central_bore, bolt_circles, cylinders, shape=None):
    """Estimate part type using rotation-invariant external cylinder ratio, L/D >= 2.0,
    multi-axis hole distribution, and principal-axis extents.
    """
    sample_pts = _collect_shape_sample_points(shape) if shape is not None else None
    ext_cyl_area_ratio, shaft_ld = _compute_shaft_metrics(cylinders, bbox, shape=shape, sample_pts=sample_pts)

    if shape is not None:
        _, extents = _shape_principal_axes_and_extents(shape, sample_pts)
        d_min, d_mid, d_max = extents[0], extents[1], extents[2]
        bbox_vol = max(d_min * d_mid * d_max, 1e-6)
        fill_ratio = float(getattr(shape, "Volume", 0.0)) / bbox_vol
        face_count = len(getattr(shape, "Faces", []) or [])
    else:
        extents = sorted([float(bbox.XLength), float(bbox.YLength), float(bbox.ZLength)])
        d_min, d_mid, d_max = extents[0], extents[1], extents[2]
        fill_ratio = None
        face_count = 0

    thinness = d_max / max(d_min, 1e-3)
    plan_aspect = d_max / max(d_mid, 1e-3)

    # Distinct hole axis count (detects multi-axis housings vs single-axis flanges).
    hole_axes = []
    for cyl in cylinders:
        if not cyl.get("is_hole"):
            continue
        ax = _canonicalize_axis(tuple(cyl["axis"]))
        if all(abs(_vec_dot(ax, prev)) < math.cos(math.radians(5.0)) for prev in hole_axes):
            hole_axes.append(ax)

    if central_bore and bolt_circles:
        if len(hole_axes) >= 2 and ext_cyl_area_ratio < 0.25:
            return "housing"
        return "flange"

    if ext_cyl_area_ratio >= SHAFT_MIN_EXT_CYL_AREA_RATIO and shaft_ld >= SHAFT_MIN_LD_RATIO:
        return "shaft"

    if central_bore:
        return "bushing"

    if fill_ratio is not None and fill_ratio < 0.75 and face_count >= 14 and thinness < 6.0:
        return "housing"

    if thinness >= 6.0:
        if plan_aspect >= 2.0 or (fill_ratio is not None and fill_ratio < 0.75):
            return "bracket"
        return "plate"

    if fill_ratio is not None and fill_ratio < 0.65 and plan_aspect >= 1.8:
        return "bracket"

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

    return analyze_shape(shape, filepath)


def analyze_shape(shape, filepath):
    """Inspect the same imported solid used by a downstream DFM pass."""
    from _shapes import get_metadata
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
        face_neighbors = _build_face_edge_adjacency(list(getattr(shape, "Faces", []) or []))
        patterns = detect_bolt_patterns(cylinders)
        bolt_circles = patterns if body_count == 1 else []
        central_bore = find_central_bore(cylinders, bbox, bolt_circles=bolt_circles, shape=shape) if body_count == 1 else None
        fillets, chamfers = detect_fillets_chamfers(shape, cylinders=cylinders, face_neighbors=face_neighbors)
        hole_wall_pairs = identify_hole_wall_pairs(
            shape, cylinders, face_neighbors=face_neighbors, fillets=fillets, chamfers=chamfers
        )

        # Estimate part type
        part_type = "assembly" if body_count > 1 else estimate_part_type(bbox, central_bore, bolt_circles, cylinders, shape=shape)

        features = {
            "cylinders": cylinders,
            "bolt_circles": bolt_circles,
            "component_bolt_circles": patterns if body_count > 1 else [],
            "central_bore": central_bore,
            "fillets": fillets,
            "chamfers": chamfers,
            "hole_wall_pairs": hole_wall_pairs,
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
