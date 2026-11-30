import { readFileSync } from 'node:fs';
import { mkdir, realpath } from 'node:fs/promises';
import { join, resolve } from 'node:path';
import Ajv2020 from 'ajv/dist/2020.js';
import { publishAtomicOutputSet } from '../../../lib/atomic-output-publication.js';
import { drawingBindingResolver, matchingIntent } from './drawing-bindings.js';
import { digest, readDrawingInputs } from './drawing-inputs.js';
import { assertDistinctOutputs } from './output-aliases.js';
import { fitCallout, fitTableReceipt, fitVerificationReceipt, parseInspectionTolerance } from './tolerance-parser.js';

const schema = JSON.parse(readFileSync(new URL('../../../schemas/traceability-bridge.schema.json', import.meta.url), 'utf8'));
const validateBridge = new Ajv2020({ strict: false }).compile(schema);

function text(value, name) {
  if (typeof value !== 'string' || !value.trim()) throw new Error(name + ' must be a nonempty string.');
  return value.trim();
}

function uniqueIds(values, name) {
  if (new Set(values).size !== values.length) throw new Error('Duplicate ' + name + ' IDs.');
}

function sampleIds(raw) {
  const values = typeof raw === 'string' ? raw.split(',') : raw;
  if (!Array.isArray(values) || !values.length) throw new Error('Supply at least one sample ID.');
  const ids = values.map(v => text(v, 'Sample ID'));
  uniqueIds(ids, 'sample');
  return ids;
}

function buildSpecifications(drawing, samples) {
  const { config, authored, intent, nominals } = drawing;
  const drawingNo = authored.drawing?.meta?.drawing_no;
  const part = text(typeof drawingNo === 'string' && !drawingNo.trim() ? config.name : drawingNo ?? config.name,
    'Drawing number or config name').replace(/\s+/g, ' ');
  const revision = text(config.product?.revision, 'Product revision');
  const unit = text(authored.drawing?.units ?? 'mm', 'Drawing units').toLowerCase();
  if (!['mm', 'inch', 'in'].includes(unit)) throw new Error('Unsupported drawing units: ' + unit);
  const criticals = config.quality?.critical_dimensions;
  if (!Array.isArray(criticals) || !criticals.length) throw new Error('No source critical dimensions.');
  uniqueIds(criticals.map(c => text(c?.id, 'Critical dimension ID')), 'critical dimension');
  const attested = drawing.provenance.status === 'verified';
  const dimensions = attested ? intent.required_dimensions : config.drawing_intent?.required_dimensions || [];
  uniqueIds(dimensions.map(d => text(d?.id, 'Drawing dimension ID')), 'drawing dimension');
  const matches = criticals.map(c => matchingIntent(c, dimensions));
  const resolveBinding = attested ? drawingBindingResolver(drawing) : () => null;
  const characteristics = [];
  const unresolved = [];
  const linked = new Set(matches.filter(Boolean));
  for (const [index, critical] of criticals.entries()) {
    const id = critical.id.trim();
    const name = typeof critical.name === 'string' && critical.name.trim() ? critical.name.trim() : id;
    const range = parseInspectionTolerance({ targetMm: nominals[index], tolerance: critical.tolerance, unit });
    if (range.reason) {
      unresolved.push({ id, name, reason: range.reason });
      continue;
    }
    const match = matches[index];
    const binding = match && matches.filter(m => m === match).length === 1 ? resolveBinding(match, nominals[index]) : null;
    const drawingRef = [part, binding?.view, id, name].filter(Boolean).join(' · ');
    characteristics.push({ id, drawing_ref: drawingRef, ...range, samples, binding });
  }
  for (const d of dimensions) {
    if (!linked.has(d) && !criticals.some(c => c.id.trim() === d.id)) {
      unresolved.push({ id: d.id, name: d.label || d.id, reason: 'no_source_critical_tolerance' });
    }
  }
  if (!characteristics.length) {
    throw new Error('No exportable inspection characteristics: ' + unresolved.map(d => d.id + ' (' + d.reason + ')').join(', '));
  }
  const requirements = { part, revision, characteristics: characteristics.map(({ binding, ...row }) => row) };
  return { requirements, characteristics, unresolved };
}

export async function exportInspectionRequirements(options) {
  const samples = sampleIds(options.samples);
  for (const key of ['configPath', 'drawingIntentPath', 'featureCatalogPath', 'traceabilityPath', 'outDir']) text(options[key], key);
  const drawing = await readDrawingInputs(options);
  const { requirements, characteristics, unresolved } = buildSpecifications(drawing, samples);
  const bytes = value => Buffer.from(JSON.stringify(value, null, 2) + '\n');
  const requirementsBytes = bytes(requirements);
  const bridge = {
    schema_version: 1, artifact_type: 'inspection_specification_bridge',
    part: requirements.part, revision: requirements.revision,
    requirements_file: 'requirements.json', requirements_sha256: digest(requirementsBytes),
    inputs: {
      ...Object.fromEntries(Object.entries(drawing.inputs).map(([key, source]) => [key, source.receipt])),
      ...(drawing.config.quality.critical_dimensions.some(c => fitCallout(c.tolerance)) ? { fit_table: fitTableReceipt, fit_verification: fitVerificationReceipt } : {}),
    },
    binding_provenance: drawing.provenance,
    characteristics, unresolved_dimensions: unresolved,
  };
  if (!validateBridge(bridge)) throw new Error('Invalid traceability bridge: ' + JSON.stringify(validateBridge.errors));
  const directory = resolve(options.outDir);
  await mkdir(directory, { recursive: true });
  const canonical = await realpath(directory);
  const requirementsPath = join(canonical, 'requirements.json'), bridgePath = join(canonical, 'traceability_bridge.json');
  await assertDistinctOutputs(Object.values(drawing.inputs).map(s => s.path), [requirementsPath, bridgePath]);
  await publishAtomicOutputSet({ directory: canonical, outputs: [
    { path: requirementsPath, content: requirementsBytes }, { path: bridgePath, content: bytes(bridge) },
  ] });
  return { requirementsPath, bridgePath, requirements, bridge };
}
