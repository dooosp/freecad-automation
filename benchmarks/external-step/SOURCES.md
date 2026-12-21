# External STEP benchmark sources and reference criteria

## Reference corrections for the A7 rerun

The original A6 inputs, scores and references remain in commit `3dd88b4`. The same 17 file hashes and 120-second limit apply. This is a repeat evaluation on known models. The following reference changes were made after reviewing the A6 results, before the A7 run.

- CTC-03 has a rectangular pattern on its inclined flange. The six pairwise center distances measured directly on the STEP cylinders are 31.75, 38.10 and 49.595 mm, twice each. The original four-hole circular label conflicted with the rectangular exclusion below.
- CTC-05 has ten occupied positions on a 444.5 mm pitch circle with eight ~30° intervals and two 60° intervals. Its counterbores and through holes share axes. The PCD reference comes from the STEP centers independently of the pattern detector.
- AS1 is scored at assembly level. Hole axes are counted separately in each solid. Component-local bolt patterns are listed separately, not treated as a global assembly pattern. The original assembly limit and warning check are retained.
- FTC-09 and FTC-11 specify the normal separation of the two largest opposing planar faces. These are sheet/web dimensions, independent of hole-to-wall clearance. The original thickness tolerances apply. A reference without a comparable measurement prevents a match.

### Checks after the first A7 run

The following discrepancies remain in the evaluation. No labels were changed after this run.

- CTC-02 has ten small parallel axes on each X-facing side. Their measured radii about the side bore are approximately 73.886, 83.390 and 88.000 mm. The original two eight-hole labels need drawing review. Relaxing circle-fit tolerances to cover multiple radii would hide that discrepancy.
- FTC-09 has four ambiguous cylindrical surfaces near cutouts. The count of confirmed axes and the confidence warning are scored separately.
- MINI filament spur has material over the full 27.5 mm central Z line in the supplied solid. The reference calls for an axial hole. Also, 174 spline faces account for about 4.7% of total surface area. The engine's 15% area guard and a high face count measure different properties. Keep both mismatches visible until the reference is independently adjudicated.
- On FTC-11 the nearest trimmed edge points were 1.92625 mm apart. The two supporting planes lie at Z = −1.50 and 0.43 mm. The evaluator now verifies the normal span on the interior of both trimmed faces using a solid intersection, without changing the tolerance.

This document registers **17 unique external CAD geometries** (minimum required: 12) used to benchmark `scripts/step_feature_detector.py` and `scripts/brep_dfm.py` via `scripts/benchmark_external_step.py`.

## Selection Rules & Acquisition Notes

- **No KS reproductions or self-made regression parts**: All 17 models originate from external public engineering datasets and open-source repositories.
- **No geometry duplicates**: Within NIST MBE PMI, only one canonical STEP AP242 file per unique geometry is included (`CTC-01..05` and `FTC-06..11` = 11 unique models). NIST `AP203 geometry only`, `AP203 with PMI`, `AP242-e1-tg`, and `STC-06..11` re-exports of the same parts were intentionally excluded to prevent duplicate counting.
- **Excluded acquisition failures / non-usable candidates**:
  - `earthtojake/step.parts` files inspected via GitHub API were ~130-byte Git LFS pointer stubs rather than raw STEP content and were excluded.
  - `tangency-labs/models/step/` contained only `README.md` with no `.step` files and was excluded.
  - All 17 selected models passed independent raw `Part.read()` validation (`non-null`, `Faces > 0`, `isValid() == True`, `len(Solids) >= 1`, `Volume > 0`).
- **Redistribution & local staging**: Original third-party STEP files are **not committed** to this repository. Download them into an external directory (`STEP_DIR`, e.g. `$RUN/external-step`) using the procedure below and verify SHA-256 checksums before running the benchmark.

## Registered External Models (17 Unique Geometries)

| # | Model ID | Filename (`$STEP_DIR`) | Category / Difficulty | Source URL | Version / Ref | License | SHA-256 |
|---|---|---|---|---|---|---|---|
| 1 | `nist_ctc_01` | `nist_ctc_01_asme1_ap242-e1.stp` | Machined yoke/block (mm) | `https://www.nist.gov/system/files/documents/noindex/2024/06/19/NIST-PMI-STEP-Files.zip` (archive member `NIST-PMI-STEP-Files/nist_ctc_01_asme1_ap242-e1.stp`) | CTC-01 Rev D / AP242-e1 (2024-06-19 archive) | U.S. Public Domain (17 USC § 105) | `85a5752da05f53c456ca3a9e038c90358e1d5a3141d1f0d6e5f0970f2356e821` |
| 2 | `nist_ctc_02` | `nist_ctc_02_asme1_ap242-e2.stp` | **Hard (freeform + complex multi-axis housing)** (mm, 34 BSplines) | Same NIST ZIP (`nist_ctc_02_asme1_ap242-e2.stp`) | CTC-02 Rev C / AP242-e2 | U.S. Public Domain (17 USC § 105) | `99a0a2079ddeb64d05c2432cbe931fa17c89da60d8b0bcb0b11bd0ed94fa2e68` |
| 3 | `nist_ctc_03` | `nist_ctc_03_asme1_ap242-e2.stp` | Multi-axis bent sheet-metal bracket (in→mm) | Same NIST ZIP (`nist_ctc_03_asme1_ap242-e2.stp`) | CTC-03 Rev C / AP242-e2 | U.S. Public Domain (17 USC § 105) | `196b665776e759282f80fc8fb27d7bceb995df77cf78b7ce48347535a4d6cb5f` |
| 4 | `nist_ctc_04` | `nist_ctc_04_asme1_ap242-e1.stp` | Multi-hole flange cover plate (mm) | Same NIST ZIP (`nist_ctc_04_asme1_ap242-e1.stp`) | CTC-04 Rev D / AP242-e1 | U.S. Public Domain (17 USC § 105) | `20b43b54ce25d4ed17cff794084c406e831c687f5b62471d3371eef33669e355` |
| 5 | `nist_ctc_05` | `nist_ctc_05_asme1_ap242-e1.stp` | Flanged stepped hub / shaft (in→mm) | Same NIST ZIP (`nist_ctc_05_asme1_ap242-e1.stp`) | CTC-05 Rev D / AP242-e1 | U.S. Public Domain (17 USC § 105) | `59bbc09a34621c03106e4c1b2a5bc909fdb67463117c16c4965ee7a6fe5c1521` |
| 6 | `nist_ftc_06` | `nist_ftc_06_asme1_ap242-e2.stp` | Multi-axis fixture block (in→mm) | Same NIST ZIP (`nist_ftc_06_asme1_ap242-e2.stp`) | FTC-06 Rev D / AP242-e2 | U.S. Public Domain (17 USC § 105) | `b87afb7f25adc0d44d12e182209d50f0b085b533c0742fb8ffd58f4c87403447` |
| 7 | `nist_ftc_07` | `nist_ftc_07_asme1_ap242-e2.stp` | Multi-axis enclosure housing (in→mm, 20 BSplines) | Same NIST ZIP (`nist_ftc_07_asme1_ap242-e2.stp`) | FTC-07 Rev D / AP242-e2 | U.S. Public Domain (17 USC § 105) | `aa8115c12e12a99cc439477cbfd222916f9ec629fbb3c9002b18e0c264c9a892` |
| 8 | `nist_ftc_08` | `nist_ftc_08_asme1_ap242-e2.stp` | Machined enclosure cover plate (in→mm) | Same NIST ZIP (`nist_ftc_08_asme1_ap242-e2.stp`) | FTC-08 Rev C / AP242-e2 | U.S. Public Domain (17 USC § 105) | `7b9283b4288d152fd181d76c39285d7c79fbba34fda1e14a41ac4a983f6d68b3` |
| 9 | `nist_ftc_09` | `nist_ftc_09_asme1_ap242-e1.stp` | Thin sheet-metal panel bracket (in→mm, 3.04 mm thick) | Same NIST ZIP (`nist_ftc_09_asme1_ap242-e1.stp`) | FTC-09 Rev D / AP242-e1 | U.S. Public Domain (17 USC § 105) | `f1215fe15a78085a9fa78dd81714caf774b59071be92580b04ebfdc19f52a1bd` |
| 10 | `nist_ftc_10` | `nist_ftc_10_asme1_ap242-e2.stp` | Multi-axis cross-drilled fluid manifold (mm) | Same NIST ZIP (`nist_ftc_10_asme1_ap242-e2.stp`) | FTC-10 Rev B / AP242-e2 | U.S. Public Domain (17 USC § 105) | `9d7711f48e81831c5d1838fdac5c11c0de1aa9b61f3c1d67930a7638b3b25e69` |
| 11 | `nist_ftc_11` | `nist_ftc_11_asme1_ap242-e2.stp` | **Hard (toroidal-rim seal ring)** (mm) | Same NIST ZIP (`nist_ftc_11_asme1_ap242-e2.stp`) | FTC-11 Rev B / AP242-e2 | U.S. Public Domain (17 USC § 105) | `20a92edf514ae0989d556f9c7b9f065aed741cfbb361b7fe4cb7938a1eb5c232` |
| 12 | `freecad_as1_ac_214` | `freecad_as1_ac_214.stp` | **Hard (multi-solid assembly, 18 solids)** (mm) | `https://raw.githubusercontent.com/FreeCAD/FreeCAD/main/data/tests/Step/as1-ac-214.stp` | FreeCAD `main` (ISO/CAx-IF `as1-ac-214`) | LGPL-2.1 | `1bb1a0e55dc4a0169e329529eb520596690f8745077c1bdd2f9fa41fa5a2aa95` |
| 13 | `freecad_schenkel` | `freecad_schenkel.stp` | **Hard (curved extrusion/revolution + embossed bracket)** (mm) | `https://raw.githubusercontent.com/FreeCAD/FreeCAD/main/data/examples/Schenkel.stp` | FreeCAD `main` (`Schenkel.stp`) | LGPL-2.1 | `69df4cb83831b2e0b9e9d7a04c72c893c6dcc82f2c18c4dd2f3280144a6c8088` |
| 14 | `occt_linkrods` | `occt_linkrods.step` | **Hard (dominant freeform NURBS linkrod, 18/37 BSplines)** | `https://raw.githubusercontent.com/Open-Cascade-SAS/OCCT/master/data/step/linkrods.step` | OCCT `master` (`linkrods.step`) | LGPL-2.1 | `3674e4b01ee0e983c81ed170f0574cda201ad08e0f7b46e05e4f4613400fd5f7` |
| 15 | `occt_screw` | `occt_screw.step` | Slotted countersunk shaft/fastener (mm) | `https://raw.githubusercontent.com/Open-Cascade-SAS/OCCT/master/data/step/screw.step` | OCCT `master` (`screw.step`) | LGPL-2.1 | `4b3649a4f5c4f05c7a06a402a91fe2fd7e3cba1615520fbd8c62a62610ad3e69` |
| 16 | `prusa_mini_pinion` | `prusa_mini_pinion.stp` | **Hard (machined pinion gear w/ radial set-screw)** (mm) | `https://raw.githubusercontent.com/prusa3d/Original-Prusa-MINI/master/STEP/MECHANICAL%20PARTS/MINI-pinion.stp` | Original-Prusa-MINI `master` | GPL-3.0 | `f57227aa2fb283d546529c69b15b01fd7bfee7f0f0f9ba9e01f0971e551b16a4` |
| 17 | `prusa_mini_filament_spur` | `prusa_mini_filament_spur.stp` | **Hard (45-tooth involute spur gear + integral shaft, 174 BSplines)** (mm) | `https://raw.githubusercontent.com/prusa3d/Original-Prusa-MINI/master/STEP/MECHANICAL%20PARTS/MINI-filament-spur.stp` | Original-Prusa-MINI `master` | GPL-3.0 | `9ce89f23d1a9bc15cc115e78f68ef2b798cddc00cd68b2b2b028715fe9af5f9e` |

### Companion Ground-Truth Documentation Sources (NIST Official)

- NIST CTC Definitions & Drawings: `https://www.nist.gov/system/files/documents/noindex/2022/07/19/NIST_MBE_PMI_CTC_Definitions.zip` (Public Domain)
- NIST FTC Definitions, Drawings & Feature Specification Indexes (FSI): `https://www.nist.gov/system/files/documents/noindex/2022/07/19/NIST_MBE_PMI_FTC_Definitions.zip` (Public Domain)
- NIST Project Landing Page: `https://www.nist.gov/ctl/smart-connected-systems-division/smart-connected-manufacturing-systems-group/mbe-pmi-0`

## Reproducible Download Procedure

```bash
export STEP_DIR="/path/to/external-step"
mkdir -p "$STEP_DIR" /tmp/a6-raw

curl -fSL "https://www.nist.gov/system/files/documents/noindex/2024/06/19/NIST-PMI-STEP-Files.zip" -o /tmp/a6-raw/NIST-PMI-STEP-Files.zip
unzip -o -j /tmp/a6-raw/NIST-PMI-STEP-Files.zip \
  "NIST-PMI-STEP-Files/nist_ctc_01_asme1_ap242-e1.stp" \
  "NIST-PMI-STEP-Files/nist_ctc_02_asme1_ap242-e2.stp" \
  "NIST-PMI-STEP-Files/nist_ctc_03_asme1_ap242-e2.stp" \
  "NIST-PMI-STEP-Files/nist_ctc_04_asme1_ap242-e1.stp" \
  "NIST-PMI-STEP-Files/nist_ctc_05_asme1_ap242-e1.stp" \
  "NIST-PMI-STEP-Files/nist_ftc_06_asme1_ap242-e2.stp" \
  "NIST-PMI-STEP-Files/nist_ftc_07_asme1_ap242-e2.stp" \
  "NIST-PMI-STEP-Files/nist_ftc_08_asme1_ap242-e2.stp" \
  "NIST-PMI-STEP-Files/nist_ftc_09_asme1_ap242-e1.stp" \
  "NIST-PMI-STEP-Files/nist_ftc_10_asme1_ap242-e2.stp" \
  "NIST-PMI-STEP-Files/nist_ftc_11_asme1_ap242-e2.stp" \
  -d "$STEP_DIR"

curl -fSL "https://raw.githubusercontent.com/FreeCAD/FreeCAD/main/data/tests/Step/as1-ac-214.stp" -o "$STEP_DIR/freecad_as1_ac_214.stp"
curl -fSL "https://raw.githubusercontent.com/FreeCAD/FreeCAD/main/data/examples/Schenkel.stp" -o "$STEP_DIR/freecad_schenkel.stp"
curl -fSL "https://raw.githubusercontent.com/Open-Cascade-SAS/OCCT/master/data/step/linkrods.step" -o "$STEP_DIR/occt_linkrods.step"
curl -fSL "https://raw.githubusercontent.com/Open-Cascade-SAS/OCCT/master/data/step/screw.step" -o "$STEP_DIR/occt_screw.step"
curl -fSL "https://raw.githubusercontent.com/prusa3d/Original-Prusa-MINI/master/STEP/MECHANICAL%20PARTS/MINI-pinion.stp" -o "$STEP_DIR/prusa_mini_pinion.stp"
curl -fSL "https://raw.githubusercontent.com/prusa3d/Original-Prusa-MINI/master/STEP/MECHANICAL%20PARTS/MINI-filament-spur.stp" -o "$STEP_DIR/prusa_mini_filament_spur.stp"
```

## Frozen Independent Manual Ground Truth (Recorded Pre-Run)

> **Independence policy**: Every entry below was recorded **before** executing `step_feature_detector.py`, `brep_dfm.py`, or `benchmark_external_step.py` on any of the 17 files. Sources are strictly limited to official NIST 2D drawings (`*.pdf`), official NIST Feature & Specification Index sheets (`*_fsi.pdf`), and independent raw 4-view orthographic edge wireframes (`Part.read` + `edge.discretize` only). Any item that could not be confirmed from drawings or independent views is marked `null` (`unverified`) rather than guessed.

### Metric Definitions & Pre-Defined Evaluation Tolerances

- **`hole_axes`**: Count of distinct full circular internal hole axes (a stepped/counterbored hole counts as **1** coaxial axis; partial arcs/slots/keyways/external gear teeth are excluded). Tolerance: exact (`±0`) where FSI/4-view confirms every hole, or `min` lower bound when back-side views are occluded, or `null` (`unverified`).
- **`bolt_patterns`**: Expected count/properties of regular circular bolt patterns (`count >= 3` on a circular PCD). Rectangular/linear hole arrays and external gear teeth are **0** bolt patterns. PCD tolerance when known: `±2.0%` or `±1.0 mm` (whichever is larger); `null` if drawing omits PCD dimension.
- **`fillets` / `chamfers`**: Presence (`true`/`false`/`null`) and minimum verified count where FSI/drawing explicitly enumerates them (e.g., FTC-06 `24X R.125`, FTC-09 `4X .03×.03` conical chamfers).
- **`part_type`**: `shaft` or `not_shaft` (`block`/`housing`/`plate`/`bracket`/`flange`/`assembly`).
- **`wall_thickness_mm`**: Verified nominal/minimum wall or plate thickness only when explicitly dimensioned on drawings (`±0.25 mm`); otherwise `null` (`unverified`).
- **`expected_unverified_geometry`**: `true` when multi-solid (`solids > 1`) or dominant freeform surfaces (`BSplineSurface`) require B-Rep DFM to lower confidence and refuse a 100/100 score.

```json
{
  "schema_version": "1.1",
  "frozen_before_engine_run": true,
  "models": [
    {
      "id": "nist_ctc_01",
      "filename": "nist_ctc_01_asme1_ap242-e1.stp",
      "sha256": "85a5752da05f53c456ca3a9e038c90358e1d5a3141d1f0d6e5f0970f2356e821",
      "category": "machined_block",
      "is_hard_geometry": false,
      "ground_truth_source": "NIST official drawing nist_ctc_01_asme1_rd.pdf (View 1)",
      "expected": {
        "solid_count": 1,
        "hole_axes_exact": null,
        "hole_axes_min": 10,
        "hole_axes_tol": 0,
        "bolt_pattern_count_exact": 0,
        "bolt_pattern_count_min": null,
        "bolt_pattern_expected_holes": null,
        "has_fillets": true,
        "fillets_min": 4,
        "has_chamfers": null,
        "chamfers_min": null,
        "part_type_constraint": "not_shaft",
        "wall_thickness_mm": null,
        "expected_unverified_geometry": false
      },
      "notes": "4xØ35 corner holes + 4xØ25 top holes + >=2xØ20 side holes (back side not shown in single iso view, so hole_axes_min=10); 2 rounded slots are partial arcs, not circular holes; rectangular/linear hole layout (0 circular bolt patterns)."
    },
    {
      "id": "nist_ctc_02",
      "filename": "nist_ctc_02_asme1_ap242-e2.stp",
      "sha256": "99a0a2079ddeb64d05c2432cbe931fa17c89da60d8b0bcb0b11bd0ed94fa2e68",
      "category": "multi_axis_housing_freeform",
      "is_hard_geometry": true,
      "ground_truth_source": "NIST official drawing nist_ctc_02_asme1_rc.pdf (Views 1-3)",
      "expected": {
        "solid_count": 1,
        "hole_axes_exact": null,
        "hole_axes_min": 36,
        "hole_axes_tol": 0,
        "bolt_pattern_count_exact": null,
        "bolt_pattern_count_min": 2,
        "bolt_pattern_expected_holes": 8,
        "has_fillets": true,
        "fillets_min": 8,
        "has_chamfers": null,
        "chamfers_min": null,
        "part_type_constraint": "not_shaft",
        "wall_thickness_mm": null,
        "expected_unverified_geometry": null
      },
      "notes": "Complex cast/machined gearbox housing with 34 BSplineSurface faces, two opposing 8-hole circular bolt patterns around Ø100/Ø52 side bores, top 16-hole rectangular flange ring, 4 base mounting lug holes, and 12+ underside flange holes. Exact total hole count unverified from iso views alone."
    },
    {
      "id": "nist_ctc_03",
      "filename": "nist_ctc_03_asme1_ap242-e2.stp",
      "sha256": "196b665776e759282f80fc8fb27d7bceb995df77cf78b7ce48347535a4d6cb5f",
      "category": "multi_axis_bracket",
      "is_hard_geometry": false,
      "ground_truth_source": "NIST official drawing nist_ctc_03_asme1_rc.pdf (View 1)",
      "expected": {
        "solid_count": 1,
        "hole_axes_exact": 15,
        "hole_axes_min": 15,
        "hole_axes_tol": 0,
        "bolt_pattern_count_exact": 0,
        "bolt_pattern_count_min": null,
        "bolt_pattern_expected_holes": null,
        "has_fillets": true,
        "fillets_min": 2,
        "has_chamfers": null,
        "chamfers_min": null,
        "part_type_constraint": "not_shaft",
        "wall_thickness_mm": null,
        "expected_unverified_geometry": false
      },
      "notes": "Multi-axis bent sheet-metal bracket (inch part): 4xØ0.625 + Ø1.500 + Ø2.00 web + 4xØ0.438 side ears + Ø1.065 bore + 4-hole rectangular pattern on inclined flange = 15 full circular hole axes (plus 2 slotted cutouts)."
    },
    {
      "id": "nist_ctc_04",
      "filename": "nist_ctc_04_asme1_ap242-e1.stp",
      "sha256": "20b43b54ce25d4ed17cff794084c406e831c687f5b62471d3371eef33669e355",
      "category": "flange_cover_plate",
      "is_hard_geometry": false,
      "ground_truth_source": "NIST official drawing nist_ctc_04_asme1_rd.pdf (View 1)",
      "expected": {
        "solid_count": 1,
        "hole_axes_exact": null,
        "hole_axes_min": 44,
        "hole_axes_tol": 0,
        "bolt_pattern_count_exact": 0,
        "bolt_pattern_count_min": null,
        "bolt_pattern_expected_holes": null,
        "has_fillets": true,
        "fillets_min": 4,
        "has_chamfers": true,
        "chamfers_min": 20,
        "part_type_constraint": "not_shaft",
        "wall_thickness_mm": null,
        "expected_unverified_geometry": false
      },
      "notes": "30xØ14 perimeter holes with 30xØ20x90deg conical countersinks + 4xØ20 counterbored + 4xM12 tapped + >=6xØ6.65 rail holes + side Ø10 holes; non-circular perimeter contour (0 circular bolt patterns)."
    },
    {
      "id": "nist_ctc_05",
      "filename": "nist_ctc_05_asme1_ap242-e1.stp",
      "sha256": "59bbc09a34621c03106e4c1b2a5bc909fdb67463117c16c4965ee7a6fe5c1521",
      "category": "flanged_shaft_hub",
      "is_hard_geometry": false,
      "ground_truth_source": "NIST official drawing nist_ctc_05_asme1_rd.pdf (Views 1-2)",
      "expected": {
        "solid_count": 1,
        "hole_axes_exact": null,
        "hole_axes_min": 16,
        "hole_axes_tol": 0,
        "bolt_pattern_count_exact": 1,
        "bolt_pattern_count_min": 1,
        "bolt_pattern_expected_holes": 10,
        "bolt_pattern_pcd_mm": 444.5,
        "has_fillets": true,
        "fillets_min": 2,
        "has_chamfers": null,
        "chamfers_min": null,
        "part_type_constraint": null,
        "wall_thickness_mm": null,
        "expected_unverified_geometry": null
      },
      "notes": "Flanged stepped hub/shaft: 10-hole circular bolt circle on main circular flange around Ø10.000 in (254 mm) central bore + >=3 radial flat holes + >=2 side lug holes (opposite flat/lug occluded). Hybrid flange-shaft geometry so part_type left unverified."
    },
    {
      "id": "nist_ftc_06",
      "filename": "nist_ftc_06_asme1_ap242-e2.stp",
      "sha256": "b87afb7f25adc0d44d12e182209d50f0b085b533c0742fb8ffd58f4c87403447",
      "category": "multi_axis_fixture_block",
      "is_hard_geometry": false,
      "ground_truth_source": "NIST official FSI nist_ftc_06_asme1_rd_fsi.pdf & drawing Views A-B",
      "expected": {
        "solid_count": 1,
        "hole_axes_exact": 12,
        "hole_axes_min": 12,
        "hole_axes_tol": 0,
        "bolt_pattern_count_exact": 0,
        "bolt_pattern_count_min": null,
        "bolt_pattern_expected_holes": null,
        "has_fillets": true,
        "fillets_min": 24,
        "has_chamfers": false,
        "chamfers_min": null,
        "part_type_constraint": "not_shaft",
        "wall_thickness_mm": null,
        "expected_unverified_geometry": false
      },
      "notes": "Official FSI exact inventory: 4 horizontal counterbored (F6-F9/F36-F39) + 4 vertical counterbored (F18-F25) + 2 horizontal counterbored (F30-F33) + 2 vertical blind holes in tapered cones (F76, F78) = 12 distinct hole axes (22 cylindrical segments); 24X R.125 fillets (F44-F67); 0 chamfers."
    },
    {
      "id": "nist_ftc_07",
      "filename": "nist_ftc_07_asme1_ap242-e2.stp",
      "sha256": "aa8115c12e12a99cc439477cbfd222916f9ec629fbb3c9002b18e0c264c9a892",
      "category": "multi_axis_enclosure_housing",
      "is_hard_geometry": false,
      "ground_truth_source": "NIST official FSI nist_ftc_07_asme1_rd_fsi.pdf & drawing Views A-C",
      "expected": {
        "solid_count": 1,
        "hole_axes_exact": 23,
        "hole_axes_min": 23,
        "hole_axes_tol": 0,
        "bolt_pattern_count_exact": 0,
        "bolt_pattern_count_min": null,
        "bolt_pattern_expected_holes": null,
        "has_fillets": true,
        "fillets_min": 4,
        "has_chamfers": null,
        "chamfers_min": null,
        "part_type_constraint": "not_shaft",
        "wall_thickness_mm": null,
        "expected_unverified_geometry": null
      },
      "notes": "Official FSI exact inventory: 4 cover mtg (F3,F5,F15-F16) + 4 back panel mtg (F19-F22) + 4 counterbored (F28-F35) + 3 gland side (F40-F42) + 4 placard side (F43-F46) + 4 bulkhead side (F47-F50) = 23 hole axes; 0 circular bolt patterns; 20 BSplineSurface faces on enclosure corners/rim."
    },
    {
      "id": "nist_ftc_08",
      "filename": "nist_ftc_08_asme1_ap242-e2.stp",
      "sha256": "7b9283b4288d152fd181d76c39285d7c79fbba34fda1e14a41ac4a983f6d68b3",
      "category": "machined_cover_plate",
      "is_hard_geometry": false,
      "ground_truth_source": "NIST official FSI nist_ftc_08_asme1_rc1_fsi.pdf & drawing Views A-B",
      "expected": {
        "solid_count": 1,
        "hole_axes_exact": 20,
        "hole_axes_min": 20,
        "hole_axes_tol": 0,
        "bolt_pattern_count_exact": 0,
        "bolt_pattern_count_min": null,
        "bolt_pattern_expected_holes": null,
        "has_fillets": true,
        "fillets_min": 4,
        "has_chamfers": null,
        "chamfers_min": null,
        "part_type_constraint": "not_shaft",
        "wall_thickness_mm": null,
        "expected_unverified_geometry": false
      },
      "notes": "Official FSI exact inventory: 4 main mtg (F2,F3,F21-F22) + 10 PCB mtg (F5-F14) + 2 datum G (F15-F16) + 4 datum H/J/K/L (F17-F20) = 20 full circular hole axes (keyed switch/E-stop cutouts F29-F31 are notched partial arcs)."
    },
    {
      "id": "nist_ftc_09",
      "filename": "nist_ftc_09_asme1_ap242-e1.stp",
      "sha256": "f1215fe15a78085a9fa78dd81714caf774b59071be92580b04ebfdc19f52a1bd",
      "category": "sheet_metal_panel_bracket",
      "is_hard_geometry": false,
      "ground_truth_source": "NIST official FSI nist_ftc_09_asme1_rd_fsi.pdf & drawing Views A-D",
      "expected": {
        "solid_count": 1,
        "hole_axes_exact": 29,
        "hole_axes_min": 29,
        "hole_axes_tol": 0,
        "bolt_pattern_count_exact": null,
        "bolt_pattern_count_min": null,
        "bolt_pattern_expected_holes": null,
        "has_fillets": null,
        "fillets_min": null,
        "has_chamfers": true,
        "chamfers_min": 4,
        "part_type_constraint": "not_shaft",
        "wall_thickness_mm": 3.035,
        "expected_unverified_geometry": false
      },
      "notes": "Official FSI exact inventory: 4 corner Ø0.234 w/ 4x .03x.03 conical chamfers (F14-F17) + 1 Ø0.750 + 2 Ø0.221 + 4 Ø0.250 + 3+3 Ø0.250 + 3 polar Ø0.156 + 2 Ø0.315 + 3 Ø0.281 + 4 Ø0.156 = 29 full circular holes (keyed F11 and slots F29-F31 are partial arcs). Sheet thickness = 0.1195 in (3.035 mm)."
    },
    {
      "id": "nist_ftc_10",
      "filename": "nist_ftc_10_asme1_ap242-e2.stp",
      "sha256": "9d7711f48e81831c5d1838fdac5c11c0de1aa9b61f3c1d67930a7638b3b25e69",
      "category": "multi_axis_fluid_manifold",
      "is_hard_geometry": true,
      "ground_truth_source": "NIST official FSI nist_ftc_10_asme1_rb_fsi.pdf & drawing Views A-C",
      "expected": {
        "solid_count": 1,
        "hole_axes_exact": 30,
        "hole_axes_min": 30,
        "hole_axes_tol": 0,
        "bolt_pattern_count_exact": 0,
        "bolt_pattern_count_min": null,
        "bolt_pattern_expected_holes": null,
        "has_fillets": true,
        "fillets_min": 4,
        "has_chamfers": null,
        "chamfers_min": null,
        "part_type_constraint": "not_shaft",
        "wall_thickness_mm": null,
        "expected_unverified_geometry": null
      },
      "notes": "Official FSI exact inventory: 4 corner Ø6/Ø10 CBORE + 3 Ø3.5 + 8 Ø2.5 pocket intersecting holes + 2 Ø5.5 cross-drilled + 3 Ø3.5 slot boss + 6 M3 + 4 Ø7/Ø10 double-ended cross-drilled manifold ports = 30 hole axes. High-stress intersecting cross-drilled cylinders."
    },
    {
      "id": "nist_ftc_11",
      "filename": "nist_ftc_11_asme1_ap242-e2.stp",
      "sha256": "20a92edf514ae0989d556f9c7b9f065aed741cfbb361b7fe4cb7938a1eb5c232",
      "category": "toroidal_seal_ring",
      "is_hard_geometry": true,
      "ground_truth_source": "NIST official FSI nist_ftc_11_asme1_rb_fsi.pdf & Section View B",
      "expected": {
        "solid_count": 1,
        "hole_axes_exact": null,
        "hole_axes_min": 0,
        "hole_axes_tol": 0,
        "bolt_pattern_count_exact": 0,
        "bolt_pattern_count_min": null,
        "bolt_pattern_expected_holes": null,
        "has_fillets": true,
        "fillets_min": 2,
        "has_chamfers": false,
        "chamfers_min": null,
        "part_type_constraint": "not_shaft",
        "wall_thickness_mm": 1.93,
        "expected_unverified_geometry": false
      },
      "notes": "Recessed elastomeric ring (Ø63 OD, Ø32 ID, 3.0 mm height, 1.93 mm web thickness). Official FSI specifies F2/F3 are inner/outer Toroid major diameters (2X R1.5), not cylinders, so cylindrical hole count is geometry-dependent (left unverified); 0 bolt patterns, >=2 toroidal fillets, 0 chamfers."
    },
    {
      "id": "freecad_as1_ac_214",
      "filename": "freecad_as1_ac_214.stp",
      "sha256": "1bb1a0e55dc4a0169e329529eb520596690f8745077c1bdd2f9fa41fa5a2aa95",
      "category": "multi_solid_assembly",
      "is_hard_geometry": true,
      "ground_truth_source": "Independent 4-view orthographic wireframe freecad_as1_ac_214.stp.svg.png + ISO CAx-IF AS1 assembly structure",
      "expected": {
        "solid_count": 18,
        "hole_axes_exact": null,
        "hole_axes_min": 8,
        "hole_axes_tol": 0,
        "bolt_pattern_count_exact": 0,
        "bolt_pattern_count_min": null,
        "bolt_pattern_expected_holes": null,
        "has_fillets": false,
        "fillets_min": null,
        "has_chamfers": false,
        "chamfers_min": null,
        "part_type_constraint": "not_shaft",
        "wall_thickness_mm": null,
        "expected_unverified_geometry": true
      },
      "notes": "18-solid assembly (base plate, 2 L-brackets, 6 bolts, 6 nuts, 1 rod, 2 rod nuts; pure Plane+Cylinder faces, 0 fillets, 0 chamfers). Must trigger multi-solid unverified_geometry warning and never score 100."
    },
    {
      "id": "freecad_schenkel",
      "filename": "freecad_schenkel.stp",
      "sha256": "69df4cb83831b2e0b9e9d7a04c72c893c6dcc82f2c18c4dd2f3280144a6c8088",
      "category": "curved_calibration_bracket",
      "is_hard_geometry": true,
      "ground_truth_source": "Independent 4-view orthographic wireframe freecad_schenkel.stp.svg.png",
      "expected": {
        "solid_count": 1,
        "hole_axes_exact": null,
        "hole_axes_min": 0,
        "hole_axes_tol": 0,
        "bolt_pattern_count_exact": 0,
        "bolt_pattern_count_min": null,
        "bolt_pattern_expected_holes": null,
        "has_fillets": true,
        "fillets_min": 4,
        "has_chamfers": null,
        "chamfers_min": null,
        "part_type_constraint": "not_shaft",
        "wall_thickness_mm": null,
        "expected_unverified_geometry": null
      },
      "notes": "155x155x20 mm triangular bracket with embossed V.1.1-Z text, 3 rounded cutouts, SurfaceOfExtrusion + SurfaceOfRevolution + 11 Toroids + 12 Spheres. Exact small-feature hole count unverified from wireframe."
    },
    {
      "id": "occt_linkrods",
      "filename": "occt_linkrods.step",
      "sha256": "3674e4b01ee0e983c81ed170f0574cda201ad08e0f7b46e05e4f4613400fd5f7",
      "category": "freeform_nurbs_linkrod",
      "is_hard_geometry": true,
      "ground_truth_source": "Independent 4-view orthographic wireframe occt_linkrods.step.svg.png",
      "expected": {
        "solid_count": 1,
        "hole_axes_exact": 2,
        "hole_axes_min": 2,
        "hole_axes_tol": 0,
        "bolt_pattern_count_exact": 0,
        "bolt_pattern_count_min": null,
        "bolt_pattern_expected_holes": null,
        "has_fillets": true,
        "fillets_min": 2,
        "has_chamfers": false,
        "chamfers_min": null,
        "part_type_constraint": "not_shaft",
        "wall_thickness_mm": null,
        "expected_unverified_geometry": true
      },
      "notes": "S-curved connecting linkrod with 18/37 BSplineSurface freeform faces (48.6%) and exactly 2 parallel end bores along Z. Tiny model scale (5.11x1.62x2.00 mm) plus dominant BSpline surfaces must flag freeform unverified_geometry."
    },
    {
      "id": "occt_screw",
      "filename": "occt_screw.step",
      "sha256": "4b3649a4f5c4f05c7a06a402a91fe2fd7e3cba1615520fbd8c62a62610ad3e69",
      "category": "shaft_fastener",
      "is_hard_geometry": false,
      "ground_truth_source": "Independent 4-view orthographic wireframe occt_screw.step.svg.png",
      "expected": {
        "solid_count": 1,
        "hole_axes_exact": 0,
        "hole_axes_min": 0,
        "hole_axes_tol": 0,
        "bolt_pattern_count_exact": 0,
        "bolt_pattern_count_min": null,
        "bolt_pattern_expected_holes": null,
        "has_fillets": null,
        "fillets_min": null,
        "has_chamfers": true,
        "chamfers_min": 1,
        "part_type_constraint": "shaft",
        "wall_thickness_mm": null,
        "expected_unverified_geometry": false
      },
      "notes": "Slotted countersunk screw (Ø20 head x 42.3 mm length, L/D = 2.115): 0 internal holes, 0 bolt patterns, conical tip chamfer + countersunk head cone, cylindrical shaft shank."
    },
    {
      "id": "prusa_mini_pinion",
      "filename": "prusa_mini_pinion.stp",
      "sha256": "f57227aa2fb283d546529c69b15b01fd7bfee7f0f0f9ba9e01f0971e551b16a4",
      "category": "machined_pinion_gear",
      "is_hard_geometry": true,
      "ground_truth_source": "Independent 4-view orthographic wireframe prusa_mini_pinion.stp.svg.png",
      "expected": {
        "solid_count": 1,
        "hole_axes_exact": 2,
        "hole_axes_min": 2,
        "hole_axes_tol": 0,
        "bolt_pattern_count_exact": 0,
        "bolt_pattern_count_min": null,
        "bolt_pattern_expected_holes": null,
        "has_fillets": null,
        "fillets_min": null,
        "has_chamfers": true,
        "chamfers_min": 1,
        "part_type_constraint": "not_shaft",
        "wall_thickness_mm": null,
        "expected_unverified_geometry": false
      },
      "notes": "16-tooth machined metal pinion gear (12.3x12.4x10.0 mm): exactly 2 internal hole axes (1 central axial bore + 1 radial set-screw hole); 0 bolt patterns (external gear tooth roots must not be counted as holes or bolt circles); chamfered tooth tips/ends."
    },
    {
      "id": "prusa_mini_filament_spur",
      "filename": "prusa_mini_filament_spur.stp",
      "sha256": "9ce89f23d1a9bc15cc115e78f68ef2b798cddc00cd68b2b2b028715fe9af5f9e",
      "category": "involute_spur_gear_freeform",
      "is_hard_geometry": true,
      "ground_truth_source": "Independent 4-view orthographic wireframe prusa_mini_filament_spur.stp.svg.png",
      "expected": {
        "solid_count": 1,
        "hole_axes_exact": 1,
        "hole_axes_min": 1,
        "hole_axes_tol": 0,
        "bolt_pattern_count_exact": 0,
        "bolt_pattern_count_min": null,
        "bolt_pattern_expected_holes": null,
        "has_fillets": null,
        "fillets_min": null,
        "has_chamfers": true,
        "chamfers_min": 1,
        "part_type_constraint": "not_shaft",
        "wall_thickness_mm": null,
        "expected_unverified_geometry": true
      },
      "notes": "45-tooth involute spur gear integral with stepped shaft and knurled filament groove (25.7x25.7x27.5 mm, 567 faces, 174 BSplineSurface tooth flanks): exactly 1 central axial bore along Z, 0 circular bolt patterns (teeth/knurls are external), chamfered ends, dominant BSpline freeform surfaces."
    }
  ]
}
```
