import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { copyFileSync, mkdtempSync, readFileSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join, resolve } from 'node:path';

import { createDfmService } from '../src/services/analysis/dfm-service.js';
import { hasFreeCADRuntime } from '../lib/paths.js';

const ROOT = resolve(import.meta.dirname, '..');
const CLI = join(ROOT, 'bin', 'fcad.js');
const FIXTURES = join(ROOT, 'tests', 'fixtures', 'imports');
const INVALID_FIXTURES = join(FIXTURES, 'invalid');

// 1) Service routing: explicit STEP input calls brep_dfm.py and NEVER masks failure with TOML fallback
{
  let calledScript = null;
  let calledPythonFallback = false;
  const runDfm = createDfmService({
    runPythonJsonScriptFn: async () => {
      calledPythonFallback = true;
      return { success: true, score: 100, checks: [], issues: [], summary: { errors: 0, warnings: 0, info: 0, total: 0 } };
    },
    hasFreeCADRuntimeFn: () => true,
  });

  const invalidErr = Object.assign(new Error('corrupt STEP'), { code: 'INVALID_STEP_GEOMETRY' });
  await assert.rejects(
    () => runDfm({
      freecadRoot: ROOT,
      modelPath: join(INVALID_FIXTURES, 'corrupt_syntax.step'),
      process: 'machining',
      runScript: async (scriptName) => {
        calledScript = scriptName;
        throw invalidErr;
      },
    }),
    (err) => err && err.code === 'INVALID_STEP_GEOMETRY'
  );
  assert.equal(calledScript, 'brep_dfm.py');
  assert.equal(calledPythonFallback, false, 'STEP failure must never fall back to TOML dfm_checker.py');
}

// 2) Service routing: missing FreeCAD runtime returns FREECAD_RUNTIME_UNAVAILABLE for STEP input
{
  const runDfm = createDfmService({
    hasFreeCADRuntimeFn: () => false,
  });
  await assert.rejects(
    () => runDfm({
      freecadRoot: ROOT,
      modelPath: join(FIXTURES, 'simple_bracket.step'),
      process: 'machining',
    }),
    (err) => err && err.code === 'FREECAD_RUNTIME_UNAVAILABLE'
  );
}

// 3) Real CLI tests when FreeCAD runtime is available
if (hasFreeCADRuntime()) {
  const workDir = mkdtempSync(join(tmpdir(), 'fcad-a4-cli-'));
  try {
    // Copy valid fixture under anonymous name in completely empty folder (no sibling TOML/JSON)
    const anonStep = join(workDir, 'opaque_part_01.step');
    copyFileSync(join(FIXTURES, 'machined_hole_pattern.step'), anonStep);
    const manifestOut = join(workDir, 'dfm_manifest.json');

    const okRun = spawnSync('node', [CLI, 'dfm', anonStep, '--process', 'machining', '--manifest-out', manifestOut], {
      cwd: ROOT,
      encoding: 'utf8',
      timeout: 120_000,
    });
    assert.match(okRun.stdout, /DFM Engine:\s*brep_3d/i, `Expected brep_3d engine line:\n${okRun.stdout}\n${okRun.stderr}`);
    assert.match(okRun.stdout, /DFM Score:\s*\d+\/100/);
    const manifest = JSON.parse(readFileSync(manifestOut, 'utf8'));
    assert.equal(manifest.command, 'dfm');
    assert.equal(manifest.details.analysis_engine, 'brep_3d');

    // Corrupt STEP via CLI must exit non-zero and surface INVALID_STEP_GEOMETRY
    const badRun = spawnSync('node', [CLI, 'dfm', join(INVALID_FIXTURES, 'corrupt_syntax.step'), '--process', 'machining'], {
      cwd: ROOT,
      encoding: 'utf8',
      timeout: 60_000,
    });
    assert.notEqual(badRun.status, 0);
    assert.match(`${badRun.stdout}\n${badRun.stderr}`, /INVALID_STEP_GEOMETRY|Failed to read STEP|Invalid STEP/i);
  } finally {
    rmSync(workDir, { recursive: true, force: true });
  }
}

console.log('dfm-step-cli.test.js: ok');
