import { createHash } from 'node:crypto';
import { spawnSync } from 'node:child_process';
import { constants, open } from 'node:fs/promises';
import { basename, dirname, extname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { isDeepStrictEqual } from 'node:util';
import { validateArtifactManifest } from '../../../lib/artifact-manifest.js';
import { parseConfigText } from '../../../lib/config-schema.js';
import { validateOutputManifest } from '../../../lib/output-manifest.js';
import { parseInspectionEvidenceJsonBytes } from '../../../lib/inspection-evidence-onboarding.js';

const decode = bytes => new TextDecoder('utf-8', { fatal: true }).decode(bytes);
export const digest = bytes => createHash('sha256').update(bytes).digest('hex');

async function readInput(path, optional = false) {
  let handle;
  try {
    handle = await open(path, constants.O_RDONLY | (constants.O_NONBLOCK || 0));
    const start = await handle.stat();
    if (!start.isFile()) throw new Error('Input must be a regular file: ' + path);
    const bytes = await handle.readFile();
    const end = await handle.stat();
    if (start.size !== bytes.length || start.mtimeMs !== end.mtimeMs || end.size !== bytes.length) {
      throw new Error('Drawing input changed while reading: ' + path);
    }
    return { path: resolve(path), bytes, receipt: { sha256: digest(bytes), size_bytes: bytes.length } };
  } catch (error) {
    if (optional && error.code === 'ENOENT') return null;
    throw error;
  } finally {
    await handle?.close();
  }
}

function json(snapshot) {
  return parseInspectionEvidenceJsonBytes(snapshot.bytes, { requireCanonical: false });
}

function verifyRecord(record, snapshot, label) {
  if (!snapshot || !record || record.exists === false || record.sha256 !== snapshot.receipt.sha256
      || record.size_bytes !== snapshot.receipt.size_bytes) {
    throw new Error('Producer receipt mismatch for ' + label);
  }
}

const types = {
  svg: [['drawing.svg'], ['drawing.svg']],
  drawing_intent: [['drawing.intent-json'], []],
  feature_catalog: [['drawing.feature-catalog-json'], []],
  traceability: [['draw.traceability', 'drawing.traceability-json'], ['draw.traceability']],
  dimension_map: [['draw.dimension-map', 'drawing.dimension-map-json'], ['draw.dimension-map']],
  authored_config: [['drawing.authored-config-json'], []],
  effective_config: [['drawing.effective-config-json'], ['config.effective']],
};

function validateProducer(snapshot) {
  const manifest = json(snapshot);
  const artifact = manifest.manifest_type === 'fcad.artifact-manifest';
  const validation = (artifact ? validateArtifactManifest : validateOutputManifest)(manifest);
  if (!validation.ok || manifest.command !== 'draw' || !(artifact ? ['succeeded'] : ['pass', 'warning']).includes(manifest.status)
      || manifest.errors?.length) {
    throw new Error('Expected a completed drawing producer manifest: ' + snapshot.path);
  }
  return { artifact, manifest, snapshot };
}

function recordFor(producer, name) {
  const { artifact, manifest } = producer;
  const kinds = types[name][artifact ? 1 : 0];
  const records = (artifact ? manifest.artifacts : manifest.outputs)
    .filter(row => kinds.includes(row?.[artifact ? 'type' : 'kind']));
  if (records.length > 1) throw new Error('Ambiguous producer records for ' + name);
  return records[0] ?? null;
}

function verifyProducer(producer, inputs) {
  if (!producer.artifact) {
    verifyRecord(producer.manifest.input, inputs.config, 'config');
    const sources = producer.manifest.effective_input?.sources;
    if (sources) {
      const configSources = sources.filter(s => s.role === 'config');
      if (configSources.length !== 1) throw new Error('Ambiguous drawing config receipt');
      verifyRecord(configSources[0], inputs.config, 'effective config source');
    }
  }
  const required = producer.artifact ? ['svg', 'traceability'] : ['svg', 'drawing_intent', 'feature_catalog'];
  if (producer.artifact && inputs.dimension_map) required.push('dimension_map');
  if (!producer.artifact && producer.manifest.effective_input) required.push('authored_config', 'effective_config');
  for (const name of Object.keys(types)) {
    const record = recordFor(producer, name);
    if (record) verifyRecord(record, inputs[name], name);
    else if (required.includes(name)) throw new Error('Drawing producer did not record ' + name + '.');
  }
}

function bindingProvenance(producers, inputs) {
  const unavailable = reason => ({ status: 'unverified', reason });
  const complete = { status: 'verified', reason: 'connected_draw_receipts' };
  const output = producers.find(p => !p.artifact);
  if (!output) return unavailable('config_bound_draw_manifest_missing');
  if (!inputs.dimension_map) return unavailable('dimension_map_missing');
  // verifyProducer already compared each typed record to the captured file's digest and length.
  if (recordFor(output, 'traceability') && recordFor(output, 'dimension_map')) return complete;
  const artifacts = producers.find(p => p.artifact);
  if (!artifacts) return unavailable('geometry_receipts_missing');
  if (!recordFor(output, 'effective_config') || !recordFor(artifacts, 'effective_config')) {
    return unavailable('shared_effective_config_receipt_missing');
  }
  // Both manifests have checked the same effective model, revision and SVG. Require the artifact
  // manifest's publication to fall inside this draw as well: repeated runs can export identical bytes.
  const start = Date.parse(output.manifest.timings?.started_at);
  const finish = Date.parse(output.manifest.timings?.finished_at);
  const published = Date.parse(artifacts.manifest.timestamps?.finished_at);
  if (![start, finish, published].every(Number.isFinite) || published < start || published > finish) {
    return unavailable('shared_draw_execution_unverified');
  }
  return complete;
}

function checkSpecificationIdentity(snapshot, config, label) {
  if (snapshot.name !== config.name || snapshot.product?.revision !== config.product?.revision
      || !isDeepStrictEqual(snapshot.quality?.critical_dimensions, config.quality?.critical_dimensions)) {
    throw new Error('Drawing ' + label + ' specification differs from the supplied config revision or critical dimensions.');
  }
}

function readNominalsAndLabels(config, svg) {
  const format = extname(config.path).toLowerCase() === '.json' ? 'json' : 'toml';
  const helper = fileURLToPath(new URL('./export_drawing_inputs.py', import.meta.url));
  const payload = JSON.stringify({ format, config: decode(config.bytes), svg });
  // Mirror the repository's interpreter search. A macOS system python3 may precede a newer installation.
  const candidates = [process.env.PYTHON, process.env.PYTHON3,
    ...(process.env.pythonLocation ? [join(process.env.pythonLocation, 'bin', 'python3')] : []),
    'python3', 'python', 'python3.14', 'python3.13', 'python3.12', 'python3.11'];
  for (const python of new Set(candidates.filter(Boolean))) {
    const result = spawnSync(python, [helper], {
      input: payload, encoding: 'utf8', maxBuffer: Math.max(1024 * 1024, Buffer.byteLength(payload) * 2),
      env: { ...process.env, PYTHONDONTWRITEBYTECODE: '1' },
    });
    if (result.error?.code === 'ENOENT' || result.status === 78) continue;
    if (result.error) throw result.error;
    if (result.status !== 0) throw new Error('Could not read drawing specification: ' + result.stderr.trim());
    return JSON.parse(result.stdout);
  }
  throw new Error('Set PYTHON to Python 3.11+ or an interpreter with tomli for exact TOML inspection limits.');
}

export async function readDrawingInputs({ configPath, drawingIntentPath, featureCatalogPath, traceabilityPath, svgPath, manifestPath }) {
  const requested = { config: configPath, drawing_intent: drawingIntentPath, feature_catalog: featureCatalogPath, traceability: traceabilityPath };
  const inputs = Object.fromEntries(await Promise.all(Object.entries(requested).map(async ([key, path]) => [key, await readInput(path)])));
  const config = extname(configPath).toLowerCase() === '.json'
    ? json(inputs.config)
    : structuredClone(parseConfigText(decode(inputs.config.bytes), configPath).parsed);
  const trace = json(inputs.traceability), catalog = json(inputs.feature_catalog), intent = json(inputs.drawing_intent);
  if (!Array.isArray(catalog.features) || !Array.isArray(trace.links) || !Array.isArray(intent.required_dimensions)) {
    throw new Error('Expected drawing intent dimensions, feature catalog features and traceability links.');
  }
  for (const name of [trace.model_name, catalog.config_name]) {
    if (name != null && name !== config.name) throw new Error('Drawing artifact model identity does not match config.');
  }
  if (catalog.artifact_type && catalog.artifact_type !== 'feature_catalog') throw new Error('Invalid feature catalog artifact type.');
  const stemFrom = (path, suffix) => basename(path).endsWith(suffix) ? basename(path).slice(0, -suffix.length) : null;
  const stem = stemFrom(traceabilityPath, '_traceability.json') || stemFrom(drawingIntentPath, '_drawing_intent.json')
    || (typeof config.name === 'string' ? basename(config.name) : null);
  if (!stem || stem === '.' || stem === '..') throw new Error('Cannot resolve the drawing output stem.');
  const directories = [...new Set([traceabilityPath, drawingIntentPath, featureCatalogPath, svgPath, manifestPath]
    .filter(Boolean).map(path => dirname(resolve(path))))];
  const candidates = new Map();
  if (manifestPath) candidates.set(resolve(manifestPath), false);
  for (const directory of directories) {
    for (const suffix of ['_drawing_manifest.json', '_drawing_artifact-manifest.json']) {
      const path = join(directory, stem + suffix);
      if (!candidates.has(path)) candidates.set(path, true);
    }
  }
  const producers = [];
  for (const [path, optional] of candidates) {
    const snapshot = await readInput(path, optional);
    if (!snapshot) continue;
    const producer = validateProducer(snapshot);
    const key = producer.artifact ? 'artifact_manifest' : 'output_manifest';
    if (inputs[key]) {
      if (inputs[key].receipt.sha256 !== snapshot.receipt.sha256) throw new Error('Ambiguous ' + key + ' for this drawing.');
      continue;
    }
    inputs[key] = snapshot;
    producers.push(producer);
  }

  const located = async (name, conventional, explicit) => {
    if (explicit) return readInput(explicit);
    for (const directory of directories) {
      const local = await readInput(join(directory, stem + conventional), true);
      if (local) return local;
    }
    for (const producer of producers) {
      const record = recordFor(producer, name);
      if (record?.path) {
        // Prefer a colocated exported copy. The digest is checked before its contents are used.
        const parent = dirname(producer.snapshot.path);
        const local = await readInput(join(parent, basename(record.path)), true);
        return local || readInput(resolve(parent, record.path));
      }
    }
    return null;
  };
  inputs.svg = await located('svg', '_drawing.svg', svgPath);
  if (!inputs.svg) throw new Error('Drawing SVG missing. Supply --svg or the original drawing output.');
  inputs.dimension_map = await located('dimension_map', '_dimension_map.json');
  const author = producers.find(p => recordFor(p, 'authored_config'));
  if (author) inputs.authored_config = await located('authored_config', '_authored_config.json');
  if (producers.some(p => recordFor(p, 'effective_config'))) {
    inputs.effective_config = await located('effective_config', '_effective_config.json');
  }
  for (const producer of producers) verifyProducer(producer, inputs);
  const provenance = bindingProvenance(producers, inputs);

  const recordedAuthor = inputs.authored_config ? json(inputs.authored_config) : null;
  if (recordedAuthor) checkSpecificationIdentity(recordedAuthor, config, 'authored');
  const effective = inputs.effective_config ? json(inputs.effective_config) : null;
  if (effective && provenance.status === 'verified') {
    checkSpecificationIdentity(effective, config, 'effective');
    if (recordedAuthor && (recordedAuthor.drawing?.meta?.drawing_no !== effective.drawing?.meta?.drawing_no
        || recordedAuthor.drawing?.units !== effective.drawing?.units)) {
      throw new Error('Drawing authored and effective drawing identity or units disagree.');
    }
  }
  const authored = provenance.status === 'verified' ? recordedAuthor || config : config;
  if (provenance.status === 'verified' && authored.drawing_intent && !isDeepStrictEqual(authored.drawing_intent, intent)) {
    throw new Error('Drawing intent differs from the supplied drawing configuration.');
  }
  const svg = decode(inputs.svg.bytes);
  return { config, authored, trace, catalog, intent, svg, provenance,
    dimensionMap: inputs.dimension_map ? json(inputs.dimension_map) : null,
    inputs: Object.fromEntries(Object.entries(inputs).filter(([,v]) => v)),
    ...readNominalsAndLabels(inputs.config, svg) };
}
