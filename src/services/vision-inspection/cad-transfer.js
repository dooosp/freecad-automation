import { createHash } from 'node:crypto';
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { isDeepStrictEqual } from 'node:util';
import { readProofArtifactSnapshot } from '../jobs/job-store.js';
import { readVisionDesignSnapshot } from '../../server/vision-inspection-context.js';

const profile = JSON.parse(readFileSync(new URL(
  '../../../packages/vision-inspection/src/manufacturing_vision_studio/cad_fixture/profile.json',
  import.meta.url,
), 'utf8'));
const maxSourceBytes = 256 * 1024;
// Only descriptive fields can accompany the exact versioned shape/operation recipe.
const allowedKeys = new Set([
  ...Object.keys(profile.recipe), 'product', 'manufacturing', 'drawing', 'drawing_plan',
  'drawing_intent', 'export', 'standards', 'production', 'quality', 'standard', 'material',
  'process', 'batch_size',
]);

function transferError(code, message, statusCode = 422) {
  return Object.assign(new Error(message), { code, statusCode });
}

async function readManifest(jobStore, job) {
  const manifest = job.manifest;
  if (manifest?.manifest_type !== 'fcad.artifact-manifest' || manifest.status !== 'succeeded'
      || manifest.request_id !== job.id) {
    throw transferError('vision_manifest_unavailable', 'A completed CAD job manifest is required.');
  }
  const expected = Buffer.from(JSON.stringify(manifest, null, 2) + '\n');
  if (expected.length > maxSourceBytes) {
    throw transferError('vision_source_too_large', 'The CAD job manifest exceeds the transfer limit.');
  }
  const snapshot = await readProofArtifactSnapshot(
    join(jobStore.getJobDir(job.id), 'artifact-manifest.json'), jobStore.jobsDir, { maxBytes: maxSourceBytes },
  );
  if (!snapshot.bytes.equals(expected)) {
    throw transferError('vision_source_changed', 'The CAD manifest differs from the completed job.', 409);
  }
  return snapshot.bytes;
}

async function readTransfer(jobStore, jobId) {
  const job = await jobStore.getJob(jobId);
  if (job.id !== jobId) {
    throw transferError('vision_job_mismatch', 'The stored CAD job does not match the selected job.', 409);
  }
  const design = await readVisionDesignSnapshot(jobStore, job);
  if (!design) {
    throw transferError('vision_context_unavailable', 'The job requires a verified part and design revision.');
  }
  const manifest = await readManifest(jobStore, job);
  const document = JSON.parse(JSON.stringify(design.parsed));
  const supported = Object.keys(document).every(key => allowedKeys.has(key))
    && Object.entries(profile.recipe).every(([key, value]) => isDeepStrictEqual(document[key], value))
    && design.bytes.length <= maxSourceBytes;
  return {
    context: {
      job_id: job.id, part_id: design.part, cad_revision: design.revision,
      source_manifest_sha256: createHash('sha256').update(manifest).digest('hex'),
      config_sha256: design.sha256, supported,
    },
    design, manifest,
  };
}

export async function readVisionCadContext(jobStore, jobId) {
  return (await readTransfer(jobStore, jobId)).context;
}

export async function buildVisionCadTransfer(jobStore, jobId) {
  const { context, design, manifest } = await readTransfer(jobStore, jobId);
  if (!context.supported) {
    throw transferError('vision_reference_unsupported', 'This CAD recipe has no verified reference view.');
  }
  const { supported, ...identity } = context;
  return {
    ...identity, config_filename: 'config.' + design.format,
    config_base64: design.bytes.toString('base64'), source_manifest_base64: manifest.toString('base64'),
  };
}
