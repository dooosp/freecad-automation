# External STEP Benchmark Report (A6)

- **Generated UTC**: `2026-12-18T06:41:21Z`
- **Code HEAD SHA**: `fe80476e9487ada897604e27f2337f5d02113059`
- **Ground Truth Source**: `benchmarks/external-step/SOURCES.md` (`sha256: 39620504d098e3277de336356411a45c69ac0bd0daee5c37a0f3f5a8e7e6e20b`)
- **Process Profile**: `machining`
- **FreeCAD Runtime**: `freecadcmd`

## Headline Results (Denominator = All Pre-Registered External Models)

| Metric | Value |
|---|---|
| Pre-registered unique external models (denominator) | **17** (hard geometries: 8) |
| Valid & completed FreeCAD runs | 13 / 17 |
| **Exact Match (`match`)** | **9 / 17 (52.9%)** |
| Partial Match (`partial`) | 4 |
| Algorithm / Execution Failure (`fail`) | 4 (timeouts: 4, missing/sha mismatch: 0) |
| Unverified (`unverified`) | 0 |
| Criterion-level pass rate | 71 / 78 (91.0%) |
| Models with genuine design DFM findings (errors/warnings, separate from algorithm failures) | 13 |
| Models with `unverified_geometry` confidence warnings (multi-solid / freeform) | 4 |
| Total FreeCAD analysis wall time | 874292 ms |

## Per-Model Geometry, Feature, DFM & Ground-Truth Comparison

| Model ID | Category | Faces | Solids | Time (ms) | Holes (Axes / Cyl) | Bolt Patterns | Fillets | Chamfers | Part Type | DFM Score / Err / Warn | Unverified Geom | Manual Criteria (Pass/Check) | Verdict | Observed Mismatches / Notes |
|---|---|---:|---:|---:|---|---|---:|---:|---|---|---|---|---|---|
| `nist_ctc_01` | machined_block | 117 | 1 | 10101 | 10 / 10 | 0 | 37 | 6 | housing | 5 / E:6 / W:1 | axis-only (access_axis_unspecified) | 6/6 | **match** | all checked manual criteria matched |
| `nist_ctc_02` | multi_axis_housing_freeform ★ | - | - | 120006 | - | - | - | - | - | TIMEOUT | - | 0/0 | **fail** | TIMEOUT: Model timed out after 120s |
| `nist_ctc_03` | multi_axis_bracket | 120 | 1 | 14225 | 15 / 15 | 0 | 28 | 6 | housing | 60 / E:2 / W:2 | axis-only (access_axis_unspecified) | 5/7 | **partial** | bolt_pattern_count: expected 1, observed 0; bolt_pattern_hole_count: expected pattern with 4 holes, observed [] |
| `nist_ctc_04` | flange_cover_plate | - | - | 120007 | - | - | - | - | - | TIMEOUT | - | 0/0 | **fail** | TIMEOUT: Model timed out after 120s |
| `nist_ctc_05` | flanged_shaft_hub | 156 | 1 | 22546 | 18 / 31 | 0 | 33 | 3 | bushing | 30 / E:4 / W:2 | axis-only (access_axis_unspecified) | 3/5 | **partial** | bolt_pattern_count: expected 1, observed 0; bolt_pattern_hole_count: expected pattern with 10 holes, observed [] |
| `nist_ftc_06` | multi_axis_fixture_block | 187 | 1 | 27890 | 12 / 22 | 0 | 44 | 0 | housing | 60 / E:2 / W:2 | axis-only (access_axis_unspecified) | 7/7 | **match** | all checked manual criteria matched |
| `nist_ftc_07` | multi_axis_enclosure_housing | 306 | 1 | 110345 | 23 / 27 | 0 | 99 | 0 | bushing | 0 / E:9 / W:3 | axis-only (access_axis_unspecified) | 5/5 | **match** | all checked manual criteria matched |
| `nist_ftc_08` | machined_cover_plate | 247 | 1 | 43783 | 20 / 20 | 0 | 122 | 0 | bracket | 0 / E:14 / W:1 | axis-only (access_axis_unspecified) | 6/6 | **match** | all checked manual criteria matched |
| `nist_ftc_09` | sheet_metal_panel_bracket | 163 | 1 | 28235 | 29 / 29 | 0 | 25 | 8 | bushing | 85 / E:0 / W:1 | structural: ambiguous_cylinder_classification | 4/5 | **partial** | unverified_geometry_guard: expected structural_unverified=false, observed structural_unverified=True, reasons=['ambiguous_cylinder_classification'] |
| `nist_ftc_10` | multi_axis_fluid_manifold ★ | 282 | 1 | 115618 | 30 / 42 | 0 | 100 | 0 | housing | 0 / E:29 / W:34 | structural: ambiguous_cylinder_classification | 5/5 | **match** | all checked manual criteria matched |
| `nist_ftc_11` | toroidal_seal_ring ★ | 42 | 1 | 2558 | 1 / 1 | 0 | 14 | 0 | bushing | 95 / E:0 / W:1 | axis-only (access_axis_unspecified) | 6/6 | **match** | all checked manual criteria matched |
| `freecad_as1_ac_214` | multi_solid_assembly ★ | 160 | 18 | 3478 | 7 / 22 | 3×PCD 30.0, 3×PCD 30.0, 3×PCD 30.0, 3×PCD 30.0, 3×PCD 30.0, 3×PCD 30.0 | 0 | 0 | housing | 0 / E:14 / W:1 | structural: multiple_solids | 5/7 | **partial** | hole_axes_min: expected >= 8, observed 7; bolt_pattern_count: expected 0, observed 6 |
| `freecad_schenkel` | curved_calibration_bracket ★ | - | - | 120007 | - | - | - | - | - | TIMEOUT | - | 0/0 | **fail** | TIMEOUT: Model timed out after 120s |
| `occt_linkrods` | freeform_nurbs_linkrod ★ | 37 | 1 | 6019 | 2 / 2 | 0 | 9 | 0 | housing | 40 / E:4 / W:0 | structural: excessive_freeform_surfaces | 7/7 | **match** | all checked manual criteria matched |
| `occt_screw` | shaft_fastener | 10 | 1 | 292 | 0 / 0 | 0 | 0 | 1 | shaft | 95 / E:0 / W:1 | axis-only (access_axis_unspecified) | 6/6 | **match** | all checked manual criteria matched |
| `prusa_mini_pinion` | machined_pinion_gear ★ | 177 | 1 | 9173 | 2 / 2 | 0 | 0 | 21 | bushing | 55 / E:3 / W:0 | axis-only (access_axis_unspecified) | 6/6 | **match** | all checked manual criteria matched |
| `prusa_mini_filament_spur` | involute_spur_gear_freeform ★ | - | - | 120007 | - | - | - | - | - | TIMEOUT | - | 0/0 | **fail** | TIMEOUT: Model timed out after 120s |

## Per-Rule B-Rep DFM Measurements (DFM-01 through DFM-06)

| Model ID | DFM-01 (Wall) | DFM-02 (Edge) | DFM-03 (Spacing) | DFM-04 (Sharp Corner) | DFM-05 (L/D) | DFM-06 (Step/Undercut) | Confidence |
|---|---|---|---|---|---|---|---|
| `nist_ctc_01` | 0 | 6 (E:6, min=15.0) | 0 | 0 | 0 | 1 (W:1, min=4.0) | `medium` |
| `nist_ctc_02` | - | - | - | - | - | - | `TIMEOUT` |
| `nist_ctc_03` | 0 | 2 (E:2, min=16.955) | 0 | 1 (W:1, min=10.0) | 0 | 1 (W:1, min=1.0) | `medium` |
| `nist_ctc_04` | - | - | - | - | - | - | `TIMEOUT` |
| `nist_ctc_05` | 0 | 4 (E:4, min=15.875) | 0 | 1 (W:1, min=38.0) | 0 | 11 (W:1, I:10, min=1.0) | `medium` |
| `nist_ftc_06` | 0 | 2 (E:2, min=11.906) | 0 | 1 (W:1, min=36.0) | 0 | 11 (W:1, I:10, min=1.0) | `medium` |
| `nist_ftc_07` | 3 (E:3, min=1.107) | 6 (E:6, min=6.02) | 1 (W:1, min=6.02) | 1 (W:1, min=17.0) | 0 | 5 (W:1, I:4, min=1.0) | `medium` |
| `nist_ftc_08` | 0 | 14 (E:14, min=4.915) | 0 | 1 (W:1, min=32.0) | 0 | 0 | `medium` |
| `nist_ftc_09` | 0 | 0 | 0 | 1 (W:1, min=32.0) | 0 | 0 | `medium` |
| `nist_ftc_10` | 23 (E:8, W:15, min=1.021) | 21 (E:21, min=1.021) | 26 (W:12, I:14, min=0.0) | 1 (W:1, min=8.0) | 5 (W:5, min=6.364) | 13 (W:1, I:12, min=1.0) | `medium` |
| `nist_ftc_11` | 0 | 0 | 0 | 1 (W:1, min=22.0) | 0 | 0 | `medium` |
| `freecad_as1_ac_214` | 0 | 14 (E:14, min=2.5) | 0 | 1 (W:1, min=2.0) | 0 | 0 | `low` |
| `freecad_schenkel` | - | - | - | - | - | - | `TIMEOUT` |
| `occt_linkrods` | 2 (E:2, min=0.05) | 2 (E:2, min=0.05) | 0 | 0 | 0 | 0 | `low` |
| `occt_screw` | 0 | 0 | 0 | 1 (W:1, min=2.0) | 0 | 0 | `medium` |
| `prusa_mini_pinion` | 2 (E:2, min=0.608) | 1 (E:1, min=0.608) | 0 | 0 | 0 | 0 | `medium` |
| `prusa_mini_filament_spur` | - | - | - | - | - | - | `TIMEOUT` |

## Observed Limitations & Separation of Findings (Evidence-Only)

### 1. Design DFM Findings vs Confidence Warnings vs Algorithm Mismatches
- **Genuine design / scale DFM findings** (13 models): B-Rep DFM raised DFM-01..06 errors/warnings on real geometric features (e.g., thin walls, close hole-to-edge margins, sharp internal 90° pocket corners, or cross-drilled/intersecting passages). These reflect the CAD geometry under the default `machining` profile, not crashes.
- **Confidence / support-boundary warnings** (4 models): Models with multiple solids (`solids > 1`) or high freeform surface share (`BSplineSurface`) triggered `unverified_geometry` and refused a 100/100 score.
- **Observed algorithm / criterion mismatches** (8 models with partial or failed verdicts):
  - **Execution / STEP validity failures** (`nist_ctc_02, nist_ctc_04, freecad_schenkel, prusa_mini_filament_spur`): Failed to read, validate, or complete within timeout. Observed: nist_ctc_02 (TIMEOUT); nist_ctc_04 (TIMEOUT); freecad_schenkel (TIMEOUT); prusa_mini_filament_spur (TIMEOUT).
  - **Hole count / coaxial grouping discrepancy** (`freecad_as1_ac_214`): Observed coaxial hole axis counts differed from manual drawing/FSI references (e.g., split/intersecting cross-drilled holes, countersunk/notched cutouts, or toroidal bores). Observed: freecad_as1_ac_214: exp >= 8 vs obs 7.
  - **Circular bolt-pattern detection discrepancy** (`nist_ctc_03, nist_ctc_05, freecad_as1_ac_214`): Circular bolt-pattern count or hole count differed from drawing ground truth (e.g., multi-axis inclined flanges, partial/occluded circles, or incidental co-radial holes). Observed: nist_ctc_03: exp 1 vs obs 0; nist_ctc_03: exp pattern with 4 holes vs obs []; nist_ctc_05: exp 1 vs obs 0; nist_ctc_05: exp pattern with 10 holes vs obs []; freecad_as1_ac_214: exp 0 vs obs 6.
  - **Multi-solid assemblies** (`freecad_as1_ac_214`): B-Rep DFM explicitly downgrades confidence (`unverified_geometry`) rather than treating multi-body assemblies as single machinable solids. Observed: freecad_as1_ac_214 (18 solids).
  - **Freeform BSpline surfaces** (`nist_ctc_05, nist_ftc_07, nist_ftc_10, occt_linkrods`): Models containing BSpline surfaces (cast housings, NURBS linkrods, involute gear teeth) exceed pure analytic cylinder/plane coverage. Observed: nist_ctc_05 (4/156 BSpline); nist_ftc_07 (20/306 BSpline); nist_ftc_10 (1/282 BSpline); occt_linkrods (18/37 BSpline).
  - **Split seams and ambiguous cylindrical faces** (`nist_ctc_01, nist_ctc_03, nist_ftc_06, nist_ftc_07, nist_ftc_09, nist_ftc_10, freecad_as1_ac_214`): External CAD exports frequently split full cylinders across seams or cross-drill intersections, requiring merge/probe verification and occasionally leaving ambiguous faces. Observed: nist_ctc_01 (split=10, ambig=0); nist_ctc_03 (split=15, ambig=0); nist_ftc_06 (split=26, ambig=0); nist_ftc_07 (split=27, ambig=0); nist_ftc_09 (split=29, ambig=4); nist_ftc_10 (split=42, ambig=14); freecad_as1_ac_214 (split=35, ambig=0).
