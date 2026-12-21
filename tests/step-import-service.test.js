import assert from 'node:assert/strict';
import { existsSync, mkdtempSync, readFileSync, rmSync } from 'node:fs';
import { join, resolve } from 'node:path';
import { tmpdir } from 'node:os';

import { runScript as runFreeCADScript } from '../lib/runner.js';
import { hasFreeCADRuntime } from '../lib/paths.js';
import {
  analyzeStep,
  createStepImportService,
  FREECAD_RUNTIME_UNAVAILABLE_CODE,
  INVALID_STEP_GEOMETRY_CODE,
} from '../src/services/import/step-import-service.js';

const ROOT = resolve(import.meta.dirname, '..');
const FIXTURES = join(ROOT, 'tests', 'fixtures', 'imports');
const tempRoot = mkdtempSync(join(tmpdir(), 'fcad-step-import-'));

try {
  const fcstdAnalysis = await analyzeStep(tempRoot, async (scriptName, input) => {
    assert.equal(scriptName, 'inspect_model.py');
    assert.equal(input.file.endsWith('.fcstd'), true);
    return {
      model: {
        solid_count: 1,
        volume: 1250,
        area: 420,
        faces: 12,
        edges: 34,
        bounding_box: {
          size: [40, 20, 8],
        },
      },
    };
  }, join(FIXTURES, 'small_assembly.fcstd'));

  assert.equal(fcstdAnalysis.format, 'fcstd');
  assert.equal(fcstdAnalysis.import_diagnostics.format, 'fcstd');
  assert.equal(fcstdAnalysis.import_diagnostics.fail_closed, false);
  assert.equal(fcstdAnalysis.import_diagnostics.part_vs_assembly.body_count, 1);
  assert.equal(fcstdAnalysis.model_metadata.volume, 1250);
  assert.deepEqual(fcstdAnalysis.model_metadata.bounding_box.size, [40, 20, 8]);
  assert.equal(fcstdAnalysis.bootstrap_warnings.length >= 2, true);
  assert.equal(fcstdAnalysis.confidence_map.feature_extraction.level, 'low');

  const weakStepAnalysis = await analyzeStep(tempRoot, async (scriptName) => {
    if (scriptName === 'step_feature_detector.py') {
      throw new Error('feature detector exploded');
    }
    if (scriptName === 'inspect_model.py') {
      throw new Error('shape is invalid');
    }
    throw new Error(`Unexpected script: ${scriptName}`);
  }, join(FIXTURES, 'simple_bracket.step'));

  assert.equal(weakStepAnalysis.success, true);
  assert.equal(weakStepAnalysis.fallback, true);
  assert.equal(weakStepAnalysis.import_diagnostics.fail_closed, false);
  assert.equal(weakStepAnalysis.import_diagnostics.conditions.empty_import, false);
  assert.equal(weakStepAnalysis.import_diagnostics.conditions.partial_import, true);
  assert.equal(weakStepAnalysis.import_diagnostics.unit_assumption.assumed, true);
  assert.equal(weakStepAnalysis.confidence_map.overall.level, 'low');
  assert.match(
    weakStepAnalysis.bootstrap_warnings.join('\n'),
    /metadata-only fallback/i
  );

  await assert.rejects(
    analyzeStep(tempRoot, async () => ({}), join(FIXTURES, 'unsupported.txt')),
    /Unsupported import file format/
  );

  const importService = createStepImportService({
    analyzeStepFn: async (_freecadRoot, _runScript, modelFilePath) => ({
      success: true,
      source_step: modelFilePath,
      suggested_config: {
        name: 'fixture_import',
        import: { source_step: modelFilePath, template_only: true },
        export: { step: true, stl: true },
        drawing: { scale: 'auto', title: 'Fixture import' },
        manufacturing: { process: 'machining' },
      },
      import_diagnostics: {
        source_model: modelFilePath,
        format: 'step',
        import_kind: 'assembly',
        body_count: 3,
        conditions: {
          empty_import: false,
          partial_import: true,
          unsupported_import: false,
          unstable_import: false,
        },
        fail_closed: false,
        confidence: {
          level: 'medium',
          score: 0.62,
          rationale: 'Fixture contract test.',
        },
      },
      bootstrap_summary: {
        review_gate: {
          status: 'review_required',
          reason: 'warnings_present',
        },
      },
      bootstrap_warnings: ['Assembly import needs human confirmation.'],
      confidence_map: {
        overall: {
          level: 'medium',
          score: 0.62,
          rationale: 'Fixture contract test.',
        },
      },
    }),
  });

  const imported = await importService({
    freecadRoot: tempRoot,
    runScript: async () => ({}),
    filePath: join(FIXTURES, 'small_assembly.step'),
  });

  assert.equal(imported.success, true);
  assert.equal(imported.importDiagnostics.import_kind, 'assembly');
  assert.equal(imported.importDiagnostics.conditions.partial_import, true);
  assert.deepEqual(imported.bootstrapWarnings, ['Assembly import needs human confirmation.']);
  assert.equal(imported.bootstrapSummary.review_gate.status, 'review_required');
  assert.equal(imported.confidenceMap.overall.level, 'medium');
  assert.equal(imported.configPath, 'configs/imports/small_assembly.toml');

  const copiedModel = readFileSync(imported.modelFile, 'utf8');
  assert.match(copiedModel, /small assembly STEP fixture/);
  const configText = readFileSync(join(tempRoot, imported.configPath), 'utf8');
  assert.match(configText, /name = "fixture_import"/);
  assert.match(configText, /\[import\]/);

  // 1) INVALID_STEP_GEOMETRY must NEVER fall back to inspect_model.py or return success:true
  let inspectCalledOnInvalid = false;
  await assert.rejects(
    analyzeStep(tempRoot, async (scriptName) => {
      if (scriptName === 'step_feature_detector.py') {
        const err = new Error('Loaded STEP shape has no solids');
        err.code = INVALID_STEP_GEOMETRY_CODE;
        err.details = 'no_solids';
        err.scriptError = {
          success: false,
          code: INVALID_STEP_GEOMETRY_CODE,
          error: 'Loaded STEP shape has no solids',
          details: 'no_solids',
        };
        throw err;
      }
      inspectCalledOnInvalid = true;
      return { model: { volume: 10, faces: 1 } };
    }, join(FIXTURES, 'invalid', 'open_shell_no_solid.step')),
    (err) => err?.code === INVALID_STEP_GEOMETRY_CODE && err?.details === 'no_solids'
  );
  assert.equal(inspectCalledOnInvalid, false, 'INVALID_STEP_GEOMETRY must not invoke inspect_model.py fallback');

  // 2) Runtime unavailability stays distinct from INVALID_STEP_GEOMETRY and marks geometry_detection_succeeded=false
  const runtimeUnavailableAnalysis = await analyzeStep(tempRoot, async (scriptName) => {
    const err = new Error('FreeCAD not available');
    err.code = FREECAD_RUNTIME_UNAVAILABLE_CODE;
    throw err;
  }, join(FIXTURES, 'simple_bracket.step'));
  assert.equal(runtimeUnavailableAnalysis.fallback, true);
  assert.equal(runtimeUnavailableAnalysis.import_diagnostics.fallback_used, true);
  assert.equal(runtimeUnavailableAnalysis.import_diagnostics.geometry_detection_succeeded, false);

  // 3) Live FreeCAD runtime parity check when runtime is installed
  if (hasFreeCADRuntime()) {
    const liveBracket = await analyzeStep(ROOT, runFreeCADScript, join(FIXTURES, 'simple_bracket.step'));
    assert.equal(liveBracket.success, true);
    assert.equal(liveBracket.fallback, undefined);
    assert.equal(liveBracket.import_diagnostics.geometry_detection_succeeded, true);
    assert.equal(liveBracket.body_count, 1);
    assert.equal(liveBracket.features.cylinders.length >= 3, true);

    const liveAssembly = await analyzeStep(ROOT, runFreeCADScript, join(FIXTURES, 'small_assembly.step'));
    assert.equal(liveAssembly.success, true);
    assert.equal(liveAssembly.import_diagnostics.geometry_detection_succeeded, true);
    assert.equal(liveAssembly.body_count, 3);
    assert.equal(liveAssembly.import_diagnostics.import_kind, 'assembly');

    for (const badName of ['empty_data.step', 'corrupt_syntax.step', 'open_shell_no_solid.step']) {
      const badPath = join(FIXTURES, 'invalid', badName);
      assert.equal(existsSync(badPath), true, `missing invalid fixture ${badName}`);
      await assert.rejects(
        analyzeStep(ROOT, runFreeCADScript, badPath),
        (err) => err?.code === INVALID_STEP_GEOMETRY_CODE,
        `expected INVALID_STEP_GEOMETRY for ${badName}`
      );
    }
  }
} finally {
  rmSync(tempRoot, { recursive: true, force: true });
}

console.log('step-import-service.test.js: ok');
