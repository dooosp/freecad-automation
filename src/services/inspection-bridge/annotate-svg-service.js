import { createHash } from 'node:crypto';
import { readFileSync } from 'node:fs';
import { mkdir, readFile, realpath } from 'node:fs/promises';
import { basename, dirname, extname, join, resolve } from 'node:path';
import { isDeepStrictEqual } from 'node:util';
import Ajv2020 from 'ajv/dist/2020.js';
import { publishAtomicOutputSet } from '../../../lib/atomic-output-publication.js';
import { runPythonJsonScript } from '../../../lib/context-loader.js';
import { parseInspectionEvidenceJsonBytes } from '../../../lib/inspection-evidence-onboarding.js';

const projectRoot = resolve(import.meta.dirname, '../../..');
const bridgeSchema = JSON.parse(readFileSync(new URL('../../../schemas/traceability-bridge.schema.json', import.meta.url)));
const validateBridge = new Ajv2020().compile(bridgeSchema);
const parse = (bytes) => parseInspectionEvidenceJsonBytes(bytes, { requireCanonical: false });
const sha256 = (bytes) => createHash('sha256').update(bytes).digest('hex');

export async function annotateInspectionSvg({ svgPath, bridgePath, reviewPath, outPath, highlightPass = false }) {
  const target = resolve(outPath);
  if (extname(target).toLowerCase() !== '.svg') throw new Error('The annotated drawing output must be an SVG file.');
  const inputs = [svgPath, bridgePath, reviewPath, join(dirname(bridgePath), 'requirements.json')];
  const [svgBytes, bridgeBytes, reviewBytes, requirementsBytes] = await Promise.all(inputs.map((path) => readFile(path)));
  const bridge = parse(bridgeBytes);
  if (!validateBridge(bridge)) throw new Error('Invalid traceability bridge: ' + JSON.stringify(validateBridge.errors));
  const review = parse(reviewBytes);
  if (sha256(requirementsBytes) !== bridge.requirements_sha256 || review?.inputs?.requirements?.sha256 !== bridge.requirements_sha256) {
    throw new Error('The requirements SHA-256 does not match the bridge and review.');
  }
  if (sha256(svgBytes) !== bridge.inputs.svg.sha256 || svgBytes.length !== bridge.inputs.svg.size_bytes) {
    throw new Error('The selected SVG does not match the bridge SHA-256 and size.');
  }
  const spec = parse(requirementsBytes);
  const expected = { part: bridge.part, revision: bridge.revision,
    characteristics: bridge.characteristics.map(({ binding, ...requirement }) => requirement) };
  if (!isDeepStrictEqual(spec, expected) || !isDeepStrictEqual(review.requirements, spec)) {
    throw new Error('Bridge, requirements and reviewed specification disagree.');
  }
  const drawing = await runPythonJsonScript(projectRoot, 'src/services/inspection-bridge/annotate_drawing.py', {
    svg: new TextDecoder('utf-8', { fatal: true }).decode(svgBytes), bridge, review,
    highlight_pass: highlightPass, filename: basename(target),
  });

  const directory = dirname(target);
  await mkdir(directory, { recursive: true });
  const canonicalDirectory = await realpath(directory);
  const reportPath = join(directory, 'report.html');
  const outputFiles = [target, reportPath].map((path) => join(canonicalDirectory, basename(path)));
  const sourceFiles = await Promise.all(inputs.map((path) => realpath(path)));
  if (outputFiles.some((path) => sourceFiles.includes(path))) throw new Error('An annotation output would overwrite an input.');
  await publishAtomicOutputSet({ directory: canonicalDirectory, outputs: [
    { path: outputFiles[0], content: drawing.svg }, { path: outputFiles[1], content: drawing.html },
  ] });
  return { svgPath: target, reportPath };
}
