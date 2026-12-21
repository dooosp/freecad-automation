# External STEP benchmark

A match means all scored criteria passed. Some labels are lower bounds or exclusions. The results do not establish manufacturing acceptance or DFM accuracy. See [source files and reference revisions](SOURCES.md) before comparing runs.

Run from the repository root with the verified source models in `STEP_DIR`.

```sh
python3 scripts/benchmark_external_step.py --input-dir "$STEP_DIR" --timeout 120 --process machining
```

- **Generated UTC**: `2026-12-18T07:35:50Z`
- **Code HEAD SHA**: `9cfdfbfb6017a952dd2e7ea7292be8a15501f1a9`
- **Ground Truth Source**: `benchmarks/external-step/SOURCES.md` (`sha256: 629536c8b59f6b469f32252ad6fce0b371ca6032b38c866c850d5290ab43fdca`)
- **Process Profile**: `machining`
- **FreeCAD Runtime**: `freecadcmd`

## Headline Results (Denominator = All Pre-Registered External Models)

| Metric | Value |
|---|---|
| Pre-registered unique external models (denominator) | **17** (hard geometries: 8) |
| Valid & completed FreeCAD runs | 17 / 17 |
| **All scored criteria met (`match`)** | **14 / 17 (82.4%)** |
| Partial Match (`partial`) | 3 |
| Algorithm / Execution Failure (`fail`) | 0 (timeouts: 0, missing/sha mismatch: 0) |
| Unverified (`unverified`) | 0 |
| Criteria passed on completed runs, excluding unverified labels | 98 / 103 (95.1%) |
| Models with DFM rule alerts | 16 |
| Models with structural confidence warnings | 4 |
| Sum of per-model elapsed times | 324230 ms |

## Hole axes on completed single solids

- Exact reference counts matched on 9 of 10 models.
- Minimum counts met on 4 of 4 models.
- No count reference was available for 2 models.

## Per-Model Geometry, Feature, DFM & Ground-Truth Comparison

| Model ID | Category | Faces | Solids | Time (ms) | Holes (Axes / Cyl) | Bolt Patterns | Fillets | Chamfers | Part Type | DFM Score / Err / Warn | Unverified Geom | Manual Criteria (Pass/Check) | Verdict | Observed Mismatches / Notes |
|---|---|---:|---:|---:|---|---|---:|---:|---|---|---|---|---|---|
| `nist_ctc_01` | machined_block | 117 | 1 | 3288 | 10 / 10 | 0 | 37 | 6 | housing | 5 / E:6 / W:1 | axis-only (access_axis_unspecified) | 6/6 | **match** | all checked manual criteria matched; unscored: chamfers, wall_thickness_mm |
| `nist_ctc_02` | multi_axis_housing_freeform ★ | 637 | 1 | 76417 | 72 / 90 | 4×PCD 337.929 | 112 | 0 | housing | 0 / E:8 / W:4 | axis-only (access_axis_unspecified) | 4/6 | **partial** | bolt_pattern_count_min: expected >= 2, observed 1; bolt_pattern_hole_count: expected pattern with 8 holes, observed [4]; unscored: chamfers, unverified_geometry_guard, wall_thickness_mm |
| `nist_ctc_03` | multi_axis_bracket | 120 | 1 | 4565 | 15 / 15 | 0 | 28 | 6 | housing | 60 / E:2 / W:2 | axis-only (access_axis_unspecified) | 6/6 | **match** | all checked manual criteria matched; unscored: chamfers, wall_thickness_mm |
| `nist_ctc_04` | flange_cover_plate | 484 | 1 | 58707 | 54 / 60 | 0 | 137 | 84 | bushing | 0 / E:34 / W:2 | axis-only (access_axis_unspecified) | 7/7 | **match** | all checked manual criteria matched; unscored: wall_thickness_mm |
| `nist_ctc_05` | flanged_shaft_hub | 156 | 1 | 7254 | 18 / 31 | 10×PCD 444.5 | 33 | 3 | housing | 30 / E:4 / W:2 | axis-only (access_axis_unspecified) | 6/6 | **match** | all checked manual criteria matched; unscored: chamfers, part_type, unverified_geometry_guard, wall_thickness_mm |
| `nist_ftc_06` | multi_axis_fixture_block | 187 | 1 | 10178 | 12 / 22 | 0 | 44 | 0 | housing | 60 / E:2 / W:2 | axis-only (access_axis_unspecified) | 7/7 | **match** | all checked manual criteria matched; unscored: wall_thickness_mm |
| `nist_ftc_07` | multi_axis_enclosure_housing | 306 | 1 | 31751 | 23 / 27 | 0 | 99 | 0 | bushing | 0 / E:9 / W:6 | axis-only (access_axis_unspecified) | 5/5 | **match** | all checked manual criteria matched; unscored: chamfers, unverified_geometry_guard, wall_thickness_mm |
| `nist_ftc_08` | machined_cover_plate | 247 | 1 | 13087 | 20 / 20 | 0 | 122 | 0 | bracket | 0 / E:14 / W:1 | axis-only (access_axis_unspecified) | 6/6 | **match** | all checked manual criteria matched; unscored: chamfers, wall_thickness_mm |
| `nist_ftc_09` | sheet_metal_panel_bracket | 163 | 1 | 8008 | 29 / 29 | 0 | 25 | 8 | bushing | 85 / E:0 / W:1 | structural: ambiguous_cylinder_classification | 5/6 | **partial** | unverified_geometry_guard: expected structural_unverified=false, observed structural_unverified=True, reasons=['ambiguous_cylinder_classification']; planar web 3.03784 mm (reference 3.035 ± 0.25); unscored: bolt_pattern_count, fillets |
| `nist_ftc_10` | multi_axis_fluid_manifold ★ | 282 | 1 | 27417 | 30 / 42 | 0 | 100 | 0 | housing | 0 / E:29 / W:34 | structural: ambiguous_cylinder_classification | 5/5 | **match** | all checked manual criteria matched; unscored: chamfers, unverified_geometry_guard, wall_thickness_mm |
| `nist_ftc_11` | toroidal_seal_ring ★ | 42 | 1 | 1233 | 1 / 1 | 0 | 14 | 0 | bushing | 95 / E:0 / W:1 | axis-only (access_axis_unspecified) | 7/7 | **match** | all checked manual criteria matched; planar web 1.93 mm (reference 1.93 ± 0.25); unscored: hole_axes |
| `freecad_as1_ac_214` | multi_solid_assembly ★ | 160 | 18 | 1825 | 22 / 22 | 0 global, 4 component patterns | 0 | 0 | assembly | 0 / E:14 / W:1 | structural: multiple_solids | 7/7 | **match** | all checked manual criteria matched; unscored: wall_thickness_mm |
| `freecad_schenkel` | curved_calibration_bracket ★ | 409 | 1 | 25611 | 9 / 9 | 0 | 54 | 2 | bracket | 0 / E:9 / W:11 | axis-only (access_axis_unspecified) | 4/4 | **match** | all checked manual criteria matched; unscored: hole_axes, chamfers, unverified_geometry_guard, wall_thickness_mm |
| `occt_linkrods` | freeform_nurbs_linkrod ★ | 37 | 1 | 3484 | 2 / 2 | 0 | 9 | 0 | housing | 40 / E:4 / W:0 | structural: excessive_freeform_surfaces | 7/7 | **match** | all checked manual criteria matched; unscored: wall_thickness_mm |
| `occt_screw` | shaft_fastener | 10 | 1 | 301 | 0 / 0 | 0 | 0 | 1 | shaft | 95 / E:0 / W:1 | axis-only (access_axis_unspecified) | 6/6 | **match** | all checked manual criteria matched; unscored: fillets, wall_thickness_mm |
| `prusa_mini_pinion` | machined_pinion_gear ★ | 177 | 1 | 4653 | 2 / 2 | 0 | 0 | 21 | bushing | 55 / E:3 / W:0 | axis-only (access_axis_unspecified) | 6/6 | **match** | all checked manual criteria matched; unscored: fillets, wall_thickness_mm |
| `prusa_mini_filament_spur` | involute_spur_gear_freeform ★ | 567 | 1 | 46451 | 0 / 0 | 0 | 1 | 98 | housing | 95 / E:0 / W:0 | axis-only (access_axis_unspecified) | 4/6 | **partial** | hole_axes_exact: expected 1 (±0), observed 0; unverified_geometry_guard: expected structural_unverified=true & score<100, observed structural_unverified=False, score=95, reasons=[]; unscored: fillets, wall_thickness_mm |

## Per-Rule B-Rep DFM Measurements (DFM-01 through DFM-06)

| Model ID | DFM-01 (Wall) | DFM-02 (Edge) | DFM-03 (Spacing) | DFM-04 (Sharp Corner) | DFM-05 (L/D) | DFM-06 (Step/Undercut) | Confidence |
|---|---|---|---|---|---|---|---|
| `nist_ctc_01` | 0 | 6 (E:6, min=15.0) | 0 | 0 | 0 | 1 (W:1, min=4.0) | `medium` |
| `nist_ctc_02` | 0 | 8 (E:8, min=15.061) | 0 | 1 (W:1, min=12.0) | 0 | 7 (W:3, I:4, min=1.0) | `medium` |
| `nist_ctc_03` | 0 | 2 (E:2, min=16.955) | 0 | 1 (W:1, min=10.0) | 0 | 1 (W:1, min=1.0) | `medium` |
| `nist_ctc_04` | 0 | 34 (E:34, min=7.0) | 2 (W:2, min=15.0) | 0 | 0 | 4 (I:4, min=1.0) | `medium` |
| `nist_ctc_05` | 0 | 4 (E:4, min=15.875) | 0 | 1 (W:1, min=38.0) | 0 | 11 (W:1, I:10, min=1.0) | `medium` |
| `nist_ftc_06` | 0 | 2 (E:2, min=11.906) | 0 | 1 (W:1, min=36.0) | 0 | 11 (W:1, I:10, min=1.0) | `medium` |
| `nist_ftc_07` | 3 (E:3, min=1.107) | 6 (E:6, min=6.02) | 4 (W:4, min=4.032) | 1 (W:1, min=17.0) | 0 | 5 (W:1, I:4, min=1.0) | `medium` |
| `nist_ftc_08` | 0 | 14 (E:14, min=4.915) | 0 | 1 (W:1, min=32.0) | 0 | 0 | `medium` |
| `nist_ftc_09` | 0 | 0 | 0 | 1 (W:1, min=32.0) | 0 | 0 | `medium` |
| `nist_ftc_10` | 23 (E:8, W:15, min=1.021) | 21 (E:21, min=1.021) | 26 (W:12, I:14, min=0.0) | 1 (W:1, min=8.0) | 5 (W:5, min=6.364) | 13 (W:1, I:12, min=1.0) | `medium` |
| `nist_ftc_11` | 0 | 0 | 0 | 1 (W:1, min=22.0) | 0 | 0 | `medium` |
| `freecad_as1_ac_214` | 0 | 14 (E:14, min=2.5) | 0 | 1 (W:1, min=2.0) | 0 | 0 | `low` |
| `freecad_schenkel` | 7 (E:3, W:4, min=0.351) | 6 (E:6, min=0.351) | 4 (W:4, min=1.5) | 1 (W:1, min=271.0) | 1 (W:1, min=10.0) | 1 (W:1, min=26.0) | `medium` |
| `occt_linkrods` | 2 (E:2, min=0.05) | 2 (E:2, min=0.05) | 0 | 0 | 0 | 0 | `low` |
| `occt_screw` | 0 | 0 | 0 | 1 (W:1, min=2.0) | 0 | 0 | `medium` |
| `prusa_mini_pinion` | 2 (E:2, min=0.608) | 1 (E:1, min=0.608) | 1 (I:1, min=0.0) | 0 | 0 | 0 | `medium` |
| `prusa_mini_filament_spur` | 0 | 0 | 0 | 0 | 0 | 0 | `medium` |

## Observed Limitations & Separation of Findings (Evidence-Only)

### 1. Design DFM Findings vs Confidence Warnings vs Algorithm Mismatches
- DFM rules raised alerts on 16 models. Their individual thresholds have not been independently validated against shop measurements.
- Structural confidence warnings on 4 models cover assemblies, freeform surfaces or ambiguous cylinders. Missing access axes are reported separately.
- **Observed algorithm / criterion mismatches** (3 models with partial or failed verdicts):
  - **Dimensional or confidence discrepancy** (`nist_ftc_09, prusa_mini_filament_spur`): A measured value or confidence flag differed from the reference. Observed: nist_ftc_09: exp structural_unverified=false vs obs structural_unverified=True, reasons=['ambiguous_cylinder_classification']; prusa_mini_filament_spur: exp structural_unverified=true & score<100 vs obs structural_unverified=False, score=95, reasons=[].
  - **Hole count / coaxial grouping discrepancy** (`prusa_mini_filament_spur`): Observed coaxial hole axis counts differed from manual drawing/FSI references (e.g., split/intersecting cross-drilled holes, countersunk/notched cutouts, or toroidal bores). Observed: prusa_mini_filament_spur: exp 1 (±0) vs obs 0.
  - **Circular bolt-pattern detection discrepancy** (`nist_ctc_02`): Circular bolt-pattern count or hole count differed from drawing ground truth (e.g., multi-axis inclined flanges, partial/occluded circles, or incidental co-radial holes). Observed: nist_ctc_02: exp >= 2 vs obs 1; nist_ctc_02: exp pattern with 8 holes vs obs [4].
  - **Multi-solid assemblies** (`freecad_as1_ac_214`): B-Rep DFM explicitly downgrades confidence (`unverified_geometry`) rather than treating multi-body assemblies as single machinable solids. Observed: freecad_as1_ac_214 (18 solids).
  - **Freeform BSpline surfaces** (`nist_ctc_02, nist_ctc_05, nist_ftc_07, nist_ftc_10, occt_linkrods, prusa_mini_filament_spur`): Models containing BSpline surfaces (cast housings, NURBS linkrods, involute gear teeth) exceed pure analytic cylinder/plane coverage. Observed: nist_ctc_02 (34/637 BSpline); nist_ctc_05 (4/156 BSpline); nist_ftc_07 (20/306 BSpline); nist_ftc_10 (1/282 BSpline); occt_linkrods (18/37 BSpline); prusa_mini_filament_spur (174/567 BSpline).
  - **Split seams and ambiguous cylindrical faces** (`nist_ctc_01, nist_ctc_02, nist_ctc_03, nist_ctc_04, nist_ftc_06, nist_ftc_07, nist_ftc_09, nist_ftc_10, freecad_as1_ac_214, freecad_schenkel`): External CAD exports frequently split full cylinders across seams or cross-drill intersections, requiring merge/probe verification and occasionally leaving ambiguous faces. Observed: nist_ctc_01 (split=10, ambig=0); nist_ctc_02 (split=96, ambig=0); nist_ctc_03 (split=15, ambig=0); nist_ctc_04 (split=60, ambig=0); nist_ftc_06 (split=26, ambig=0); nist_ftc_07 (split=27, ambig=0); nist_ftc_09 (split=29, ambig=4); nist_ftc_10 (split=42, ambig=14); freecad_as1_ac_214 (split=35, ambig=0); freecad_schenkel (split=15, ambig=0).
