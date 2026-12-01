import { parseConfigText } from '../../lib/config-schema.js';
import { REVISION_LINEAGE_MAX_CONFIG_BYTES } from '../../lib/revision-lineage-contract.js';

// Matches the part and design-revision identifiers accepted by the Vision registry.
const identifier = /^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$/;

export async function readVisionDesignSnapshot(jobStore, job) {
  if (job.status !== 'succeeded'
      || job.request?.options?.studio?.config_rehydration === 'readiness_report'
      || (!job.request?.config && !job.request?.config_path)) return null;
  const artifacts = await jobStore.listArtifacts(job.id);
  // Full-quality reports prepare a second configuration for the CAD runtime.
  const type = job.type === 'report' && job.request.options?.full_quality === true
    ? 'config.declared' : 'config.input';
  const inputs = artifacts.filter((item) => item.type === type);
  if (inputs.length !== 1) return null;
  const [input] = inputs;
  if (!input.registered_sha256 || input.registered_size_bytes !== input.current_size_bytes
      || input.registered_size_bytes > REVISION_LINEAGE_MAX_CONFIG_BYTES) return null;

  const snapshot = await jobStore.readVerifiedArtifactSnapshot(job.id, input.id, {
    expectedBinding: {
      job_id: job.id,
      artifact_id: input.id,
      path: input.path,
      sha256: input.registered_sha256,
      size_bytes: input.registered_size_bytes,
    },
  });
  const bytes = snapshot.readDetachedBytes();
  const { parsed, format } = parseConfigText(bytes.toString('utf8'), input.file_name);
  const part = parsed?.name;
  const revision = parsed?.product?.revision;
  if (typeof part !== 'string' || !identifier.test(part)
      || typeof revision !== 'string' || !identifier.test(revision)) return null;

  return { bytes, parsed, format, sha256: snapshot.sha256, part, revision };
}

export async function readVisionInspectionContext(jobStore, job) {
  const design = await readVisionDesignSnapshot(jobStore, job);
  if (!design) return null;
  const { part, revision } = design;
  return {
    job_id: job.id,
    config_sha256: design.sha256,
    part_identity: { part_id: part, cad_revision: revision },
    vision_api_path: `/api/v1/parts/${encodeURIComponent(part)}/revisions/${encodeURIComponent(revision)}/cases`,
  };
}
