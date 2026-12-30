import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import { createHash, randomUUID } from 'node:crypto';
import { mkdtemp, readFile, realpath, rm } from 'node:fs/promises';
import { get } from 'node:http';
import { createRequire } from 'node:module';
import { tmpdir } from 'node:os';
import { join, resolve } from 'node:path';
import { after, before, test } from 'node:test';
import { pathToFileURL } from 'node:url';
import { parse } from 'smol-toml';
import { buildArtifactManifest } from '../lib/artifact-manifest.js';
import { createLocalApiServer } from '../src/server/local-api-server.js';
import { createVisionPortReader } from '../src/server/studio-vision-service.js';
import { buildEvidenceReadinessAudit } from '../src/services/evidence-readiness-audit/evidence-readiness-audit-service.js';

const root = resolve(import.meta.dirname, '..');
const pkg = join(root, 'packages/vision-inspection');
const { chromium, expect } = createRequire(join(pkg, 'web/package.json'))('@playwright/test');
const release = join(pkg, 'docs/releases/v0.1.0');
const originalHash = '1d492d942aa061e16399f715255760b0a37a8b91eba85cb7b729626ff9e435e7';
const sha = (bytes) => createHash('sha256').update(bytes).digest('hex');
let folder, browser, local, base, a, b, legacy, supplier;
const oldDataEnv = process.env.MVS_DATA_DIR;

function evidenceCli(dataDir, ...args) {
  return JSON.parse(execFileSync('uv', ['run', '--project', pkg, '--locked', 'mvs-evidence',
    '--data-dir', dataDir, ...args], { cwd: folder, encoding: 'utf8' }));
}

async function start() {
  local = createLocalApiServer({ projectRoot: root, jobsDir: join(folder, 'jobs') });
  await new Promise((done) => local.server.listen(0, '127.0.0.1', done));
  base = `http://127.0.0.1:${local.server.address().port}`;
}

async function stop() {
  if (!local) return;
  await new Promise((done) => local.server.close(done));
  await local.visionService.dispose();
  local = null;
}

async function trackedJob(revision) {
  const example = await readFile(join(root, 'configs/examples/vision_inspection_bracket.toml'), 'utf8');
  const config = example.replace(/^revision = "A"$/m, `revision = "${revision}"`);
  assert.equal(parse(config).product.revision, revision);
  const job = await local.jobStore.createJob({ type: 'report', config: parse(config) });
  const path = await local.jobStore.writeJobFile(job.id, 'inputs/design.toml', config);
  const manifest = await buildArtifactManifest({
    projectRoot: root, interface: 'api', command: 'report', jobType: 'report', status: 'succeeded',
    requestId: job.id, timestamps: { finished_at: new Date().toISOString() },
    artifacts: [{ type: 'config.input', path, scope: 'internal' }],
  });
  await local.jobStore.completeJob(job.id, { success: true }, {}, {}, manifest);
  return job.id;
}

async function supplierJob() {
  const incoming = join(root, 'packages/incoming-inspection');
  const job = await local.jobStore.createJob({ type: 'report', config: { name: 'supplier-worksheet' } });
  const out = join(local.jobStore.getJobDir(job.id), 'supplier');
  execFileSync('uv', ['run', '--project', pkg, '--locked', 'python', '-m', 'incoming_inspection', 'review',
    '--requirements', 'tests/fixtures/requirements.json', '--mapping', 'tests/fixtures/supplier-a.json',
    '--measurements', 'tests/fixtures/first.csv', '--supplier', 'A', '--lot', 'L42', '--out', out],
  { cwd: incoming, env: { ...process.env, PYTHONPATH: join(incoming, 'src') } });
  const manifest = await buildArtifactManifest({
    projectRoot: root, interface: 'api', command: 'report', jobType: 'report', status: 'succeeded', requestId: job.id,
    artifacts: ['review.json', 'review.html'].map((name) => ({ type: 'supplier.' + name, path: join(out, name), scope: 'user-facing' })),
  });
  await local.jobStore.completeJob(job.id, { success: true }, {}, {}, manifest);
  const inventory = await (await fetch(`${base}/jobs/${job.id}/artifacts`)).json();
  return {
    record: inventory.artifacts.find((item) => item.file_name === 'review.json').links.open,
    report: inventory.artifacts.find((item) => item.file_name === 'review.html').links.download,
    source: await readFile(join(out, 'review.json')),
  };
}

async function physicalReadiness() {
  const audit = await buildEvidenceReadinessAudit({ projectRoot: root, packageSlugs: ['quality-pass-bracket'],
    runtimeDiagnosticsFactory: () => ({}) });
  const [part] = audit.packages;
  return { trusted: part.evidence_counts.trusted_inspection, authorized: part.evidence_counts.authorized_inspection,
    status: part.readiness.status, gate: part.readiness.gate_decision };
}

before(async () => {
  folder = await realpath(await mkdtemp(join(tmpdir(), 'fcad-studio-vision-')));
  process.env.MVS_DATA_DIR = join(folder, 'vision-data');
  const zip = join(release, 'evidence-bundle.zip');
  assert.equal(sha(await readFile(zip)), originalHash);
  legacy = evidenceCli(process.env.MVS_DATA_DIR, 'import', zip);
  assert.equal(legacy.valid, true);
  await start();
  [a, b] = await Promise.all([trackedJob('A'), trackedJob('B')]);
  supplier = await supplierJob();
  const jobs = await fetch(base + '/jobs');
  assert.equal(jobs.status, 200, await jobs.text());
  browser = await chromium.launch();
});
after(async () => {
  await browser?.close();
  await stop();
  if (oldDataEnv === undefined) delete process.env.MVS_DATA_DIR;
  else process.env.MVS_DATA_DIR = oldDataEnv;
  if (folder) await rm(folder, { recursive: true, force: true });
});

test('Vision worker discovery accepts LF and split CRLF and rejects malformed port lines', () => {
  for (const chunks of [['1\n'], ['49', '152\n'], ['65535\r\n'], ['655', '35', '\r', '\n']]) {
    const receive = createVisionPortReader();
    for (const chunk of chunks.slice(0, -1)) assert.equal(receive(Buffer.from(chunk)), null);
    assert.equal(receive(Buffer.from(chunks.at(-1))), Number(chunks.join('').trimEnd()));
  }
  for (const invalid of ['0\n', '65536\r\n', '\r\n', ' 80\n', '80\r1\n', '80\n1', '00000001\n',
    Buffer.from([0xb1, 0x0a])]) {
    assert.throws(() => createVisionPortReader()(Buffer.from(invalid)));
  }
});

test('Vision forwards the bounded public API behind Studio access checks', async () => {
  for (const path of ['/api/vision/internal/cad-cases', '/api/vision/v1/freecad-exports/import',
    '/api/vision/demo/reset', '/api/vision/evidence/import', '/api/vision/health?proxy=http://example.org']) {
    assert.equal((await fetch(base + path, { method: 'POST' })).status, 404, path);
  }
  for (const headers of [{ origin: 'https://example.org' }, { host: 'example.org' }]) {
    const status = await new Promise((done, reject) => get(base + '/api/vision/health', { headers }, (res) => {
      res.resume(); done(res.statusCode);
    }).on('error', reject));
    assert.equal(status, 403);
  }
  const oversized = await fetch(base + '/api/vision/cases', {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: ' '.repeat(65 * 1024),
  });
  assert.equal(oversized.status, 413);
  const health = await fetch(base + '/api/vision/health');
  assert.equal(health.status, 200);
  const { port } = await local.visionService.endpoint();
  assert.equal((await fetch(`http://127.0.0.1:${port}/api/cases`)).status, 403);
  const context = await (await fetch(`${base}/jobs/${a}/vision-reference`)).json();
  assert.equal(context.supported, true, JSON.stringify(context));
  const staleSource = await fetch(`${base}/jobs/${a}/vision-cases`, {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({
      locale: 'en', request_id: randomUUID(), config_sha256: context.config_sha256, source_manifest_sha256: '0'.repeat(64),
    }),
  });
  assert.equal(staleSource.status, 409);
});

test('opens the original v1 case and verifies its ZIP from standalone inspection', async () => {
  const page = await browser.newPage({ locale: 'en-US' });
  try {
    await page.goto(base + '/');
    await page.locator('[data-vision-entry]').click();
    await expect(page.getByText('Standalone image inspection', { exact: true })).toBeVisible();
    await expect(page.locator('#workspace-title')).toHaveText(legacy.part_identity.part_id);
    await expect(page.locator('.case-id')).toContainText(legacy.case_id.toUpperCase());
    await page.getByLabel('Local evidence ZIP').setInputFiles(join(release, 'evidence-bundle.zip'));
    await page.getByRole('button', { name: 'Verify local ZIP', exact: true }).click();
    await expect(page.locator('.local-verification')).toContainText(originalHash);
    await page.getByRole('button', { name: '한국어' }).click();
    await page.getByRole('link', { name: /CAD Studio로 돌아가기/ }).click();
    await expect(page.locator('html')).toHaveAttribute('lang', 'ko');
  } finally { await page.close(); }
});

test('a reviewed CAD revision retains its selected case, evidence, and independent decision history', { timeout: 120_000 }, async () => {
  const page = await browser.newPage({ locale: 'en-US' });
  page.setDefaultTimeout(10_000);
  const pageErrors = [];
  const writes = [];
  page.on('pageerror', (error) => pageErrors.push(error.message));
  page.on('request', (request) => { if (request.method() === 'POST') writes.push(request.url()); });
  const originalJob = await local.jobStore.getJob(a);
  const readiness = await physicalReadiness();
  assert.deepEqual(readiness, { trusted: 0, authorized: 0, status: 'needs_more_evidence', gate: 'hold_for_evidence_completion' });
  try {
    const supplierRecord = await page.goto(base + supplier.record);
    assert.deepEqual(await supplierRecord.body(), supplier.source);
    assert.equal(JSON.parse(supplier.source).identity.part, 'BRACKET-01');
    // The CAD artifact service deliberately distributes HTML as a download. Open its actual bytes locally.
    const downloading = page.waitForEvent('download');
    await page.goto(base + supplier.report).catch((error) => {
      if (!/Download is starting/.test(error.message)) throw error;
    });
    const downloaded = join(folder, 'supplier-review.html');
    await (await downloading).saveAs(downloaded);
    await page.goto(pathToFileURL(downloaded).href);
    await expect(page.locator('body')).toContainText('BRACKET-01');
    await expect(page.locator('body')).toContainText('10.20');
    await page.goto(base + '/');
    await page.locator('[data-route="history"]').first().click();
    const row = page.locator(`[data-history-job-id="${a}"]`);
    await row.locator('.overflow-menu-trigger').click();
    await row.locator('[data-action="open-job"][data-route="review"]').click();
    const entry = page.locator('[data-hook="review-vision-inspection"]');
    await expect(entry).toHaveAttribute('href', `/studio/vision/?job=${a}`);
    await entry.click();
    await expect(page.getByText('API connected', { exact: true })).toBeVisible();
    await expect(page.locator('.studio-context')).toContainText('quality_pass_bracket · A');
    await expect(page.locator('.case-card')).toHaveCount(0);
    assert.equal(writes.length, 0);

    const create = page.getByRole('button', { name: 'Create inspection from this design' });
    const request = page.waitForRequest((item) => item.method() === 'POST' && item.url().endsWith('/vision-cases'));
    await create.click();
    const firstPayload = (await request).postDataJSON();
    await expect(page.locator('#workspace-title')).toHaveText('quality_pass_bracket');
    const selected = new URL(page.url()).searchParams.get('case');
    const inspectionUrl = page.url();
    const cases = `${base}/api/vision/v1/parts/quality_pass_bracket/revisions/A/cases`;
    const before = await (await fetch(`${cases}/${selected}`)).json();
    assert.equal(before.cad_reference.job_id, a);
    assert.equal(before.cad_reference.physical_evidence, false);
    assert.deepEqual(before.dispositions, []);
    assert.deepEqual(before.analyses, []);
    await expect(page.locator('.inspection-image-choice')).toHaveCount(2);
    await expect(page.getByRole('button', { name: 'Record disposition' })).toBeDisabled();
    const retry = await fetch(`${base}/jobs/${a}/vision-cases`, { method: 'POST',
      headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(firstPayload) });
    const retried = await retry.json();
    assert.equal(retried.case?.case_id, selected, JSON.stringify(retried));
    assert.equal((await (await fetch(cases)).json()).items.length, 1);

    const evidence = page.getByRole('region', { name: 'Evidence integrity' });
    for (const [fixture, decision] of [['nominal', 'Accept'], ['scratch', 'Reject']]) {
      await page.locator('.inspection-image-choice').filter({ hasText: fixture }).click();
      await page.getByRole('button', { name: /Run baseline inspection|Run again/ }).click();
      await expect(page.locator('.pipeline-cell strong')).toContainText('@');
      if (fixture === 'scratch') await expect(page.locator('.feature-cell')).toContainText('hole_right');
      await page.getByRole('radio', { name: decision, exact: true }).click();
      await page.getByLabel('Reviewer', { exact: true }).fill('Studio regression');
      await page.getByLabel('Decision note').fill(`Reviewed synthetic ${fixture} for A.`);
      if (fixture === 'nominal') {
        const current = await (await fetch(`${cases}/${selected}`)).json();
        const concurrent = await fetch(`${base}/api/vision/cases/${selected}/disposition`, {
          method: 'POST', headers: { 'Content-Type': 'application/json', 'If-Match': String(current.case.case_revision) },
          body: JSON.stringify({ analysis_id: current.analyses[0].analysis_id, decision: 'needs_review',
            reviewer_id: 'second-reviewer', reason_codes: ['other'], rationale: 'Independent synthetic review.' }),
        });
        assert.equal(concurrent.status, 201);
        const priorAttempts = writes.filter((url) => url.endsWith('/disposition')).length;
        await page.getByRole('button', { name: 'Record disposition' }).click();
        await expect(page.getByRole('alert')).toContainText('REVISION_MISMATCH');
        await expect(page.getByRole('button', { name: 'Record disposition' })).toBeDisabled();
        await page.getByRole('button', { name: 'Refresh case', exact: true }).click();
        await expect(page.getByLabel('Decision note')).toHaveValue(`Reviewed synthetic ${fixture} for A.`);
        assert.equal(writes.filter((url) => url.endsWith('/disposition')).length, priorAttempts + 1);
      }
      await page.getByRole('button', { name: 'Record disposition' }).click();
      await expect(evidence.getByText(decision.toLowerCase(), { exact: true })).toBeVisible();
      await expect(page.locator('.history-panel')).toContainText(`Reviewed synthetic ${fixture} for A.`);
      const images = await page.locator('.part-preview img, .inspection-image-choice img').evaluateAll(
        (items) => items.map((item) => ({ loaded: item.complete && item.naturalWidth > 0, path: item.getAttribute('src') })));
      assert.ok(images.length >= 2 && images.every((item) => item.loaded && item.path.startsWith('/api/vision/')));
    }
    await page.getByRole('button', { name: 'Export verified bundle', exact: true }).click();
    const downloadable = page.getByRole('link', { name: 'Download verified ZIP' });
    await expect(downloadable).toBeVisible({ timeout: 15_000 });
    const download = page.waitForEvent('download');
    await downloadable.click();
    const path = join(folder, 'reviewed.zip');
    await (await download).saveAs(path);
    const archived = evidenceCli(join(folder, 'clean-verifier'), 'verify', path, '--part-id', 'quality_pass_bracket', '--cad-revision', 'A');
    assert.equal(archived.case_id, selected);
    assert.equal(archived.bundle_sha256, sha(await readFile(path)));

    // A second case for the same design starts without the first case's analyses or decision.
    await create.click();
    await expect(page.locator('.case-card')).toHaveCount(2);
    const second = new URL(page.url()).searchParams.get('case');
    assert.notEqual(second, selected);
    await expect(page.locator('.history-panel')).toContainText('No analysis');
    await page.goBack();
    await expect(page.locator('.history-panel')).toContainText('Reviewed synthetic');
    assert.equal(page.url(), inspectionUrl);
    await page.reload();
    await expect(page.locator('.case-id')).toContainText(selected.toUpperCase());
    await page.getByRole('link', { name: /Return to design review/ }).click();
    await expect(page).toHaveURL(`${base}/studio/#review?job=${a}`);
    await page.locator('[data-hook="review-vision-inspection"]').click();
    await expect(page.locator('.case-id')).toContainText(selected.toUpperCase());
    assert.deepEqual(await local.jobStore.getJob(a), originalJob);
    assert.deepEqual(await physicalReadiness(), readiness);
    assert.deepEqual(Buffer.from(await (await fetch(base + supplier.record)).arrayBuffer()), supplier.source);

    await page.goto(`${base}/studio/vision/?job=${b}&case=${selected}`);
    await expect(page.getByRole('alert')).toBeVisible();
    await expect(page.locator('#workspace-title')).toHaveCount(0);
    await expect(page.locator('.case-card')).toHaveCount(0);
    assert.equal((await fetch(`${base}/api/vision/v1/parts/quality_pass_bracket/revisions/B/cases/${selected}`)).status, 404);

    // A stopped worker leaves CAD navigation available. A new service restores the saved history.
    await local.visionService.dispose();
    assert.equal((await fetch(base + '/api/vision/health')).status, 503);
    await page.goto(`${base}/studio/#drawing`);
    await expect(page.locator('.drawing-workbench')).toBeVisible();
    await stop();
    await start();
    await page.goto(`${base}/studio/vision/?job=${a}&case=${selected}`);
    await expect(page.locator('.history-panel')).toContainText('Reviewed synthetic');
    assert.deepEqual(pageErrors, []);
  } finally { await page.close(); }
});

test('the 19 published M2 views reproduce the second-look simulation', async () => {
  const results = join(pkg, 'docs/evaluation/results');
  const replay = execFileSync(process.execPath, [join(results, 'review-risk.mjs')]);
  assert.deepEqual(replay, await readFile(join(results, 'review-risk.json')));
  const row = JSON.parse(replay).rows.find((item) => item.condition === 'original');
  assert.deepEqual([row.review, row.remaining], [34, 128]);
});

test('M2 import preserves RGB and the comparison remains separate from CAD evidence', { timeout: 60_000 }, async () => {
  const page = await browser.newPage({ locale: 'en-US' });
  page.setDefaultTimeout(15_000);
  try {
    await page.goto(base + '/studio/vision/');
    await page.getByRole('button', { name: 'New case' }).click();
    await page.getByLabel('Part ID').fill('M2-test');
    await page.getByLabel('Revision').fill('R2');
    await page.getByRole('button', { name: 'Create case' }).click();
    await expect(page.locator('#workspace-title')).toHaveText('M2-test');
    await page.locator('.m2-panel > summary').click();

    // Bottom-up BGR24 with asymmetrical corner pixels to catch flips and channel swaps.
    const rgb = Buffer.alloc(1024 * 1280 * 3, 240);
    const bmp = Buffer.alloc(54 + rgb.length, 0);
    bmp.write('BM');
    for (const [offset, value] of [[2, bmp.length], [10, 54], [14, 40], [18, 1024], [22, 1280]]) {
      bmp.writeUInt32LE(value, offset);
    }
    bmp.writeUInt16LE(1, 26);
    bmp.writeUInt16LE(24, 28);
    bmp.fill(240, 54);
    rgb.set([9, 37, 60], 0);
    bmp.set([60, 37, 9], 54 + 1279 * 1024 * 3);
    const input = page.getByLabel('Import M2 BMP');
    await input.setInputFiles({ name: 'bad.bmp', mimeType: 'image/bmp', buffer: bmp.subarray(0, 54) });
    await expect(page.getByRole('alert')).toContainText('M2 BODY');
    await input.setInputFiles({ name: 'unknown.bmp', mimeType: 'image/bmp', buffer: bmp });
    const run = page.getByRole('button', { name: 'Compare selected M2 photo' });
    await expect(run).toBeEnabled({ timeout: 25_000 });
    const caseId = new URL(page.url()).searchParams.get('case');
    const path = base + '/api/vision/cases/' + caseId;
    const snapshot = await (await fetch(path)).json();
    assert.equal(snapshot.images.length, 1);
    assert.equal(snapshot.images[0].pixel_sha256, sha(rgb));
    assert.equal(snapshot.images[0].source.original_filename, 'm2-' + sha(bmp) + '.png');
    await run.click();
    await expect(page.getByRole('alert')).toContainText('M2_MODEL_UNAVAILABLE');

    // Generate tiny synthetic forests inside the temporary registry only.
    execFileSync('uv', ['run', '--project', pkg, '--locked', 'python', '-c',
      'from test_m2_studio import save_model; from pathlib import Path; import os; save_model(Path(os.environ["MVS_DATA_DIR"]))'],
    { cwd: join(pkg, 'tests') });
    await run.click();
    await expect(page.locator('.m2-result')).toContainText('decision withheld');
    await page.getByRole('button', { name: '한국어' }).click();
    await expect(page.locator('.m2-result')).toContainText('자동 판정 보류');
    await page.locator('.m2-note > summary').click();
    const save = page.getByRole('button', { name: '검토 메모 JSON 다운로드' });
    await expect(save).toBeDisabled();
    await page.getByLabel('M2 검토자').fill('synthetic-reviewer');
    await page.getByRole('combobox', { name: '사진 판정', exact: true }).selectOption('needs_review');
    await page.getByLabel('사진 판정 근거').fill('No shaft in this synthetic control.');
    const [download] = await Promise.all([page.waitForEvent('download'), save.click()]);
    const note = JSON.parse(await readFile(await download.path(), 'utf8'));
    assert.equal(note.review.decision, 'needs_review');
    assert.equal(note.review.reviewer, 'synthetic-reviewer');
    assert.equal(note.comparison.protocol, 'm2-transfer-2.7.0');
    assert.equal(note.comparison.case_id, caseId);
    assert.equal(note.comparison.part_id, 'M2-test');
    assert.equal(note.comparison.cad_revision, 'R2');
    assert.equal(note.comparison.image_sha256, snapshot.images[0].sha256);
    assert.equal(note.comparison.pixel_sha256, sha(rgb));
    assert.equal(note.comparison.physical_evidence, false);
    assert.equal(note.comparison.route, 'needs_review');
    await page.route('**/m2-compare', (route) => route.fulfill({
      json: { ...note.comparison, pixel_sha256: '0'.repeat(64) },
    }));
    await page.getByRole('button', { name: '선택 사진으로 M2 비교' }).click();
    await expect(page.getByRole('alert')).toContainText('M2');
    await expect(page.locator('.m2-result')).toHaveCount(0);
    assert.deepEqual(await (await fetch(path)).json(), snapshot);
    assert.equal((await fetch(path + '/m2-compare?model=external', { method: 'POST' })).status, 404);
    await page.locator('.case-card').filter({ hasText: legacy.part_identity.part_id }).first().click();
    await expect(page.locator('.m2-result')).toHaveCount(0);
  } finally { await page.close(); }
});
