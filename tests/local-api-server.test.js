import assert from 'node:assert/strict';
import { chmodSync, mkdirSync, mkdtempSync, readFileSync, realpathSync, rmSync, symlinkSync, writeFileSync } from 'node:fs';
import { get } from 'node:http';
import { join, resolve } from 'node:path';
import { tmpdir } from 'node:os';
import { json } from 'node:stream/consumers';

import { buildImportBootstrapOptions } from '../public/js/studio/import-bootstrap-options.js';
import { buildArtifactManifest } from '../lib/artifact-manifest.js';
import { createLocalApiServer } from '../src/server/local-api-server.js';
import { validateLocalApiResponse } from '../src/server/local-api-schemas.js';
import {
  createBootstrapImportService,
  MAX_BOOTSTRAP_UPLOAD_BYTES,
} from '../src/services/import/bootstrap-import-service.js';

const ROOT = resolve(import.meta.dirname, '..');
const tmpRoot = realpathSync(mkdtempSync(join(tmpdir(), 'fcad-local-api-root-')));
const jobsDir = join(tmpRoot, 'jobs');
const PRIVATE_CONFIG_PATH = join(tmpRoot, 'private-source-config.toml');
const PRIVATE_RESULT_PATH = join(tmpRoot, 'nested', 'private-report.json');
const BOOTSTRAP_SESSION_ID = 'bootstrap-session-bridge-test';
const BOOTSTRAP_SESSION_DIR = join(ROOT, 'output', 'imports', BOOTSTRAP_SESSION_ID);
const BOOTSTRAP_SOURCE_MODEL_PATH = join(BOOTSTRAP_SESSION_DIR, 'source', 'simple_bracket.step');
const BOOTSTRAP_ENGINEERING_CONTEXT_PATH = join(BOOTSTRAP_SESSION_DIR, 'artifacts', 'engineering_context.json');
const BOOTSTRAP_DRAFT_CONFIG_PATH = join(BOOTSTRAP_SESSION_DIR, 'artifacts', 'bootstrap_draft_config.toml');
const DOTFILE_TEST_PATH = join(ROOT, 'public', `.codex-local-api-dotfile-deny-${process.pid}`);
const PREVIEW_DRAFT_CONFIG_TOML = 'name = "bootstrap_preview"\n[import]\nsource_step = "tests/fixtures/imports/simple_bracket.step"\n';
const bootstrapCalls = [];

function assertNoLeakedPathStrings(payload, blocked = []) {
  const serialized = JSON.stringify(payload);
  blocked.filter(Boolean).forEach((value) => {
    assert.equal(serialized.includes(String(value)), false, `Payload leaked path-like value: ${value}`);
  });
}

async function listen(server) {
  await new Promise((resolveListen) => server.listen(0, '127.0.0.1', resolveListen));
  const address = server.address();
  return typeof address === 'object' && address ? address.port : 0;
}

async function waitFor(assertion, { attempts = 10, delayMs = 50 } = {}) {
  let lastError;
  for (let attempt = 0; attempt < attempts; attempt += 1) {
    try {
      return await assertion();
    } catch (error) {
      lastError = error;
      if (attempt < attempts - 1) {
        await new Promise((resolveDelay) => setTimeout(resolveDelay, delayMs));
      }
    }
  }
  throw lastError;
}

function createFailingStudioModelService(message) {
  const fail = async () => {
    throw new Error(message);
  };
  return {
    validateConfigToml: fail,
    designFromPrompt: fail,
    buildPreview: fail,
    getPreviewModelPath: () => null,
    getPreviewPartPath: () => null,
    dispose: async () => {},
  };
}

function createQuietStudioDrawingService() {
  return {
    buildPreview: async () => ({ ok: true }),
    updateDimension: async () => ({ ok: true }),
    dispose: async () => {},
  };
}

function seedBootstrapTrackedReviewContext() {
  mkdirSync(join(BOOTSTRAP_SESSION_DIR, 'source'), { recursive: true });
  mkdirSync(join(BOOTSTRAP_SESSION_DIR, 'artifacts'), { recursive: true });
  writeFileSync(
    BOOTSTRAP_SOURCE_MODEL_PATH,
    readFileSync(join(ROOT, 'tests', 'fixtures', 'imports', 'simple_bracket.step'))
  );
  writeFileSync(BOOTSTRAP_DRAFT_CONFIG_PATH, PREVIEW_DRAFT_CONFIG_TOML);
  writeFileSync(BOOTSTRAP_ENGINEERING_CONTEXT_PATH, JSON.stringify({
    metadata: {
      created_at: '2026-04-03T00:00:00Z',
      warnings: [],
    },
    part: {
      name: 'bootstrap-preview-part',
    },
    geometry_source: {
      path: `output/imports/${BOOTSTRAP_SESSION_ID}/source/simple_bracket.step`,
      file_type: 'step',
      bootstrap: {
        draft_config_path: `output/imports/${BOOTSTRAP_SESSION_ID}/artifacts/bootstrap_draft_config.toml`,
        preview_source: 'import-bootstrap-preview',
      },
      import_diagnostics: {
        import_kind: 'part',
        body_count: 1,
        unit_assumption: {
          unit: 'mm',
          assumed: true,
          rationale: 'Fixture assumption.',
        },
      },
    },
    bootstrap: {
      draft_config_path: `output/imports/${BOOTSTRAP_SESSION_ID}/artifacts/bootstrap_draft_config.toml`,
      warnings: ['Fixture warning'],
    },
  }, null, 2));
}

const { server, jobStore } = createLocalApiServer({
  projectRoot: ROOT,
  jobsDir,
  bootstrapImportServiceFactory: () => async ({ model, bom, inspection, quality }) => {
    seedBootstrapTrackedReviewContext();
    bootstrapCalls.push({ model, bom, inspection, quality });
    return {
      ok: true,
      session_id: BOOTSTRAP_SESSION_ID,
      source: {
        model_path: `output/imports/${BOOTSTRAP_SESSION_ID}/source/simple_bracket.step`,
        bom_path: bom?.path || null,
        inspection_path: inspection?.path || null,
        quality_path: quality?.path || null,
      },
      bootstrap: {
        import_diagnostics: {
          source_model_path: model?.path || null,
          file_type: 'step',
          import_kind: 'part',
          body_count: 1,
          unit_assumption: {
            unit: 'mm',
            rationale: `Units recorded in ${PRIVATE_RESULT_PATH}`,
          },
          confidence: {
            level: 'medium',
            score: 0.61,
            rationale: 'Fixture confidence.',
          },
        },
          bootstrap_summary: {
            review_gate: {
              status: 'review_required',
              reason: 'human_confirmation_required',
              correction_required: true,
            },
            dimensions_mm: {
              x: 40,
              y: 20,
              z: 8,
          },
          feature_summary: {
            cylinder_count: 4,
            bolt_circle_count: 1,
            hotspot_count: 2,
          },
        },
        bootstrap_warnings: {
          warning_count: 1,
          warnings: ['Fixture warning'],
        },
        confidence_map: {
          import_bootstrap: {
            overall: {
              level: 'medium',
              score: 0.61,
              rationale: 'Fixture confidence.',
            },
          },
        },
        draft_config_toml: PREVIEW_DRAFT_CONFIG_TOML.replace(
          '"tests/fixtures/imports/simple_bracket.step"', JSON.stringify(model.path)
        ),
        geometry_intelligence: {},
      },
      tracked_review_seed: {
        context_path: `output/imports/${BOOTSTRAP_SESSION_ID}/artifacts/engineering_context.json`,
        model_path: `output/imports/${BOOTSTRAP_SESSION_ID}/source/simple_bracket.step`,
        quality_path: quality?.path || null,
      },
      artifacts: [
        {
          key: 'import_diagnostics',
          path: `output/imports/${BOOTSTRAP_SESSION_ID}/artifacts/import_diagnostics.json`,
          file_name: 'import_diagnostics.json',
        },
      ],
    };
  },
});

try {
  const port = await listen(server);
  const baseUrl = `http://127.0.0.1:${port}`;

  for (const [headers, code] of [
    [{ host: `studio.example.invalid:${port}` }, 'untrusted_host'],
    [{ host: '127.0.0.1:0' }, 'untrusted_host'],
    [{ origin: 'null' }, 'untrusted_origin'],
    [{ origin: `http://localhost:${port}` }, 'untrusted_origin'],
  ]) {
    const response = await new Promise((done, reject) => {
      get(`${baseUrl}/api`, { headers }, done).on('error', reject);
    });
    assert.equal(response.statusCode, 403, code);
    const payload = await json(response);
    assert.equal(validateLocalApiResponse('error', payload).ok, true);
    assert.equal(payload.error.code, code);
  }

  writeFileSync(DOTFILE_TEST_PATH, 'hidden static fixture\n', 'utf8');
  const dotfileResponse = await fetch(`${baseUrl}/${DOTFILE_TEST_PATH.split('/').at(-1)}`);
  assert.notEqual(dotfileResponse.status, 200);
  assert.equal((await dotfileResponse.text()).includes('hidden static fixture'), false);

  const htmlResponse = await fetch(baseUrl, {
    headers: {
      accept: 'text/html',
    },
    redirect: 'manual',
  });
  assert.equal(htmlResponse.status, 302);
  assert.equal(htmlResponse.headers.get('location'), '/studio/');

  const apiHtmlResponse = await fetch(`${baseUrl}/api`, {
    headers: {
      accept: 'text/html',
    },
  });
  assert.equal(apiHtmlResponse.status, 200);
  const html = await apiHtmlResponse.text();
  assert.match(html, /fcad Local API/);
  assert.match(html, /Studio is the preferred browser review console/);
  assert.match(html, /Open <code>\/<\/code> or <code>\/studio<\/code> for Studio/);
  assert.match(html, /GET \/health/);
  assert.match(html, /POST \/api\/studio\/model-preview/);
  assert.match(html, /POST \/api\/studio\/import-bootstrap/);
  assert.match(html, /POST \/api\/studio\/drawing-preview/);
  assert.match(html, /\/studio/);
  assert.match(html, /GET \/api/);
  assert.match(html, /fcad serve --legacy-viewer/);
  assert.match(html, /Need classic compatibility mode instead\?/);
  assert.match(html, /create\/draw\/inspect\/report work, source-path review-context handoff, and compare, readiness, stabilization, docs, and pack follow-up/i);
  assert.match(html, /POST \/jobs/);
  assert.match(html, /review-context/i);
  assert.match(html, /release_bundle\.zip|release bundle/i);
  assert.match(html, /&lt;project-root&gt;/);
  assert.doesNotMatch(html, new RegExp(ROOT.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')));

  const studioShellResponse = await fetch(`${baseUrl}/studio/`, {
    headers: {
      accept: 'text/html',
    },
  });
  assert.equal(studioShellResponse.status, 200);
  const studioShellHtml = await studioShellResponse.text();
  assert.match(studioShellHtml, /"#i18n-contract": "\/js\/shared\/i18n-contract\.js"/);

  const browserI18nResponse = await fetch(`${baseUrl}/js/i18n/index.js`);
  assert.equal(browserI18nResponse.status, 200);
  const browserI18nSource = await browserI18nResponse.text();
  assert.match(browserI18nSource, /#i18n-contract/);

  const sharedContractResponse = await fetch(`${baseUrl}/js/shared/i18n-contract.js`);
  assert.equal(sharedContractResponse.status, 200);
  const sharedContractSource = await sharedContractResponse.text();
  assert.match(sharedContractSource, /export const LOCALE_COOKIE_NAME = 'ui_locale'/);

  const studioEntrypointResponse = await fetch(`${baseUrl}/js/studio-shell.js`);
  assert.equal(studioEntrypointResponse.status, 200);
  assert.match(studioEntrypointResponse.headers.get('content-type') || '', /javascript/);

  const studioWorkspaceResponse = await fetch(`${baseUrl}/js/studio/workspaces.js`);
  assert.equal(studioWorkspaceResponse.status, 200);
  assert.match(studioWorkspaceResponse.headers.get('content-type') || '', /javascript/);

  const apiKoHtmlResponse = await fetch(`${baseUrl}/api`, {
    headers: {
      accept: 'text/html',
      cookie: 'ui_locale=ko',
    },
  });
  assert.equal(apiKoHtmlResponse.status, 200);
  const koHtml = await apiKoHtmlResponse.text();
  assert.match(koHtml, /fcad 로컬 API/);
  assert.match(koHtml, /언어/);
  assert.match(koHtml, /Studio가 기본 브라우저 검토 콘솔/);
  assert.match(koHtml, /브라우저에서는 <code>\/<\/code> 또는 <code>\/studio<\/code>로 Studio를 여세요/);

  const jsonResponse = await fetch(baseUrl, {
    headers: {
      accept: 'application/json',
    },
  });
  assert.equal(jsonResponse.status, 200);
  const payload = await jsonResponse.json();
  assert.equal(validateLocalApiResponse('landing', payload).ok, true);
  assert.equal(payload.ok, true);
  assert.equal(payload.mode, 'local_api');
  assert.equal(payload.project_root, '<project-root>');
  assert.equal(payload.endpoints.health, '/health');
  assert.equal(payload.endpoints.job, '/jobs/:id');
  assert.equal(payload.endpoints.cancel_job, '/jobs/:id/cancel');
  assert.equal(payload.endpoints.retry_job, '/jobs/:id/retry');
  assert.equal(payload.endpoints.artifact_open, '/artifacts/:jobId/:artifactId');
  assert.equal(payload.api_info.path, '/api');
  assert.equal(payload.studio.preferred_path, '/');
  assert.equal(payload.studio.path, '/studio');
  assert.equal(payload.viewer.command, 'fcad serve --legacy-viewer');
  assert.equal(payload.studio.preview_routes.model_preview, '/api/studio/model-preview');
  assert.equal(payload.studio.preview_routes.import_bootstrap, '/api/studio/import-bootstrap');
  assert.equal(payload.studio.preview_routes.drawing_dimensions, '/api/studio/drawing-previews/:id/dimensions');
  assert.equal(payload.studio.tracked_routes.submit, '/api/studio/jobs');
  assert.equal(payload.studio.tracked_routes.cancel, '/jobs/:id/cancel');
  assert.equal(payload.studio.tracked_routes.retry, '/jobs/:id/retry');
  assertNoLeakedPathStrings(payload, [ROOT, jobsDir, tmpRoot]);

  const invalidConfig = await fetch(`${baseUrl}/api/studio/validate-config`, {
    method: 'POST',
    headers: { 'content-type': 'application/json', origin: baseUrl },
    body: JSON.stringify({ config_toml: 'name = "draft"\nname = "duplicate"' }),
  });
  assert.equal(invalidConfig.status, 400);
  const invalidConfigPayload = await invalidConfig.json();
  assert.equal(validateLocalApiResponse('error', invalidConfigPayload).ok, true);
  assert.equal(invalidConfigPayload.error.code, 'invalid_config');
  assert.match(invalidConfigPayload.error.messages.join(' '), /TOML parse error/i);

  const healthResponse = await fetch(`${baseUrl}/health`, {
    headers: {
      accept: 'application/json',
    },
  });
  assert.equal(healthResponse.status, 200);
  const healthPayload = await healthResponse.json();
  assert.equal(validateLocalApiResponse('health', healthPayload).ok, true);
  assert.equal(healthPayload.jobs_dir, '<jobs-dir>');
  assert.equal(typeof healthPayload.runtime.available, 'boolean');
  assert.equal(typeof healthPayload.runtime.status, 'string');
  assert.equal(typeof healthPayload.runtime.source, 'string');
  assert.equal(typeof healthPayload.runtime.mode, 'string');
  assert.equal(typeof healthPayload.runtime.description, 'string');
  if (healthPayload.runtime.available) {
    assert.match(healthPayload.runtime.description, /<freecad-runtime>/);
  }
  assertNoLeakedPathStrings(healthPayload, [ROOT, jobsDir, tmpRoot, '/Applications/FreeCAD.app']);

  const bootstrapPreviewResponse = await fetch(`${baseUrl}/api/studio/import-bootstrap`, {
    method: 'POST',
    headers: {
      accept: 'application/json',
      'content-type': 'application/json',
    },
    body: JSON.stringify({
      model_path: 'tests/fixtures/imports/simple_bracket.step',
      quality_path: 'tests/fixtures/sample_quality.csv',
    }),
  });
  assert.equal(bootstrapPreviewResponse.status, 200);
  const bootstrapPreviewPayload = await bootstrapPreviewResponse.json();
  assert.equal(validateLocalApiResponse('studio_import_bootstrap', bootstrapPreviewPayload).ok, true);
  assert.equal(bootstrapPreviewPayload.ok, true);
  assert.equal(bootstrapCalls.length > 0, true);
  assert.equal(bootstrapCalls[0].model.path, join(ROOT, 'tests', 'fixtures', 'imports', 'simple_bracket.step'));
  assert.equal(bootstrapPreviewPayload.source.model_path, `output/imports/${BOOTSTRAP_SESSION_ID}/source/simple_bracket.step`);
  assert.equal(bootstrapPreviewPayload.bootstrap.import_diagnostics.source_model_path, 'tests/fixtures/imports/simple_bracket.step');
  assert.equal(bootstrapPreviewPayload.bootstrap.import_diagnostics.unit_assumption.rationale, 'Units recorded in private-report.json');
  assert.equal(bootstrapPreviewPayload.bootstrap.bootstrap_summary.review_gate.correction_required, true);
  assert.equal(bootstrapPreviewPayload.bootstrap.draft_config_toml, PREVIEW_DRAFT_CONFIG_TOML);
  assert.equal(bootstrapPreviewPayload.tracked_review_seed.context_path, `output/imports/${BOOTSTRAP_SESSION_ID}/artifacts/engineering_context.json`);

  const forwardedBootstrapOptions = buildImportBootstrapOptions(bootstrapPreviewPayload, {});
  assert.equal(forwardedBootstrapOptions.bootstrap.draft_config_toml, PREVIEW_DRAFT_CONFIG_TOML);

  const importReviewJobResponse = await fetch(`${baseUrl}/api/studio/jobs`, {
    method: 'POST',
    headers: {
      accept: 'application/json',
      'content-type': 'application/json',
    },
    body: JSON.stringify({
      type: 'review-context',
      context_path: bootstrapPreviewPayload.tracked_review_seed.context_path,
      model_path: bootstrapPreviewPayload.tracked_review_seed.model_path,
      quality_path: 'tests/fixtures/sample_quality.csv',
      options: forwardedBootstrapOptions,
    }),
  });
  assert.equal(importReviewJobResponse.status, 202);
  const importReviewJobPayload = await importReviewJobResponse.json();
  assert.equal(importReviewJobPayload.ok, true);
  assert.equal(importReviewJobPayload.job.type, 'review-context');
  assert.deepEqual(importReviewJobPayload.job.request.options.bootstrap.import_diagnostics, {
    source_model_path: 'tests/fixtures/imports/simple_bracket.step',
    file_type: 'step',
    import_kind: 'part',
    body_count: 1,
    unit_assumption: {
      unit: 'mm',
      rationale: 'Units recorded in private-report.json',
    },
    confidence: {
      level: 'medium',
      score: 0.61,
      rationale: 'Fixture confidence.',
    },
  });
  assert.equal(importReviewJobPayload.job.request.options.bootstrap.bootstrap_summary.review_gate.status, 'review_required');
  assert.equal(importReviewJobPayload.job.request.options.bootstrap.draft_config_toml, PREVIEW_DRAFT_CONFIG_TOML);

  const completedImportReviewPayload = await waitFor(async () => {
    const statusResponse = await fetch(`${baseUrl}/jobs/${importReviewJobPayload.job.id}`, {
      headers: {
        accept: 'application/json',
      },
    });
    assert.equal(statusResponse.status, 200);
    const statusPayload = await statusResponse.json();
    assert.equal(statusPayload.job.status, 'succeeded');
    return statusPayload;
  }, { attempts: 80, delayMs: 100 });
  assert.equal(completedImportReviewPayload.job.status, 'succeeded');

  const importReviewArtifactsResponse = await fetch(`${baseUrl}/jobs/${importReviewJobPayload.job.id}/artifacts`, {
    headers: {
      accept: 'application/json',
    },
  });
  assert.equal(importReviewArtifactsResponse.status, 200);
  const importReviewArtifactsPayload = await importReviewArtifactsResponse.json();
  const bootstrapDraftArtifact = importReviewArtifactsPayload.artifacts.find((artifact) => artifact.type === 'config.bootstrap-draft');
  assert.ok(bootstrapDraftArtifact);
  const engineeringContextArtifact = importReviewArtifactsPayload.artifacts.find((artifact) => artifact.type === 'engineering_context.json');
  assert.ok(engineeringContextArtifact);

  const bootstrapDraftContentResponse = await fetch(`${baseUrl}${bootstrapDraftArtifact.links.api}`, {
    headers: {
      accept: 'application/toml',
    },
  });
  assert.equal(bootstrapDraftContentResponse.status, 200);
  assert.equal(await bootstrapDraftContentResponse.text(), bootstrapPreviewPayload.bootstrap.draft_config_toml);

  const engineeringContextResponse = await fetch(`${baseUrl}${engineeringContextArtifact.links.api}`, {
    headers: {
      accept: 'application/json',
    },
  });
  assert.equal(engineeringContextResponse.status, 200);
  const trackedEngineeringContext = await engineeringContextResponse.json();
  assert.deepEqual(trackedEngineeringContext.geometry_source.bootstrap, {
    draft_config_path: `output/imports/${BOOTSTRAP_SESSION_ID}/artifacts/bootstrap_draft_config.toml`,
    preview_source: 'import-bootstrap-preview',
    draft_config_available: true,
  });

  const apiJsonResponse = await fetch(`${baseUrl}/api`, {
    headers: {
      accept: 'application/json',
    },
  });
  assert.equal(apiJsonResponse.status, 200);
  const apiPayload = await apiJsonResponse.json();
  assert.equal(apiPayload.ok, true);
  assert.equal(apiPayload.mode, 'local_api');

  const jobsIndexResponse = await fetch(`${baseUrl}/jobs`, {
    headers: {
      accept: 'application/json',
    },
  });
  assert.equal(jobsIndexResponse.status, 200);
  const jobsIndexPayload = await jobsIndexResponse.json();
  assert.equal(jobsIndexPayload.ok, true);
  assert.equal(Array.isArray(jobsIndexPayload.jobs), true);
  assertNoLeakedPathStrings(jobsIndexPayload, [jobsDir, tmpRoot]);

  const oversizedJobId = `missing-${'x'.repeat(4096)}`;
  const oversizedJobResponse = await fetch(`${baseUrl}/jobs/${encodeURIComponent(oversizedJobId)}`, {
    headers: {
      accept: 'application/json',
    },
  });
  assert.equal(oversizedJobResponse.status, 404);
  const oversizedJobPayload = await oversizedJobResponse.json();
  assert.equal(oversizedJobPayload.ok, false);
  assert.equal(oversizedJobPayload.error.code, 'job_not_found');
  assert.equal(JSON.stringify(oversizedJobPayload).includes(oversizedJobId), false);
  assert.equal(JSON.stringify(oversizedJobPayload).length < 1000, true);

  const missingArtifactRefResponse = await fetch(`${baseUrl}/api/studio/jobs`, {
    method: 'POST',
    headers: {
      accept: 'application/json',
      'content-type': 'application/json',
    },
    body: JSON.stringify({
      type: 'inspect',
      artifact_ref: {
        job_id: 'missing-job',
        artifact_id: 'missing-artifact',
      },
    }),
  });
  assert.equal(missingArtifactRefResponse.status, 400);
  const missingArtifactRefPayload = await missingArtifactRefResponse.json();
  assert.equal(missingArtifactRefPayload.ok, false);
  assert.equal(missingArtifactRefPayload.error.code, 'invalid_request');
  assert.match(missingArtifactRefPayload.error.messages.join('\n'), /missing tracked job or artifact/i);
  assertNoLeakedPathStrings(missingArtifactRefPayload, [ROOT, jobsDir, tmpRoot]);

  const oversizedArtifactRefResponse = await fetch(`${baseUrl}/api/studio/jobs`, {
    method: 'POST',
    headers: {
      accept: 'application/json',
      'content-type': 'application/json',
    },
    body: JSON.stringify({
      type: 'inspect',
      artifact_ref: {
        job_id: `job-${'a'.repeat(5000)}`,
        artifact_id: 'model-step',
      },
    }),
  });
  assert.equal(oversizedArtifactRefResponse.status, 400);
  const oversizedArtifactRefPayload = await oversizedArtifactRefResponse.json();
  assert.equal(oversizedArtifactRefPayload.ok, false);
  assert.equal(oversizedArtifactRefPayload.error.code, 'invalid_request');
  assert.match(oversizedArtifactRefPayload.error.messages.join('\n'), /safe tracked id/i);
  assertNoLeakedPathStrings(oversizedArtifactRefPayload, [ROOT, jobsDir, tmpRoot]);
  assert.equal(JSON.stringify(oversizedArtifactRefPayload).length < 1000, true);

  const aboveDefaultLimitLength = (5 * 1024 * 1024) + 1000;
  const largeImportBootstrapResponse = await fetch(`${baseUrl}/api/studio/import-bootstrap`, {
    method: 'POST',
    headers: {
      accept: 'application/json',
      'content-type': 'application/json',
    },
    body: JSON.stringify({
      model_upload: {
        name: 'large-import.step',
        content_base64: 'A'.repeat(aboveDefaultLimitLength),
      },
    }),
  });
  assert.equal(largeImportBootstrapResponse.status, 200);
  const largeImportBootstrapPayload = await largeImportBootstrapResponse.json();
  assert.equal(largeImportBootstrapPayload.ok, true);
  const largeImportBootstrapCall = bootstrapCalls.at(-1);
  assert.equal(largeImportBootstrapCall.model.name, 'large-import.step');
  assert.equal(largeImportBootstrapCall.model.content_base64.length, aboveDefaultLimitLength);
  bootstrapCalls.pop();

  const guardedProjectRoot = join(tmpRoot, 'bootstrap-guard-project');
  const guardedExternalRoot = join(tmpRoot, 'bootstrap-guard-external');
  const guardedInputDir = join(guardedProjectRoot, 'inputs');
  const guardedModelPath = join(guardedInputDir, 'valid.step');
  const guardedExternalModelPath = join(guardedExternalRoot, 'outside.step');
  const guardedEscapedModelPath = join(guardedInputDir, 'escaped.step');
  const guardedLinkedModelPath = join(guardedInputDir, 'linked.step');
  mkdirSync(guardedInputDir, { recursive: true });
  mkdirSync(guardedExternalRoot, { recursive: true });
  writeFileSync(guardedModelPath, 'guarded STEP fixture\n');
  writeFileSync(guardedExternalModelPath, 'outside STEP fixture\n');
  symlinkSync(guardedExternalModelPath, guardedEscapedModelPath);
  symlinkSync(guardedModelPath, guardedLinkedModelPath);

  let guardedAnalyzeCalls = 0;
  let guardedRuntimeCalls = 0;
  const guardedBootstrapImportService = createBootstrapImportService({
    analyzeModelFn: async () => {
      guardedAnalyzeCalls += 1;
      return {};
    },
    runPythonJsonScriptFn: async () => {
      guardedRuntimeCalls += 1;
      throw new Error('Rejected HTTP import reached runtime analysis.');
    },
  });
  const { server: guardedImportServer } = createLocalApiServer({
    projectRoot: guardedProjectRoot,
    jobsDir: join(tmpRoot, 'bootstrap-guard-jobs'),
    studioModelServiceFactory: () => createFailingStudioModelService('Guarded model service should not run.'),
    studioDrawingServiceFactory: () => createQuietStudioDrawingService(),
    bootstrapImportServiceFactory: () => guardedBootstrapImportService,
  });
  try {
    const guardedImportPort = await listen(guardedImportServer);
    const guardedImportBaseUrl = `http://127.0.0.1:${guardedImportPort}`;

    const traversalImportResponse = await fetch(`${guardedImportBaseUrl}/api/studio/import-bootstrap`, {
      method: 'POST',
      headers: {
        accept: 'application/json',
        'content-type': 'application/json',
      },
      body: JSON.stringify({
        model_path: '../bootstrap-guard-external/outside.step',
      }),
    });
    assert.equal(traversalImportResponse.status, 400);
    const traversalImportPayload = await traversalImportResponse.json();
    assert.equal(traversalImportPayload.ok, false);
    assert.equal(traversalImportPayload.error.code, 'import_bootstrap_failed');
    assert.match(traversalImportPayload.error.messages.join('\n'), /must stay inside the project root/i);
    assertNoLeakedPathStrings(traversalImportPayload, [guardedProjectRoot, guardedExternalModelPath, tmpRoot]);
    assert.equal(JSON.stringify(traversalImportPayload).length < 1000, true);

    const symlinkImportResponse = await fetch(`${guardedImportBaseUrl}/api/studio/import-bootstrap`, {
      method: 'POST',
      headers: {
        accept: 'application/json',
        'content-type': 'application/json',
      },
      body: JSON.stringify({
        model_path: 'inputs/escaped.step',
      }),
    });
    assert.equal(symlinkImportResponse.status, 400);
    const symlinkImportPayload = await symlinkImportResponse.json();
    assert.equal(symlinkImportPayload.ok, false);
    assert.equal(symlinkImportPayload.error.code, 'import_bootstrap_failed');
    assert.match(symlinkImportPayload.error.messages.join('\n'), /must not use symbolic links/i);
    assertNoLeakedPathStrings(symlinkImportPayload, [guardedProjectRoot, guardedExternalModelPath, tmpRoot]);
    assert.equal(JSON.stringify(symlinkImportPayload).length < 1000, true);

    const linkedImportResponse = await fetch(`${guardedImportBaseUrl}/api/studio/import-bootstrap`, {
      method: 'POST',
      headers: {
        accept: 'application/json',
        'content-type': 'application/json',
      },
      body: JSON.stringify({
        model_path: 'inputs/linked.step',
      }),
    });
    assert.equal(linkedImportResponse.status, 400);
    const linkedImportPayload = await linkedImportResponse.json();
    assert.equal(linkedImportPayload.ok, false);
    assert.equal(linkedImportPayload.error.code, 'import_bootstrap_failed');
    assert.match(linkedImportPayload.error.messages.join('\n'), /must not use symbolic links/i);
    assertNoLeakedPathStrings(linkedImportPayload, [guardedProjectRoot, guardedModelPath, tmpRoot]);
    assert.equal(JSON.stringify(linkedImportPayload).length < 1000, true);

    const wrongContentTypeResponse = await fetch(`${guardedImportBaseUrl}/api/studio/import-bootstrap`, {
      method: 'POST',
      headers: {
        accept: 'application/json',
        'content-type': 'text/plain',
      },
      body: JSON.stringify({
        model_path: 'inputs/valid.step',
      }),
    });
    assert.equal(wrongContentTypeResponse.status, 400);
    const wrongContentTypePayload = await wrongContentTypeResponse.json();
    assert.equal(wrongContentTypePayload.ok, false);
    assert.equal(wrongContentTypePayload.error.code, 'import_bootstrap_failed');
    assert.match(wrongContentTypePayload.error.messages.join('\n'), /required uploaded file is missing/i);
    assertNoLeakedPathStrings(wrongContentTypePayload, [guardedProjectRoot, guardedModelPath, tmpRoot]);
    assert.equal(JSON.stringify(wrongContentTypePayload).length < 1000, true);

    const guardedImportsDir = join(guardedProjectRoot, 'output', 'imports');
    let storageFailureResponse;
    chmodSync(guardedImportsDir, 0o500);
    try {
      storageFailureResponse = await fetch(`${guardedImportBaseUrl}/api/studio/import-bootstrap`, {
        method: 'POST',
        headers: {
          accept: 'application/json',
          'content-type': 'application/json',
        },
        body: JSON.stringify({
          model_upload: {
            name: 'storage-failure.step',
            content_base64: Buffer.from('storage failure fixture\n').toString('base64'),
          },
        }),
      });
    } finally {
      chmodSync(guardedImportsDir, 0o700);
    }
    assert.equal(storageFailureResponse.status, 500);
    const storageFailurePayload = await storageFailureResponse.json();
    assert.equal(storageFailurePayload.ok, false);
    assert.equal(storageFailurePayload.error.code, 'import_bootstrap_failed');
    assert.match(storageFailurePayload.error.messages.join('\n'), /directory is unavailable|storage failed/i);
    assertNoLeakedPathStrings(storageFailurePayload, [guardedProjectRoot, guardedImportsDir, tmpRoot]);
    assert.equal(JSON.stringify(storageFailurePayload).length < 1000, true);

    let oversizedRouteContent = Buffer.alloc(MAX_BOOTSTRAP_UPLOAD_BYTES + 1).toString('base64');
    const oversizedRouteResponse = await fetch(`${guardedImportBaseUrl}/api/studio/import-bootstrap`, {
      method: 'POST',
      headers: {
        accept: 'application/json',
        'content-type': 'application/json',
      },
      body: JSON.stringify({
        model_upload: {
          name: `github_pat_routeSECRET123-${'x'.repeat(4096)}.step`,
          content_base64: oversizedRouteContent,
        },
      }),
    });
    oversizedRouteContent = null;
    assert.equal(oversizedRouteResponse.status, 413);
    const oversizedRoutePayload = await oversizedRouteResponse.json();
    assert.equal(oversizedRoutePayload.ok, false);
    assert.equal(oversizedRoutePayload.error.code, 'import_bootstrap_failed');
    assert.match(oversizedRoutePayload.error.messages.join('\n'), /32 MiB/i);
    assertNoLeakedPathStrings(oversizedRoutePayload, [guardedProjectRoot, guardedExternalModelPath, tmpRoot, 'github_pat_routeSECRET123']);
    assert.equal(JSON.stringify(oversizedRoutePayload).includes('x'.repeat(100)), false);
    assert.equal(JSON.stringify(oversizedRoutePayload).length < 1000, true);

    assert.equal(guardedAnalyzeCalls, 0);
    assert.equal(guardedRuntimeCalls, 0);
  } finally {
    await new Promise((resolveClose) => guardedImportServer.close(resolveClose));
  }

  const oversizedJsonResponse = await fetch(`${baseUrl}/api/studio/design`, {
    method: 'POST',
    headers: {
      accept: 'application/json',
      'content-type': 'application/json',
    },
    body: JSON.stringify({
      description: 'x'.repeat((5 * 1024 * 1024) + 1000),
    }),
  });
  assert.equal(oversizedJsonResponse.status, 413);
  const oversizedJsonPayload = await oversizedJsonResponse.json();
  assert.equal(oversizedJsonPayload.ok, false);
  assert.equal(oversizedJsonPayload.error.code, 'request_too_large');

  const secretRouteError = `Studio preview failed at ${PRIVATE_RESULT_PATH} with Authorization: Bearer github_pat_routeSECRET123 and callback http://[fd00::1]/debug?token=gho_routeSECRET123&secret=raw plus C:\\private\\studio\\support.step`;
  const { server: failingStudioServer } = createLocalApiServer({
    projectRoot: ROOT,
    jobsDir: join(tmpRoot, 'failing-studio-route-jobs'),
    studioModelServiceFactory: () => createFailingStudioModelService(secretRouteError),
    studioDrawingServiceFactory: () => createQuietStudioDrawingService(),
  });
  try {
    const failingStudioPort = await listen(failingStudioServer);
    const failingStudioBaseUrl = `http://127.0.0.1:${failingStudioPort}`;
    const failingPreviewResponse = await fetch(`${failingStudioBaseUrl}/api/studio/model-preview`, {
      method: 'POST',
      headers: {
        accept: 'application/json',
        'content-type': 'application/json',
      },
      body: JSON.stringify({
        config_toml: 'name = "redaction_test"\n',
      }),
    });
    assert.equal(failingPreviewResponse.status, 500);
    const failingPreviewPayload = await failingPreviewResponse.json();
    assert.equal(failingPreviewPayload.ok, false);
    assert.equal(failingPreviewPayload.error.code, 'model_preview_failed');
    assertNoLeakedPathStrings(failingPreviewPayload, [
      PRIVATE_RESULT_PATH,
      ROOT,
      'C:\\private\\studio',
      'fd00::1',
      'github_pat_routeSECRET123',
      'gho_routeSECRET123',
    ]);
    const failingPreviewText = JSON.stringify(failingPreviewPayload);
    assert.equal(/authorization\s*[:=]/i.test(failingPreviewText), false);
    assert.equal(/secret\s*=/i.test(failingPreviewText), false);
    assert.match(failingPreviewText, /private-report\.json/);
    assert.match(failingPreviewText, /\[redacted-url\]/);
  } finally {
    await new Promise((resolveClose) => failingStudioServer.close(resolveClose));
  }

  const redactionSourceJob = await jobStore.createJob({
    type: 'report',
    config_path: PRIVATE_CONFIG_PATH,
    options: {
      studio: {
        source: 'artifact-reference',
        source_job_id: 'job-upstream',
        source_artifact_id: 'effective-config',
        source_artifact_type: 'config.effective',
        source_label: 'Effective config copy',
        source_artifact_path: PRIVATE_RESULT_PATH,
      },
      export_path: PRIVATE_RESULT_PATH,
    },
  });
  const redactionArtifactPath = await jobStore.writeJobFile(redactionSourceJob.id, 'artifacts/private-report.json', '{"ok":true}\n');
  const redactionManifest = await buildArtifactManifest({
    projectRoot: ROOT,
    interface: 'api',
    command: 'report',
    jobType: 'report',
    status: 'succeeded',
    requestId: redactionSourceJob.id,
    configPath: PRIVATE_CONFIG_PATH,
    artifacts: [
      {
        id: 'report-json',
        type: 'report.sample',
        path: redactionArtifactPath,
        label: 'Private report',
        scope: 'user-facing',
        stability: 'stable',
      },
    ],
    warnings: [
      `Private report was generated at ${PRIVATE_RESULT_PATH}`,
      `Windows support file was generated at C:\\private\\report\\support.md`,
    ],
    timestamps: {
      created_at: redactionSourceJob.created_at,
      finished_at: new Date().toISOString(),
    },
  });
  await jobStore.completeJob(
    redactionSourceJob.id,
    {
      report_path: PRIVATE_RESULT_PATH,
      nested: {
        support_file: 'C:\\private\\report\\support.md',
      },
    },
    {
      report_json: PRIVATE_RESULT_PATH,
      report_files: [PRIVATE_RESULT_PATH, 'C:\\private\\report\\support.md'],
    },
    {},
    redactionManifest
  );

  const redactedJobResponse = await fetch(`${baseUrl}/jobs/${redactionSourceJob.id}`, {
    headers: {
      accept: 'application/json',
    },
  });
  assert.equal(redactedJobResponse.status, 200);
  const redactedJobPayload = await redactedJobResponse.json();
  assert.equal(redactedJobPayload.ok, true);
  assert.equal('config_path' in redactedJobPayload.job.request, false);
  assert.deepEqual(redactedJobPayload.job.request.artifact_ref, {
    job_id: 'job-upstream',
    artifact_id: 'effective-config',
  });
  assert.equal(redactedJobPayload.job.request.options.export_path, 'private-report.json');
  assert.equal('source_artifact_path' in redactedJobPayload.job.request.options.studio, false);
  assert.equal(redactedJobPayload.job.result.report_path, 'private-report.json');
  assert.equal(redactedJobPayload.job.result.nested.support_file, 'support.md');
  assert.equal(redactedJobPayload.job.artifacts.report_json, 'private-report.json');
  assert.deepEqual(redactedJobPayload.job.artifacts.report_files, ['private-report.json', 'support.md']);
  assert.equal(redactedJobPayload.job.manifest.config_path, 'private-source-config.toml');
  assert.equal(redactedJobPayload.job.manifest.artifacts[0].path, 'private-report.json');
  assert.equal(redactedJobPayload.job.manifest.warnings[0].includes(PRIVATE_RESULT_PATH), false);
  assert.equal(redactedJobPayload.job.manifest.warnings[0].includes('private-report.json'), true);
  assert.equal(redactedJobPayload.job.manifest.warnings[1].includes('C:\\private\\report'), false);
  assert.equal(redactedJobPayload.job.manifest.warnings[1].includes('support.md'), true);
  assert.equal('root' in redactedJobPayload.job.storage, false);
  assert.equal('path' in redactedJobPayload.job.storage.files.job, false);
  assertNoLeakedPathStrings(redactedJobPayload, [PRIVATE_CONFIG_PATH, PRIVATE_RESULT_PATH, redactionArtifactPath, jobsDir, tmpRoot]);
  assert.equal(JSON.stringify(redactedJobPayload).includes('C:\\\\private\\\\report'), false);

  const queuedSmokeJob = await jobStore.createJob({
    type: 'create',
    config: {
      name: 'queued_smoke_job',
      shapes: [{ id: 'body', type: 'box', length: 10, width: 10, height: 10 }],
      export: { formats: ['step'], directory: 'output' },
    },
  });
  const queuedStatusResponse = await fetch(`${baseUrl}/jobs/${queuedSmokeJob.id}`, {
    headers: {
      accept: 'application/json',
    },
  });
  assert.equal(queuedStatusResponse.status, 200);
  const queuedStatusPayload = await queuedStatusResponse.json();
  assert.equal(queuedStatusPayload.ok, true);
  assert.equal(queuedStatusPayload.job.id, queuedSmokeJob.id);
  assert.equal(queuedStatusPayload.job.status, 'queued');
  assert.equal(queuedStatusPayload.job.capabilities.cancellation_supported, true);
  assert.equal(queuedStatusPayload.job.capabilities.retry_supported, false);

  const queuedCancelResponse = await fetch(`${baseUrl}/jobs/${queuedSmokeJob.id}/cancel`, {
    method: 'POST',
    headers: {
      accept: 'application/json',
    },
  });
  assert.equal(queuedCancelResponse.status, 200);
  const queuedCancelPayload = await queuedCancelResponse.json();
  assert.equal(queuedCancelPayload.ok, true);
  assert.equal(queuedCancelPayload.action.type, 'cancel');
  assert.equal(queuedCancelPayload.job.status, 'cancelled');

  const failedRetrySource = await jobStore.createJob({
    type: 'report',
    config: {
      name: 'retry_smoke_job',
      shapes: [{ id: 'body', type: 'box', length: 12, width: 10, height: 8 }],
      export: { formats: ['step'], directory: 'output' },
    },
  });
  await jobStore.failJob(failedRetrySource.id, new Error('synthetic retry smoke failure'));

  const failedRetryResponse = await fetch(`${baseUrl}/jobs/${failedRetrySource.id}/retry`, {
    method: 'POST',
    headers: {
      accept: 'application/json',
    },
  });
  assert.equal(failedRetryResponse.status, 202);
  const failedRetryPayload = await failedRetryResponse.json();
  assert.equal(failedRetryPayload.ok, true);
  assert.equal(failedRetryPayload.action.type, 'retry');
  assert.equal(failedRetryPayload.action.source_job_id, failedRetrySource.id);
  assert.equal(failedRetryPayload.job.retried_from_job_id, failedRetrySource.id);
  assert.equal(failedRetryPayload.job.status, 'queued');

  const studioResponse = await fetch(`${baseUrl}/studio`);
  assert.equal(studioResponse.status, 200);
  const studioHtml = await studioResponse.text();
  assert.match(studioHtml, /FreeCAD Automation Studio/);
  assert.match(studioHtml, /workspace-nav/);

  const studioCssResponse = await fetch(`${baseUrl}/css/studio.css`);
  assert.equal(studioCssResponse.status, 200);
  const studioCss = await studioCssResponse.text();
  assert.match(studioCss, /--canvas-0/);
  assert.match(studioCss, /\.action-grid/);

  const examplesResponse = await fetch(`${baseUrl}/api/examples`, {
    headers: {
      accept: 'application/json',
    },
  });
  assert.equal(examplesResponse.status, 200);
  const examplesPayload = await examplesResponse.json();
  assert.equal(validateLocalApiResponse('examples', examplesPayload).ok, true);
  assert.equal(examplesPayload.ok, true);
  const examples = examplesPayload.examples;
  assert.equal(Array.isArray(examples), true);
  assert.equal(examples.length > 0, true);
  assert.deepEqual(Object.keys(examples[0]).sort(), ['content', 'id', 'name']);
  assert.equal(typeof examples[0].id, 'string');
  assert.equal(typeof examples[0].name, 'string');
  assert.equal(typeof examples[0].content, 'string');
  assert.equal('path' in examples[0], false);
  assertNoLeakedPathStrings(examples, [join(ROOT, 'configs', 'examples')]);

  const profilesResponse = await fetch(`${baseUrl}/api/config/profiles`, {
    headers: {
      accept: 'application/json',
    },
  });
  assert.equal(profilesResponse.status, 200);
  const profilesPayload = await profilesResponse.json();
  assert.equal(validateLocalApiResponse('config_profiles', profilesPayload).ok, true);
  assert.equal(profilesPayload.ok, true);
  assert.equal(Array.isArray(profilesPayload.profiles), true);
  assert.equal(profilesPayload.profiles.length > 0, true);
  assert.equal(typeof profilesPayload.profiles[0].name, 'string');

  const validateResponse = await fetch(`${baseUrl}/api/studio/validate-config`, {
    method: 'POST',
    headers: {
      accept: 'application/json',
      'content-type': 'application/json',
      origin: baseUrl,
    },
    body: JSON.stringify({
      config_toml: readFileSync(join(ROOT, 'configs', 'examples', 'ks_bracket.toml'), 'utf8'),
    }),
  });
  assert.equal(validateResponse.status, 200);
  const validationPayload = await validateResponse.json();
  assert.equal(validateLocalApiResponse('studio_validate_config', validationPayload).ok, true);
  assert.equal(validationPayload.ok, true);
  assert.equal(validationPayload.overview.mode, 'part');
  assert.equal(typeof validationPayload.overview.shape_count, 'number');
  assert.equal(Array.isArray(validationPayload.validation.warnings), true);

  const studioJobResponse = await fetch(`${baseUrl}/api/studio/jobs`, {
    method: 'POST',
    headers: {
      accept: 'application/json',
      'content-type': 'application/json',
    },
    body: JSON.stringify({
      type: 'draw',
      config_toml: readFileSync(join(ROOT, 'configs', 'examples', 'ks_bracket.toml'), 'utf8'),
      drawing_settings: {
        views: ['front', 'iso'],
        scale: '1:2',
      },
      options: {
        qa: true,
      },
    }),
  });
  assert.equal(studioJobResponse.status, 202);
  const studioJobPayload = await studioJobResponse.json();
  assert.equal(studioJobPayload.ok, true);
  assert.equal(validateLocalApiResponse('job', studioJobPayload).ok, true);
  assert.equal(studioJobPayload.job.type, 'draw');
  assert.equal(studioJobPayload.job.retried_from_job_id, null);
  assert.equal(studioJobPayload.job.capabilities.cancellation_supported, true);
  assert.equal(studioJobPayload.job.capabilities.retry_supported, false);
  assert.match(studioJobPayload.job.links.cancel, new RegExp(`/jobs/${studioJobPayload.job.id}/cancel$`));
  assert.match(studioJobPayload.job.links.retry, new RegExp(`/jobs/${studioJobPayload.job.id}/retry$`));
  assert.deepEqual(studioJobPayload.job.request.config.drawing.views, ['front', 'iso']);
  assert.equal(studioJobPayload.job.request.config.drawing.scale, '1:2');
  assert.equal(studioJobPayload.job.request.options.qa, true);
  assert.equal('root' in studioJobPayload.job.storage, false);
  assert.equal('path' in studioJobPayload.job.storage.files.request, false);
  assertNoLeakedPathStrings(studioJobPayload, [jobsDir, tmpRoot, ROOT]);

  await waitFor(async () => {
    const jobsResponse = await fetch(`${baseUrl}/jobs?limit=5`, {
      headers: {
        accept: 'application/json',
      },
    });
    assert.equal(jobsResponse.status, 200);
    const jobsPayload = await jobsResponse.json();
    assert.equal(jobsPayload.ok, true);
    assert.equal(jobsPayload.jobs.length >= 1, true);
    assert.equal(jobsPayload.jobs[0].id, studioJobPayload.job.id);
    assert.equal('root' in jobsPayload.jobs[0].storage, false);
    assert.equal('path' in jobsPayload.jobs[0].storage.files.job, false);
    const redactedRecentJob = jobsPayload.jobs.find((job) => job.id === redactionSourceJob.id);
    assert.equal(Boolean(redactedRecentJob), true);
    assert.equal('config_path' in redactedRecentJob.request, false);
    assert.equal(redactedRecentJob.request.options.export_path, 'private-report.json');
    assert.equal(redactedRecentJob.result.report_path, 'private-report.json');
    assert.equal(redactedRecentJob.manifest.config_path, 'private-source-config.toml');
    assertNoLeakedPathStrings(jobsPayload, [jobsDir, tmpRoot]);
    assert.equal(JSON.stringify(jobsPayload).includes(PRIVATE_CONFIG_PATH), false);
    assert.equal(JSON.stringify(jobsPayload).includes(PRIVATE_RESULT_PATH), false);
  });

  const job = await jobStore.createJob({
    type: 'report',
    config: {
      name: 'artifact_route_test',
      shapes: [{ id: 'body', type: 'box', length: 10, width: 10, height: 10 }],
      export: { formats: ['step'], directory: 'output' },
    },
  });
  const artifactPath = await jobStore.writeJobFile(job.id, 'artifacts/studio-note.json', '{"ok":true}\n');
  const manifest = await buildArtifactManifest({
    projectRoot: ROOT,
    interface: 'api',
    command: 'report',
    jobType: 'report',
    status: 'succeeded',
    requestId: job.id,
    artifacts: [
      {
        type: 'report.sample',
        path: artifactPath,
        label: 'Studio note',
        scope: 'user-facing',
        stability: 'stable',
      },
    ],
    timestamps: {
      created_at: job.created_at,
      finished_at: new Date().toISOString(),
    },
  });
  await jobStore.completeJob(job.id, { success: true }, { sample: artifactPath }, {}, manifest);

  const artifactListResponse = await fetch(`${baseUrl}/jobs/${job.id}/artifacts`);
  assert.equal(artifactListResponse.status, 200);
  const artifactListPayload = await artifactListResponse.json();
  assert.equal(artifactListPayload.artifacts.length, 1);
  assert.equal(artifactListPayload.artifacts[0].file_name, 'studio-note.json');
  assert.equal(artifactListPayload.artifacts[0].extension, '.json');
  assert.equal(artifactListPayload.artifacts[0].content_type, 'application/json; charset=utf-8');
  assert.equal(artifactListPayload.artifacts[0].capabilities.can_open, true);
  assert.equal(artifactListPayload.artifacts[0].capabilities.can_download, true);
  assert.equal('path' in artifactListPayload.artifacts[0], false);
  assert.equal('root' in artifactListPayload.storage, false);
  assert.equal('path' in artifactListPayload.storage.files.job, false);
  assert.match(artifactListPayload.artifacts[0].links.open, new RegExp(`/artifacts/${job.id}/.+`));
  assert.match(artifactListPayload.artifacts[0].links.download, new RegExp(`/artifacts/${job.id}/.+/download$`));
  assert.match(artifactListPayload.artifacts[0].links.api, new RegExp(`/jobs/${job.id}/artifacts/.+/content$`));
  assertNoLeakedPathStrings(artifactListPayload, [artifactPath, jobsDir, tmpRoot]);

  const redactedArtifactsResponse = await fetch(`${baseUrl}/jobs/${redactionSourceJob.id}/artifacts`);
  assert.equal(redactedArtifactsResponse.status, 200);
  const redactedArtifactsPayload = await redactedArtifactsResponse.json();
  assert.equal(redactedArtifactsPayload.ok, true);
  assert.equal(redactedArtifactsPayload.manifest.config_path, 'private-source-config.toml');
  assert.equal(redactedArtifactsPayload.manifest.artifacts[0].path, 'private-report.json');
  assert.equal(redactedArtifactsPayload.artifacts[0].file_name, 'private-report.json');
  assert.equal('path' in redactedArtifactsPayload.artifacts[0], false);
  assert.equal('root' in redactedArtifactsPayload.storage, false);
  assert.equal('path' in redactedArtifactsPayload.storage.files.manifest, false);
  assertNoLeakedPathStrings(redactedArtifactsPayload, [PRIVATE_CONFIG_PATH, PRIVATE_RESULT_PATH, redactionArtifactPath, jobsDir, tmpRoot]);
  assert.equal(JSON.stringify(redactedArtifactsPayload).includes('C:\\\\private\\\\report'), false);

  const artifactOpenResponse = await fetch(`${baseUrl}${artifactListPayload.artifacts[0].links.open}`);
  assert.equal(artifactOpenResponse.status, 200);
  assert.match(artifactOpenResponse.headers.get('content-disposition') || '', /^inline;/);
  assert.equal(await artifactOpenResponse.text(), '{"ok":true}\n');

  const artifactDownloadResponse = await fetch(`${baseUrl}${artifactListPayload.artifacts[0].links.download}`);
  assert.equal(artifactDownloadResponse.status, 200);
  assert.match(artifactDownloadResponse.headers.get('content-disposition') || '', /^attachment;/);

  const artifactApiResponse = await fetch(`${baseUrl}${artifactListPayload.artifacts[0].links.api}`);
  assert.equal(artifactApiResponse.status, 200);
  assert.match(artifactApiResponse.headers.get('content-disposition') || '', /^inline;/);

  const internationalArtifactJob = await jobStore.createJob({
    type: 'report',
    config: {
      name: 'international_artifact_filename_test',
      shapes: [{ id: 'body', type: 'box', length: 10, width: 10, height: 10 }],
      export: { formats: ['step'], directory: 'output' },
    },
  });
  const koreanStepName = 'USB 허브 판 150.step';
  const quotedControlPdfName = 'USB 허브 "판"\n150.pdf';
  const koreanTomlName = 'USB 허브 설정.toml';
  const stlName = 'USB-hub-mesh.stl';
  const koreanStepBytes = Buffer.from('ISO-10303-21;\n/* USB hub plate */\nEND-ISO-10303-21;\n', 'utf8');
  const quotedControlPdfBytes = Buffer.from('%PDF-1.4\n% filename header fixture\n%%EOF\n', 'utf8');
  const koreanTomlBytes = Buffer.from('name = "USB 허브 판 150"\n', 'utf8');
  const stlBytes = Buffer.from('solid usb_hub\nendsolid usb_hub\n', 'utf8');
  const koreanStepPath = await jobStore.writeJobFile(
    internationalArtifactJob.id,
    `artifacts/${koreanStepName}`,
    koreanStepBytes
  );
  const quotedControlPdfPath = await jobStore.writeJobFile(
    internationalArtifactJob.id,
    `artifacts/${quotedControlPdfName}`,
    quotedControlPdfBytes
  );
  const koreanTomlPath = await jobStore.writeJobFile(
    internationalArtifactJob.id,
    `artifacts/${koreanTomlName}`,
    koreanTomlBytes
  );
  const stlPath = await jobStore.writeJobFile(
    internationalArtifactJob.id,
    `artifacts/${stlName}`,
    stlBytes
  );
  const internationalArtifactManifest = await buildArtifactManifest({
    projectRoot: ROOT,
    interface: 'api',
    command: 'report',
    jobType: 'report',
    status: 'succeeded',
    requestId: internationalArtifactJob.id,
    artifacts: [
      {
        type: 'model.step',
        path: koreanStepPath,
        label: 'Korean STEP',
        scope: 'user-facing',
        stability: 'stable',
      },
      {
        type: 'report.pdf',
        path: quotedControlPdfPath,
        label: 'Quoted control PDF',
        scope: 'user-facing',
        stability: 'stable',
      },
      {
        type: 'config.toml',
        path: koreanTomlPath,
        label: 'Korean TOML',
        scope: 'user-facing',
        stability: 'stable',
      },
      {
        type: 'model.stl',
        path: stlPath,
        label: 'STL mesh',
        scope: 'user-facing',
        stability: 'stable',
      },
    ],
    timestamps: {
      created_at: internationalArtifactJob.created_at,
      finished_at: new Date().toISOString(),
    },
  });
  await jobStore.completeJob(
    internationalArtifactJob.id,
    { success: true },
    { step: koreanStepPath, pdf: quotedControlPdfPath, toml: koreanTomlPath, stl: stlPath },
    {},
    internationalArtifactManifest
  );

  const internationalArtifactsResponse = await fetch(`${baseUrl}/jobs/${internationalArtifactJob.id}/artifacts`);
  assert.equal(internationalArtifactsResponse.status, 200);
  const internationalArtifactsPayload = await internationalArtifactsResponse.json();
  const internationalArtifactCases = [
    {
      artifact: internationalArtifactsPayload.artifacts.find((artifact) => artifact.file_name === koreanStepName),
      fileName: koreanStepName,
      expectedBytes: koreanStepBytes,
      expectedContentType: 'text/plain; charset=utf-8',
      canOpen: true,
    },
    {
      artifact: internationalArtifactsPayload.artifacts.find((artifact) => artifact.file_name === quotedControlPdfName),
      fileName: quotedControlPdfName,
      expectedBytes: quotedControlPdfBytes,
      expectedContentType: 'application/pdf',
      canOpen: true,
    },
    {
      artifact: internationalArtifactsPayload.artifacts.find((artifact) => artifact.file_name === koreanTomlName),
      fileName: koreanTomlName,
      expectedBytes: koreanTomlBytes,
      expectedContentType: 'application/toml; charset=utf-8',
      canOpen: true,
    },
    {
      artifact: internationalArtifactsPayload.artifacts.find((artifact) => artifact.file_name === stlName),
      fileName: stlName,
      expectedBytes: stlBytes,
      expectedContentType: 'application/octet-stream',
      canOpen: false,
    },
  ];

  for (const { artifact, fileName, expectedBytes, expectedContentType, canOpen } of internationalArtifactCases) {
    assert.ok(artifact, `Expected indexed artifact ${JSON.stringify(fileName)}`);
    const routes = [
      ['download', artifact.links.download, 'attachment'],
    ];
    if (canOpen) routes.unshift(['open', artifact.links.open, 'inline']);
    for (const [routeKind, route, dispositionType] of routes) {
      const response = await fetch(`${baseUrl}${route}`);
      assert.equal(response.status, 200, `${routeKind} should serve ${JSON.stringify(fileName)}`);
      assert.deepEqual(Buffer.from(await response.arrayBuffer()), expectedBytes);
      assert.equal(response.headers.get('content-type'), expectedContentType);
      const disposition = response.headers.get('content-disposition') || '';
      assert.match(disposition, new RegExp(`^${dispositionType};`));
      assert.match(disposition, /filename="[\x20-\x7e]+"/);
      assert.equal(/[\r\n]/.test(disposition), false);
      const extendedName = disposition.match(/filename\*=UTF-8''([^;]+)$/)?.[1] || '';
      if (/[^\x20-\x7e]|["\r\n]/.test(fileName)) {
        assert.notEqual(extendedName, '');
        assert.equal(decodeURIComponent(extendedName), fileName);
      } else {
        assert.equal(extendedName, '');
        assert.equal(disposition.includes(`filename="${fileName}"`), true);
      }
    }
  }

  const htmlJob = await jobStore.createJob({
    type: 'report',
    config: {
      name: 'html_artifact_boundary_test',
      shapes: [{ id: 'body', type: 'box', length: 10, width: 10, height: 10 }],
      export: { formats: ['step'], directory: 'output' },
    },
  });
  const htmlArtifactPath = await jobStore.writeJobFile(htmlJob.id, 'artifacts/unsafe-preview.html', '<script>window.__fcadUnsafe = true</script>\n');
  const htmlManifest = await buildArtifactManifest({
    projectRoot: ROOT,
    interface: 'api',
    command: 'report',
    jobType: 'report',
    status: 'succeeded',
    requestId: htmlJob.id,
    artifacts: [
      {
        type: 'report.html',
        path: htmlArtifactPath,
        label: 'HTML report',
        scope: 'user-facing',
        stability: 'best-effort',
      },
    ],
    timestamps: {
      created_at: htmlJob.created_at,
      finished_at: new Date().toISOString(),
    },
  });
  await jobStore.completeJob(htmlJob.id, { success: true }, { html: htmlArtifactPath }, {}, htmlManifest);

  const htmlArtifactsResponse = await fetch(`${baseUrl}/jobs/${htmlJob.id}/artifacts`);
  assert.equal(htmlArtifactsResponse.status, 200);
  const htmlArtifactsPayload = await htmlArtifactsResponse.json();
  const htmlArtifact = htmlArtifactsPayload.artifacts[0];
  assert.equal(htmlArtifact.extension, '.html');
  assert.equal(htmlArtifact.scope, 'user-facing');
  assert.equal(htmlArtifact.capabilities.can_open, false);
  assert.equal(htmlArtifact.capabilities.can_download, true);

  const htmlOpenResponse = await fetch(`${baseUrl}${htmlArtifact.links.open}`, {
    headers: {
      accept: 'application/json',
    },
  });
  assert.equal(htmlOpenResponse.status, 403);
  const htmlOpenPayload = await htmlOpenResponse.json();
  assert.equal(htmlOpenPayload.error.code, 'artifact_content_not_inline_safe');

  const htmlDownloadResponse = await fetch(`${baseUrl}${htmlArtifact.links.download}`);
  assert.equal(htmlDownloadResponse.status, 200);
  assert.match(htmlDownloadResponse.headers.get('content-disposition') || '', /^attachment;/);

  const svgJob = await jobStore.createJob({
    type: 'report',
    config: {
      name: 'svg_artifact_boundary_test',
      shapes: [{ id: 'body', type: 'box', length: 10, width: 10, height: 10 }],
      export: { formats: ['step'], directory: 'output' },
    },
  });
  const svgArtifactPath = await jobStore.writeJobFile(svgJob.id, 'artifacts/unsafe-preview.svg', '<svg><script>alert(1)</script></svg>\n');
  const svgManifest = await buildArtifactManifest({
    projectRoot: ROOT,
    interface: 'api',
    command: 'report',
    jobType: 'report',
    status: 'succeeded',
    requestId: svgJob.id,
    artifacts: [
      {
        type: 'report.svg',
        path: svgArtifactPath,
        label: 'SVG report',
        scope: 'user-facing',
        stability: 'best-effort',
      },
    ],
    timestamps: {
      created_at: svgJob.created_at,
      finished_at: new Date().toISOString(),
    },
  });
  await jobStore.completeJob(svgJob.id, { success: true }, { svg: svgArtifactPath }, {}, svgManifest);

  const svgArtifactsResponse = await fetch(`${baseUrl}/jobs/${svgJob.id}/artifacts`);
  assert.equal(svgArtifactsResponse.status, 200);
  const svgArtifactsPayload = await svgArtifactsResponse.json();
  const svgArtifact = svgArtifactsPayload.artifacts[0];
  assert.equal(svgArtifact.extension, '.svg');
  assert.equal(svgArtifact.content_type, 'image/svg+xml');
  assert.equal(svgArtifact.capabilities.browser_safe, false);
  assert.equal(svgArtifact.capabilities.can_open, false);
  assert.equal(svgArtifact.capabilities.can_download, true);

  const svgOpenResponse = await fetch(`${baseUrl}${svgArtifact.links.open}`, {
    headers: {
      accept: 'application/json',
    },
  });
  assert.equal(svgOpenResponse.status, 403);
  const svgOpenPayload = await svgOpenResponse.json();
  assert.equal(svgOpenPayload.error.code, 'artifact_content_not_inline_safe');

  const svgDownloadResponse = await fetch(`${baseUrl}${svgArtifact.links.download}`);
  assert.equal(svgDownloadResponse.status, 200);
  assert.match(svgDownloadResponse.headers.get('content-disposition') || '', /^attachment;/);

  const outsideArtifactJob = await jobStore.createJob({
    type: 'report',
    config: {
      name: 'outside_artifact_boundary_test',
      shapes: [{ id: 'body', type: 'box', length: 10, width: 10, height: 10 }],
      export: { formats: ['step'], directory: 'output' },
    },
  });
  const outsideArtifactPath = join(tmpRoot, 'outside-public-artifact.json');
  writeFileSync(outsideArtifactPath, '{"private":true}\n', 'utf8');
  const outsideManifest = await buildArtifactManifest({
    projectRoot: ROOT,
    interface: 'api',
    command: 'report',
    jobType: 'report',
    status: 'succeeded',
    requestId: outsideArtifactJob.id,
    artifacts: [
      {
        type: 'report.outside',
        path: outsideArtifactPath,
        label: 'Outside artifact',
        scope: 'user-facing',
        stability: 'stable',
      },
    ],
    timestamps: {
      created_at: outsideArtifactJob.created_at,
      finished_at: new Date().toISOString(),
    },
  });
  await jobStore.completeJob(outsideArtifactJob.id, { success: true }, { outside: outsideArtifactPath }, {}, outsideManifest);

  const outsideArtifactsResponse = await fetch(`${baseUrl}/jobs/${outsideArtifactJob.id}/artifacts`);
  assert.equal(outsideArtifactsResponse.status, 200);
  const outsideArtifactsPayload = await outsideArtifactsResponse.json();
  const outsideArtifact = outsideArtifactsPayload.artifacts[0];
  assert.equal(outsideArtifact.scope, 'user-facing');
  assert.equal(outsideArtifact.capabilities.can_open, false);
  assert.equal(outsideArtifact.capabilities.can_download, false);
  assertNoLeakedPathStrings(outsideArtifactsPayload, [outsideArtifactPath, tmpRoot]);

  const outsideOpenResponse = await fetch(`${baseUrl}${outsideArtifact.links.open}`, {
    headers: {
      accept: 'application/json',
    },
  });
  assert.equal(outsideOpenResponse.status, 403);
  const outsideOpenPayload = await outsideOpenResponse.json();
  assert.equal(outsideOpenPayload.error.code, 'artifact_content_not_public');
  assert.equal(JSON.stringify(outsideOpenPayload).includes(outsideArtifactPath), false);

  const configSourceJob = await jobStore.createJob({
    type: 'create',
    config: {
      name: 'config_source_job',
      shapes: [{ id: 'body', type: 'box', length: 12, width: 8, height: 4 }],
      export: { formats: ['step'], directory: 'output' },
    },
  });
  const getVisionContext = (id) => fetch(`${baseUrl}/jobs/${id}/vision-context`);
  const visionJob = await jobStore.createJob({ type: 'create', config: { name: 'request-name' } });
  const visionInput = await jobStore.writeJobFile(visionJob.id, 'inputs/declared.toml', [
    'name = "BRACKET:01"',
    '[product]',
    'revision = "A"',
    '[drawing.meta]',
    'drawing_no = "DRAWING-99"',
  ].join('\n'));
  const visionManifest = await buildArtifactManifest({
    projectRoot: ROOT,
    interface: 'api', command: 'create', jobType: 'create', status: 'succeeded',
    requestId: visionJob.id,
    artifacts: [{ type: 'config.input', path: visionInput, scope: 'internal' }],
  });
  await jobStore.completeJob(visionJob.id, { success: true }, {}, {}, visionManifest);
  const visionContext = await getVisionContext(visionJob.id);
  assert.equal(visionContext.status, 200);
  const visionBody = await visionContext.json();
  assert.deepEqual(visionBody.part_identity, { part_id: 'BRACKET:01', cad_revision: 'A' });
  assert.equal(visionBody.job_id, visionJob.id);
  assert.equal(visionBody.config_sha256, visionManifest.artifacts[0].sha256);
  assert.equal(visionBody.vision_api_path, '/api/v1/parts/BRACKET%3A01/revisions/A/cases');
  assertNoLeakedPathStrings(visionBody, [visionInput, tmpRoot]);
  const derivedJob = await jobStore.createJob({
    type: 'generate-standard-docs', readiness_report_path: 'report.json',
    options: { studio: { config_rehydration: 'readiness_report' } },
  });
  const derivedInput = await jobStore.writeJobFile(derivedJob.id, 'inputs/rehydrated-config.json',
    JSON.stringify({ name: 'derived_part', product: { revision: 'A' } }));
  const derivedManifest = await buildArtifactManifest({
    projectRoot: ROOT, interface: 'api', command: derivedJob.type, jobType: derivedJob.type,
    status: 'succeeded', requestId: derivedJob.id,
    artifacts: [{ type: 'config.input', path: derivedInput, scope: 'internal' }],
  });
  await jobStore.completeJob(derivedJob.id, {}, {}, {}, derivedManifest);
  const derivedResponse = await getVisionContext(derivedJob.id);
  const wrongRecordPath = jobStore.getJobPaths(derivedJob.id).job;
  const originalRecord = readFileSync(wrongRecordPath);
  try {
    writeFileSync(wrongRecordPath, readFileSync(jobStore.getJobPaths(visionJob.id).job));
    assert.equal((await getVisionContext(derivedJob.id)).status, 409);
  } finally {
    writeFileSync(wrongRecordPath, originalRecord);
  }
  assert.equal(derivedResponse.status, 409);
  writeFileSync(visionInput, readFileSync(visionInput, 'utf8').replace('revision = "A"', 'revision = "B"'));
  assert.equal((await getVisionContext(visionJob.id)).status, 409);
  assert.equal((await getVisionContext(configSourceJob.id)).status, 409);
  const configArtifactPath = await jobStore.writeJobFile(configSourceJob.id, 'inputs/effective-config.json', '{"name":"config_source_job"}\n');
  const configManifest = await buildArtifactManifest({
    projectRoot: ROOT,
    interface: 'api',
    command: 'create',
    jobType: 'create',
    status: 'succeeded',
    requestId: configSourceJob.id,
    artifacts: [
      {
        id: 'effective-config',
        type: 'config.effective',
        path: configArtifactPath,
        label: 'Effective config copy',
        scope: 'internal',
        stability: 'stable',
      },
    ],
    timestamps: {
      created_at: configSourceJob.created_at,
      finished_at: new Date().toISOString(),
    },
  });
  await jobStore.completeJob(configSourceJob.id, { success: true }, { effective_config: configArtifactPath }, {}, configManifest);
  assert.equal((await getVisionContext(configSourceJob.id)).status, 409);

  const configArtifactsResponse = await fetch(`${baseUrl}/jobs/${configSourceJob.id}/artifacts`);
  assert.equal(configArtifactsResponse.status, 200);
  const configArtifactsPayload = await configArtifactsResponse.json();
  const configArtifact = configArtifactsPayload.artifacts[0];
  assert.equal('path' in configArtifact, false);
  assert.equal(configArtifact.scope, 'internal');
  assert.equal(configArtifact.capabilities.can_open, false);
  assert.equal(configArtifact.capabilities.can_download, false);
  assert.equal(JSON.stringify(configArtifactsPayload).includes(configArtifactPath), false);

  const internalConfigOpenResponse = await fetch(`${baseUrl}${configArtifact.links.open}`, {
    headers: {
      accept: 'application/json',
    },
  });
  assert.equal(internalConfigOpenResponse.status, 403);
  const internalConfigOpenPayload = await internalConfigOpenResponse.json();
  assert.equal(internalConfigOpenPayload.ok, false);
  assert.equal(internalConfigOpenPayload.error.code, 'artifact_content_not_public');

  const internalConfigApiResponse = await fetch(`${baseUrl}${configArtifact.links.api}`, {
    headers: {
      accept: 'application/json',
    },
  });
  assert.equal(internalConfigApiResponse.status, 403);
  const internalConfigApiPayload = await internalConfigApiResponse.json();
  assert.equal(internalConfigApiPayload.ok, false);
  assert.equal(internalConfigApiPayload.error.code, 'artifact_content_not_public');

  const rerunReportResponse = await fetch(`${baseUrl}/api/studio/jobs`, {
    method: 'POST',
    headers: {
      accept: 'application/json',
      'content-type': 'application/json',
    },
    body: JSON.stringify({
      type: 'report',
      artifact_ref: {
        job_id: configSourceJob.id,
        artifact_id: configArtifact.id,
      },
      report_options: {
        style: 'summary',
      },
    }),
  });
  assert.equal(rerunReportResponse.status, 400);
  const rerunReportPayload = await rerunReportResponse.json();
  assert.equal(rerunReportPayload.ok, false);
  assert.equal(rerunReportPayload.error.code, 'invalid_request');
  assert.match(rerunReportPayload.error.messages.join('\n'), /internal tracked artifact/i);
  assert.equal(JSON.stringify(rerunReportPayload).includes(configArtifactPath), false);

  const modelSourceJob = await jobStore.createJob({
    type: 'create',
    config: {
      name: 'model_source_job',
      shapes: [{ id: 'body', type: 'box', length: 9, width: 6, height: 3 }],
      export: { formats: ['step'], directory: 'output' },
    },
  });
  const modelArtifactPath = await jobStore.writeJobFile(modelSourceJob.id, 'artifacts/source.step', 'ISO-10303-21;\n');
  const modelManifest = await buildArtifactManifest({
    projectRoot: ROOT,
    interface: 'api',
    command: 'create',
    jobType: 'create',
    status: 'succeeded',
    requestId: modelSourceJob.id,
    artifacts: [
      {
        id: 'model-step',
        type: 'model.step',
        path: modelArtifactPath,
        label: 'STEP export',
        scope: 'user-facing',
        stability: 'stable',
      },
    ],
    timestamps: {
      created_at: modelSourceJob.created_at,
      finished_at: new Date().toISOString(),
    },
  });
  await jobStore.completeJob(modelSourceJob.id, { success: true }, { exports: [modelArtifactPath] }, {}, modelManifest);

  const modelArtifactsResponse = await fetch(`${baseUrl}/jobs/${modelSourceJob.id}/artifacts`);
  assert.equal(modelArtifactsResponse.status, 200);
  const modelArtifactsPayload = await modelArtifactsResponse.json();
  const modelArtifact = modelArtifactsPayload.artifacts[0];
  assert.equal('path' in modelArtifact, false);
  assert.equal(JSON.stringify(modelArtifactsPayload).includes(modelArtifactPath), false);

  const inspectResponse = await fetch(`${baseUrl}/api/studio/jobs`, {
    method: 'POST',
    headers: {
      accept: 'application/json',
      'content-type': 'application/json',
    },
    body: JSON.stringify({
      type: 'inspect',
      artifact_ref: {
        job_id: modelSourceJob.id,
        artifact_id: modelArtifact.id,
      },
    }),
  });
  assert.equal(inspectResponse.status, 202);
  const inspectPayload = await inspectResponse.json();
  assert.equal(inspectPayload.job.type, 'inspect');
  assert.equal('file_path' in inspectPayload.job.request, false);
  assert.deepEqual(inspectPayload.job.request.artifact_ref, {
    job_id: modelSourceJob.id,
    artifact_id: modelArtifact.id,
  });
  assert.equal(inspectPayload.job.request.options.studio.source_artifact_type, 'model.step');
  assert.equal(inspectPayload.job.request.source_artifact_type, 'model.step');
  assert.equal(inspectPayload.job.request.source_label, 'STEP export');
  assert.equal('source_artifact_path' in inspectPayload.job.request.options.studio, false);
  assert.equal(JSON.stringify(inspectPayload.job.request).includes(modelArtifactPath), false);

  await waitFor(async () => {
    const recentJobsResponse = await fetch(`${baseUrl}/jobs?limit=100`, {
      headers: {
        accept: 'application/json',
      },
    });
    assert.equal(recentJobsResponse.status, 200);
    const recentJobsPayload = await recentJobsResponse.json();
    const recentInspectJob = recentJobsPayload.jobs.find((entry) => entry.id === inspectPayload.job.id);
    assert.equal(Boolean(recentInspectJob), true);
    assert.equal('file_path' in recentInspectJob.request, false);
    assert.equal(JSON.stringify(recentInspectJob.request).includes(modelArtifactPath), false);
  });

  const intakeResponse = await fetch(`${baseUrl}/api/studio/jobs`, {
    method: 'POST',
    headers: {
      accept: 'application/json',
      'content-type': 'application/json',
    },
    body: JSON.stringify({
      type: 'inspection-evidence-intake',
      options: {
        package_slugs: ['quality-pass-bracket', 'hinge-block'],
        include_github: false,
      },
    }),
  });
  assert.equal(intakeResponse.status, 202);
  const intakePayload = await intakeResponse.json();
  assert.equal(intakePayload.job.type, 'inspection-evidence-intake');
  assert.deepEqual(intakePayload.job.request.options.package_slugs, ['quality-pass-bracket', 'hinge-block']);
  assert.equal(JSON.stringify(intakePayload).includes(ROOT), false);

  let intakeJobPayload = null;
  await waitFor(async () => {
    const intakeStatusResponse = await fetch(`${baseUrl}/jobs/${intakePayload.job.id}`, {
      headers: { accept: 'application/json' },
    });
    assert.equal(intakeStatusResponse.status, 200);
    intakeJobPayload = await intakeStatusResponse.json();
    assert.equal(intakeJobPayload.job.status, 'succeeded');
  }, { attempts: 20, delayMs: 50 });

  assert.equal(intakeJobPayload.job.result.artifact_type, 'inspection_evidence_intake_report');
  assert.equal(intakeJobPayload.job.result.summary.accepted_candidate_count, 0);
  assert.equal(intakeJobPayload.job.result.summary.genuine_inspection_evidence_found, false);
  assert.equal(
    intakeJobPayload.job.result.summary.readiness_truth,
    'readiness remains needs_more_evidence / hold_for_evidence_completion'
  );
  assert.equal(JSON.stringify(intakeJobPayload).includes(ROOT), false);

  const intakeArtifactsResponse = await fetch(`${baseUrl}/jobs/${intakePayload.job.id}/artifacts`, {
    headers: { accept: 'application/json' },
  });
  assert.equal(intakeArtifactsResponse.status, 200);
  const intakeArtifactsPayload = await intakeArtifactsResponse.json();
  const intakeReportArtifact = intakeArtifactsPayload.artifacts.find((artifact) =>
    artifact.type === 'inspection-evidence.intake-report'
  );
  assert.equal(Boolean(intakeReportArtifact), true);
  assert.equal(intakeReportArtifact.file_name, 'inspection-evidence-intake-report.json');
  assert.equal(intakeReportArtifact.capabilities.can_open, true);
  assert.equal(JSON.stringify(intakeArtifactsPayload).includes(ROOT), false);

  const intakeReportResponse = await fetch(`${baseUrl}${intakeReportArtifact.links.open}`, {
    headers: { accept: 'application/json' },
  });
  assert.equal(intakeReportResponse.status, 200);
  const intakeReport = await intakeReportResponse.json();
  assert.equal(intakeReport.artifact_type, 'inspection_evidence_intake_report');
  assert.equal(intakeReport.summary.accepted_candidate_count, 0);
  assert.deepEqual(intakeReport.summary.packages_without_genuine_evidence, ['quality-pass-bracket', 'hinge-block']);

  const directPromotionDryRunResponse = await fetch(`${baseUrl}/jobs`, {
    method: 'POST',
    headers: {
      accept: 'application/json',
      'content-type': 'application/json',
    },
    body: JSON.stringify({
      type: 'inspection-evidence-promotion-dry-run',
      intake_report_path: 'tests/fixtures/promotion-dry-run/intake-report-no-candidate.json',
    }),
  });
  assert.equal(directPromotionDryRunResponse.status, 202);
  const directPromotionDryRunPayload = await directPromotionDryRunResponse.json();
  assert.equal(directPromotionDryRunPayload.job.type, 'inspection-evidence-promotion-dry-run');
  assert.equal('intake_report_path' in directPromotionDryRunPayload.job.request, false);
  assert.equal(JSON.stringify(directPromotionDryRunPayload).includes(ROOT), false);

  let directPromotionDryRunJobPayload = null;
  await waitFor(async () => {
    const directPromotionDryRunStatusResponse = await fetch(`${baseUrl}/jobs/${directPromotionDryRunPayload.job.id}`, {
      headers: { accept: 'application/json' },
    });
    assert.equal(directPromotionDryRunStatusResponse.status, 200);
    directPromotionDryRunJobPayload = await directPromotionDryRunStatusResponse.json();
    assert.equal(directPromotionDryRunJobPayload.job.status, 'succeeded');
  }, { attempts: 20, delayMs: 50 });

  assert.equal(directPromotionDryRunJobPayload.job.result.artifact_type, 'inspection_evidence_promotion_dry_run_manifest');
  assert.equal(directPromotionDryRunJobPayload.job.result.summary.promotion_can_run, false);
  assert.equal(directPromotionDryRunJobPayload.job.result.summary.canonical_artifacts_mutated, false);
  assert.equal(
    directPromotionDryRunJobPayload.job.result.summary.readiness_expectation,
    'No promotion can run; readiness remains needs_more_evidence / hold_for_evidence_completion.'
  );

  const promotionDryRunResponse = await fetch(`${baseUrl}/api/studio/jobs`, {
    method: 'POST',
    headers: {
      accept: 'application/json',
      'content-type': 'application/json',
    },
    body: JSON.stringify({
      type: 'inspection-evidence-promotion-dry-run',
      artifact_ref: {
        job_id: intakePayload.job.id,
        artifact_id: intakeReportArtifact.id,
      },
    }),
  });
  assert.equal(promotionDryRunResponse.status, 202);
  const promotionDryRunPayload = await promotionDryRunResponse.json();
  assert.equal(promotionDryRunPayload.job.type, 'inspection-evidence-promotion-dry-run');
  assert.deepEqual(promotionDryRunPayload.job.request.artifact_ref, {
    job_id: intakePayload.job.id,
    artifact_id: intakeReportArtifact.id,
  });
  assert.equal('intake_report_path' in promotionDryRunPayload.job.request, false);
  assert.equal(JSON.stringify(promotionDryRunPayload).includes(ROOT), false);

  let promotionDryRunJobPayload = null;
  await waitFor(async () => {
    const promotionDryRunStatusResponse = await fetch(`${baseUrl}/jobs/${promotionDryRunPayload.job.id}`, {
      headers: { accept: 'application/json' },
    });
    assert.equal(promotionDryRunStatusResponse.status, 200);
    promotionDryRunJobPayload = await promotionDryRunStatusResponse.json();
    assert.equal(promotionDryRunJobPayload.job.status, 'succeeded');
  }, { attempts: 20, delayMs: 50 });

  assert.equal(promotionDryRunJobPayload.job.result.artifact_type, 'inspection_evidence_promotion_dry_run_manifest');
  assert.equal(promotionDryRunJobPayload.job.result.summary.promotion_can_run, false);
  assert.equal(promotionDryRunJobPayload.job.result.summary.canonical_artifacts_mutated, false);
  assert.equal(
    promotionDryRunJobPayload.job.result.summary.readiness_expectation,
    'No promotion can run; readiness remains needs_more_evidence / hold_for_evidence_completion.'
  );
  assert.equal(JSON.stringify(promotionDryRunJobPayload).includes(ROOT), false);

  const promotionDryRunArtifactsResponse = await fetch(`${baseUrl}/jobs/${promotionDryRunPayload.job.id}/artifacts`, {
    headers: { accept: 'application/json' },
  });
  assert.equal(promotionDryRunArtifactsResponse.status, 200);
  const promotionDryRunArtifactsPayload = await promotionDryRunArtifactsResponse.json();
  const promotionDryRunArtifact = promotionDryRunArtifactsPayload.artifacts.find((artifact) =>
    artifact.type === 'inspection-evidence.promotion-dry-run-manifest'
  );
  assert.equal(Boolean(promotionDryRunArtifact), true);
  assert.equal(promotionDryRunArtifact.file_name, 'promotion_dry_run_manifest.json');
  assert.equal(promotionDryRunArtifact.capabilities.can_open, true);
  assert.equal(JSON.stringify(promotionDryRunArtifactsPayload).includes(ROOT), false);

  const promotionDryRunManifestResponse = await fetch(`${baseUrl}${promotionDryRunArtifact.links.open}`, {
    headers: { accept: 'application/json' },
  });
  assert.equal(promotionDryRunManifestResponse.status, 200);
  const promotionDryRunManifest = await promotionDryRunManifestResponse.json();
  assert.equal(promotionDryRunManifest.artifact_type, 'inspection_evidence_promotion_dry_run_manifest');
  assert.equal(promotionDryRunManifest.summary.promotion_can_run, false);
  assert.equal(promotionDryRunManifest.summary.canonical_artifacts_mutated, false);

  const arbitraryPromotionDryRunPreviewResponse = await fetch(
    `${baseUrl}/jobs/${promotionDryRunPayload.job.id}/artifacts/package-json/content?path=${encodeURIComponent(join(ROOT, 'package.json'))}`,
    { headers: { accept: 'application/json' } }
  );
  assert.equal(arbitraryPromotionDryRunPreviewResponse.status, 404);
  const arbitraryPromotionDryRunPreviewText = await arbitraryPromotionDryRunPreviewResponse.text();
  assert.equal(arbitraryPromotionDryRunPreviewText.includes('"name"'), false);
  assert.equal(arbitraryPromotionDryRunPreviewText.includes('freecad-automation'), false);

  const arbitraryPreviewResponse = await fetch(
    `${baseUrl}/jobs/${intakePayload.job.id}/artifacts/package-json/content?path=${encodeURIComponent(join(ROOT, 'package.json'))}`,
    { headers: { accept: 'application/json' } }
  );
  assert.equal(arbitraryPreviewResponse.status, 404);
  const arbitraryPreviewText = await arbitraryPreviewResponse.text();
  assert.equal(arbitraryPreviewText.includes('"name"'), false);
  assert.equal(arbitraryPreviewText.includes('freecad-automation'), false);

  console.log('local-api-server.test.js: ok');
} finally {
  await new Promise((resolveClose) => server.close(resolveClose));
  rmSync(DOTFILE_TEST_PATH, { force: true });
  rmSync(BOOTSTRAP_SESSION_DIR, { recursive: true, force: true });
  rmSync(tmpRoot, { recursive: true, force: true });
}
