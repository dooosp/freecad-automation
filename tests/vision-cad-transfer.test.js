import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { link, mkdtemp, readFile, realpath, rename, rm, symlink, unlink, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { test } from 'node:test';
import { buildArtifactManifest } from '../lib/artifact-manifest.js';
import { parseConfigText } from '../lib/config-schema.js';
import { createJobStore } from '../src/services/jobs/job-store.js';
import { buildVisionCadTransfer, readVisionCadContext } from '../src/services/vision-inspection/cad-transfer.js';

const root = fileURLToPath(new URL('..', import.meta.url));
const bracket = await readFile(new URL('../configs/examples/quality_pass_bracket.toml', import.meta.url), 'utf8');
const digest = bytes => createHash('sha256').update(bytes).digest('hex');

async function completed(store, bytes, filename = 'source-config.toml', options = {}) {
  const job = await store.createJob({ type: 'report', config: { name: 'ignored-request-body' }, options });
  const path = await store.writeJobFile(job.id, 'inputs/' + filename, bytes);
  const manifest = await buildArtifactManifest({
    projectRoot: root, interface: 'api', command: 'report', jobType: 'report', status: 'succeeded',
    requestId: job.id, timestamps: { finished_at: '2026-12-01T00:00:00Z' },
    artifacts: [{ type: options.full_quality ? 'config.declared' : 'config.input', path, scope: 'internal' }],
  });
  await store.completeJob(job.id, {}, {}, {}, manifest);
  return { id: job.id, path, manifestPath: store.getJobPaths(job.id).manifest };
}

test('CAD transfers select the immutable manifest and original input for one qualified recipe', async (t) => {
  const dir = await realpath(await mkdtemp(join(tmpdir(), 'fcad-vision-transfer-')));
  t.after(() => rm(dir, { recursive: true, force: true }));
  const store = createJobStore({ jobsDir: dir });
  const source = bracket + '\n[product]\nrevision = "A"\n';
  const a = await completed(store, source);
  const transfer = await buildVisionCadTransfer(store, a.id);
  assert.equal(transfer.part_id, 'quality_pass_bracket');
  assert.equal(transfer.cad_revision, 'A');
  assert.equal(transfer.job_id, a.id);
  assert.equal(transfer.config_sha256, digest(Buffer.from(source)));
  assert.deepEqual(Buffer.from(transfer.config_base64, 'base64'), Buffer.from(source));
  assert.deepEqual(Buffer.from(transfer.source_manifest_base64, 'base64'), await readFile(a.manifestPath));
  assert.equal(transfer.source_manifest_sha256, digest(await readFile(a.manifestPath)));
  assert.deepEqual(transfer, await buildVisionCadTransfer(store, a.id));
  const config = parseConfigText(source, 'bracket.toml').parsed;
  config.product.revision = 'B';
  const b = await completed(store, JSON.stringify(config), 'declared.json', { full_quality: true });
  assert.equal((await readVisionCadContext(store, b.id)).cad_revision, 'B');
  // A valid completed job.json copied under another job ID must fail before any artifact lookup.
  const confused = { ...store, getJob: () => store.getJob(b.id), listArtifacts: () => assert.fail('wrong job artifact lookup') };
  for (const read of [readVisionCadContext, buildVisionCadTransfer]) {
    await assert.rejects(() => read(confused, a.id), { code: 'vision_job_mismatch' });
  }
  const override = await completed(store, JSON.stringify({ ...config, final: 'plate' }), 'source.json');
  const injected = await completed(store, JSON.stringify({ ...config, parts: [], assembly: {} }), 'source.json');
  for (const job of [override, injected]) {
    assert.equal((await readVisionCadContext(store, job.id)).supported, false);
    await assert.rejects(() => buildVisionCadTransfer(store, job.id), { code: 'vision_reference_unsupported' });
  }
  const hardlink = join(dir, 'manifest-copy.json');
  await link(b.manifestPath, hardlink);
  await assert.rejects(() => buildVisionCadTransfer(store, b.id), { code: 'artifact_proof_hardlink_rejected' });
  await unlink(hardlink);
  const viaAncestor = await completed(store, source);
  const originalDirectory = store.getJobDir(viaAncestor.id);
  const relocated = join(dir, 'relocated-job');
  await rename(originalDirectory, relocated);
  await symlink(relocated, originalDirectory);
  await assert.rejects(() => buildVisionCadTransfer(store, viaAncestor.id));
  config.shapes[1].position[0] += 1;
  const different = await completed(store, JSON.stringify(config), 'inline-config.json');
  assert.equal((await readVisionCadContext(store, different.id)).supported, false);
  await assert.rejects(() => buildVisionCadTransfer(store, different.id), { code: 'vision_reference_unsupported' });
  const missing = await completed(store, bracket);
  await assert.rejects(() => buildVisionCadTransfer(store, missing.id), { code: 'vision_context_unavailable' });
  await writeFile(a.manifestPath, '{}\n');
  await assert.rejects(() => buildVisionCadTransfer(store, a.id), { code: 'vision_source_changed' });
  await unlink(b.manifestPath);
  await symlink(a.manifestPath, b.manifestPath);
  await assert.rejects(() => buildVisionCadTransfer(store, b.id));
  await writeFile(different.path, JSON.stringify(config).replace('"B"', '"A"'));
  await assert.rejects(() => readVisionCadContext(store, different.id));
});
