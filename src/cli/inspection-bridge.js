import { parseArgs } from 'node:util';

function bridgeOptions(args, required, optional = [], flags = []) {
  const options = {};
  for (const name of [...required, ...optional]) options[name] = { type: 'string' };
  for (const name of flags) options[name] = { type: 'boolean' };
  const { values, tokens } = parseArgs({ args, options, tokens: true });
  const seen = new Set();
  for (const token of tokens) {
    if (token.kind !== 'option') continue;
    if (seen.has(token.name)) throw new Error(`Repeated option --${token.name}.`);
    if (typeof token.value === 'string' && !token.value.trim()) {
      throw new Error(`--${token.name} requires a value.`);
    }
    seen.add(token.name);
  }
  for (const name of required) {
    if (!seen.has(name)) throw new Error(`Missing required option --${name}.`);
  }
  return values;
}

export async function runExportInspectionRequirements(args) {
  const values = bridgeOptions(args,
    ['config', 'drawing-intent', 'feature-catalog', 'traceability', 'samples', 'out-dir'],
    ['svg', 'manifest']);
  const { exportInspectionRequirements } = await import('../services/inspection-bridge/export-requirements-service.js');
  const result = await exportInspectionRequirements({
    configPath: values.config,
    drawingIntentPath: values['drawing-intent'],
    featureCatalogPath: values['feature-catalog'],
    traceabilityPath: values.traceability,
    svgPath: values.svg,
    manifestPath: values.manifest,
    samples: values.samples,
    outDir: values['out-dir'],
  });
  console.log(result.requirementsPath);
  console.log(result.bridgePath);
}

export async function runAnnotateInspectionSvg(args) {
  const values = bridgeOptions(args, ['svg', 'bridge', 'review', 'out'], [], ['highlight-pass']);
  const { annotateInspectionSvg } = await import('../services/inspection-bridge/annotate-svg-service.js');
  const result = await annotateInspectionSvg({
    svgPath: values.svg,
    bridgePath: values.bridge,
    reviewPath: values.review,
    outPath: values.out,
    highlightPass: values['highlight-pass'] === true,
  });
  console.log(result.svgPath);
  console.log(result.reportPath);
}
