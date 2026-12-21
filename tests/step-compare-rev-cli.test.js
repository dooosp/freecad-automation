import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { copyFileSync, existsSync, mkdtempSync, readFileSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join, resolve } from 'node:path';

import { validateInspectionPlan } from '../lib/inspection-plan-contract.js';
import { validateRevisionImpactReport } from '../lib/revision-impact-contract.js';
import { hasFreeCADRuntime } from '../lib/paths.js';
import {
  buildInspectionPlanFromStepImpact,
  renderInspectionChecksheet,
} from '../src/services/inspection-plan/inspection-plan-service.js';
import { buildStepRevisionImpactReport } from '../src/services/revision-impact/revision-impact-service.js';

const ROOT = resolve(import.meta.dirname, '..');
const CLI = join(ROOT, 'bin', 'fcad.js');
const FIXTURES = join(ROOT, 'tests', 'fixtures', 'imports');
const REVIEW_PACK = join(ROOT, 'tests', 'fixtures', 'd-artifacts', 'sample_review_pack.canonical.json');

// 1) Input validation: reject single-side STEP and mixed STEP + JSON inputs
{
  const singleBase = spawnSync('node', [CLI, 'compare-rev', '--baseline-step', join(FIXTURES, 'simple_bracket.step')], {
    cwd: ROOT,
    encoding: 'utf8',
    timeout: 30_000,
  });
  assert.notEqual(singleBase.status, 0);
  assert.match(singleBase.stderr, /--baseline-step.*--candidate-step|both/i);

  const singleCand = spawnSync('node', [CLI, 'compare-rev', '--candidate-step', join(FIXTURES, 'simple_bracket.step')], {
    cwd: ROOT,
    encoding: 'utf8',
    timeout: 30_000,
  });
  assert.notEqual(singleCand.status, 0);
  assert.match(singleCand.stderr, /--baseline-step.*--candidate-step|both/i);

  const mixedFlags = spawnSync('node', [CLI, 'compare-rev', REVIEW_PACK, '--baseline-step', join(FIXTURES, 'simple_bracket.step'), '--candidate-step', join(FIXTURES, 'simple_bracket.step')], {
    cwd: ROOT,
    encoding: 'utf8',
    timeout: 30_000,
  });
  assert.notEqual(mixedFlags.status, 0);
  assert.match(mixedFlags.stderr, /mix|cannot combine/i);

  const mixedPos = spawnSync('node', [CLI, 'compare-rev', REVIEW_PACK, join(FIXTURES, 'simple_bracket.step')], {
    cwd: ROOT,
    encoding: 'utf8',
    timeout: 30_000,
  });
  assert.notEqual(mixedPos.status, 0);
  assert.match(mixedPos.stderr, /mix|STEP/i);

  const jsonInsideStepFlag = spawnSync('node', [CLI, 'compare-rev', '--baseline-step', REVIEW_PACK, '--candidate-step', join(FIXTURES, 'simple_bracket.step')], {
    cwd: ROOT,
    encoding: 'utf8',
    timeout: 30_000,
  });
  assert.notEqual(jsonInsideStepFlag.status, 0);
  assert.match(jsonInsideStepFlag.stderr, /mix|non-STEP|\.step/i);

  const jsonOptionInStepMode = spawnSync('node', [
    CLI, 'compare-rev',
    '--baseline-step', join(FIXTURES, 'simple_bracket.step'),
    '--candidate-step', join(FIXTURES, 'simple_bracket.step'),
    '--baseline-config', REVIEW_PACK,
  ], {
    cwd: ROOT,
    encoding: 'utf8',
    timeout: 30_000,
  });
  assert.notEqual(jsonOptionInStepMode.status, 0);
  assert.match(jsonOptionInStepMode.stderr, /mix|--baseline-config/i);
}

// 1b) Unit contract: buildStepRevisionImpactReport + buildInspectionPlanFromStepImpact
// links 60 -> 62 mm reinspection candidate while blocking approval/release without identity/tolerance
{
  const syntheticBoreShiftDiff = {
    success: true,
    analysis_source: 'step_brep_diff',
    coordinate_frame_check: { status: 'consistent', auto_aligned: false },
    baseline: { bounding_box: { center: [80, 60, 40] }, volume_mm3: 1307548.7282, face_count: 37 },
    candidate: { bounding_box: { center: [80, 60, 40] }, volume_mm3: 1307548.7282, face_count: 37 },
    events: [
      {
        event_type: 'hole_position_changed',
        feature_id: 'geom:hole_axis_2',
        before_center: [110, 60, 40],
        after_center: [112, 60, 40],
        before_axis_anchor: [110, 60, 0],
        after_axis_anchor: [112, 60, 0],
        displacement_vector_mm: [2, 0, 0],
        center_delta_mm: 2.0,
        coaxial_segments: [
          { diameter_mm: 50, depth_mm: 24, axial_range_mm: [56, 80] },
          { diameter_mm: 24, depth_mm: 56, axial_range_mm: [0, 56] },
        ],
      },
    ],
    center_distance_changes: [
      {
        pair_id: 'geom:axis_pair_1_2',
        axis_a_id: 'geom:hole_axis_1',
        axis_b_id: 'geom:hole_axis_2',
        before_distance_mm: 60.0,
        after_distance_mm: 62.0,
        delta_mm: 2.0,
        is_primary_bore_pair: true,
      },
    ],
  };

  const impact = buildStepRevisionImpactReport({
    stepDiff: syntheticBoreShiftDiff,
    baselineStepSha256: '1'.repeat(64),
    candidateStepSha256: '2'.repeat(64),
    generatedAt: '2026-12-18T00:00:00Z',
  });
  assert.equal(validateRevisionImpactReport(impact).ok, true);
  assert.equal(impact.summary.decision, 'blocked_insufficient_identity_or_inputs');
  assert.equal(impact.reinspection_plan.status, 'blocked');
  assert.equal(impact.summary.reinspection_required_count, 2);
  const cdItem = impact.reinspection_plan.items.find((i) => i.affected_entity_id === 'geom:axis_pair_1_2');
  assert.ok(cdItem, 'Expected primary bore center-distance reinspection item');
  assert.equal(cdItem.nominal_value, 62.0);
  assert.equal(cdItem.tolerance, null);
  assert.equal(cdItem.specification_ref, null);
  // Pure STEP comparison must never infer tolerance or datum changes
  assert.equal(impact.changes.some((c) => c.change_type === 'tolerance_change' || c.change_type === 'datum_or_reference_change'), false);

  const deltaPlan = buildInspectionPlanFromStepImpact({
    revisionImpact: impact,
    impactPath: 'step-input/step-impact.json',
    impactSha256: '3'.repeat(64),
    generatedAt: '2026-12-18T00:00:00Z',
  });
  assert.equal(validateInspectionPlan(deltaPlan).ok, true);
  assert.equal(deltaPlan.status, 'blocked');
  assert.equal(deltaPlan.items.length, 2);
  const planCdItem = deltaPlan.items.find((i) => i.characteristic_id === 'geom:axis_pair_1_2');
  assert.equal(planCdItem.nominal_value, 62);
  assert.equal(planCdItem.lower_limit, null);
  assert.equal(planCdItem.upper_limit, null);
  assert.equal(planCdItem.acceptance_rule, null);
  const checksheet = renderInspectionChecksheet(deltaPlan);
  assert.match(checksheet, /geom:axis_pair_1_2/);
  assert.match(checksheet, /,62,,,mm,/);

  const axial = buildStepRevisionImpactReport({
    stepDiff: {
      ...syntheticBoreShiftDiff,
      events: [{
        ...syntheticBoreShiftDiff.events[0],
        before_center: [24, 18, 12.5], after_center: [24, 18, 2.5],
        center_delta_mm: 10, displacement_vector_mm: [0, 0, -10],
        axial_moves: [{ before_range_mm: [10, 15], after_range_mm: [0, 5], delta_mm: -10 }],
      }],
      center_distance_changes: [],
    },
    baselineStepSha256: '1'.repeat(64),
    candidateStepSha256: '2'.repeat(64),
  });
  assert.equal(axial.reinspection_plan.status, 'blocked');
  assert.equal(axial.summary.reinspection_required_count, 1);
  assert.match(axial.reinspection_plan.items[0].recommended_inspection_scope, /axial placement/);
  const swapped = buildStepRevisionImpactReport({
    stepDiff: {
      success: true,
      events: [{
        event_type: 'unclassified_geometry_change',
        feature_id: 'geom:unclassified_residual',
        plane_area_changes: [{ normal: [1, 0, 0], offset_mm: 10, before_mm2: 30, after_mm2: 60 }],
        residual_volume_delta_mm3: 0,
      }],
    },
    baselineStepSha256: '1'.repeat(64),
    candidateStepSha256: '2'.repeat(64),
  });
  assert.equal(swapped.summary.reinspection_required_count, 1);
  assert.ok(swapped.summary.review_required_count > 0);
  assert.equal(swapped.reinspection_plan.status, 'blocked');
  assert.match(swapped.reinspection_plan.items[0].recommended_inspection_scope, /pocket depths/);
}

// 2) Real FreeCAD runtime CLI end-to-end: A->A and A->B isolated anonymous STEP files
if (hasFreeCADRuntime()) {
  const workDir = mkdtempSync(join(tmpdir(), 'fcad-a5-cli-'));
  try {
    // Copy identical fixture into isolated empty directory under anonymous names
    const dirSame = join(workDir, 'same');
    const diffSame = join(workDir, 'same-diff.json');
    const impactSame = join(workDir, 'same-impact.json');
    const anonA = join(workDir, 'opaque_base.step');
    const anonB = join(workDir, 'opaque_cand.step');
    copyFileSync(join(FIXTURES, 'machined_hole_pattern.step'), anonA);
    copyFileSync(join(FIXTURES, 'machined_hole_pattern.step'), anonB);

    const sameRun = spawnSync('node', [
      CLI, 'compare-rev',
      '--baseline-step', anonA,
      '--candidate-step', anonB,
      '--out', diffSame,
      '--impact-out', impactSame,
      '--generated-at', '2026-12-18T00:00:00Z',
    ], { cwd: ROOT, encoding: 'utf8', timeout: 120_000 });
    assert.equal(sameRun.status, 0, `${sameRun.stdout}\n${sameRun.stderr}`);
    assert.equal(existsSync(diffSame), true);
    assert.equal(existsSync(impactSame), true);

    const diffDoc = JSON.parse(readFileSync(diffSame, 'utf8'));
    assert.equal(diffDoc.geometry_change_count, 0);
    assert.equal(diffDoc.reinspection_required, false);

    const impactDoc = JSON.parse(readFileSync(impactSame, 'utf8'));
    const validation = validateRevisionImpactReport(impactDoc);
    assert.equal(validation.ok, true, `Impact validation failed: ${JSON.stringify(validation.errors)}`);
    // Without part/revision identity, approval must remain blocked
    assert.equal(impactDoc.summary.decision, 'blocked_insufficient_identity_or_inputs');
    assert.equal(impactDoc.reinspection_plan.status, 'blocked');
    assert.equal(impactDoc.changes.some((c) => c.change_type === 'tolerance_change' || c.change_type === 'datum_or_reference_change'), false);

    // Build delta inspection plan from STEP impact -> must remain blocked when identity/tolerance absent
    const plan = buildInspectionPlanFromStepImpact({
      revisionImpact: impactDoc,
      impactPath: 'step-input/step-impact.json',
      impactSha256: 'a'.repeat(64),
      generatedAt: '2026-12-18T00:00:00Z',
    });
    assert.equal(validateInspectionPlan(plan).ok, true);
    assert.equal(plan.status, 'blocked');
    assert.equal(plan.boundaries.human_release_required, true);
    assert.equal(plan.boundaries.inspection_evidence, false);
    const csv = renderInspectionChecksheet(plan);
    assert.match(csv, /^plan_id,plan_item_id,/);

    // Existing JSON review-pack comparison still works untouched
    const jsonOut = join(workDir, 'json-compare.json');
    const jsonRun = spawnSync('node', [CLI, 'compare-rev', REVIEW_PACK, REVIEW_PACK, '--out', jsonOut], {
      cwd: ROOT,
      encoding: 'utf8',
      timeout: 60_000,
    });
    assert.equal(jsonRun.status, 0, `${jsonRun.stdout}\n${jsonRun.stderr}`);
    assert.equal(JSON.parse(readFileSync(jsonOut, 'utf8')).artifact_type, 'revision_comparison');
  } finally {
    rmSync(workDir, { recursive: true, force: true });
  }
}

console.log('step-compare-rev-cli.test.js: ok');
