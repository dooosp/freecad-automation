import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import { createHash } from 'node:crypto';
import { link, mkdtemp, mkdir, readFile, readdir, rm, stat, symlink, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';
import test from 'node:test';

const ROOT = fileURLToPath(new URL('../', import.meta.url));
const PY_SRC = join(ROOT, 'packages/incoming-inspection/src');
const svg = '<svg xmlns="http://www.w3.org/2000/svg" width="210mm" height="100mm" viewBox="-5 -5 420 200"><g id="drawing-view-front" transform="translate(100,40)"><g class="dimensions-front plan-dimensions-front" transform="scale(2)"><text data-annotation-id="height-label" data-dim-id="STANDOFF_HEIGHT" data-feature-id="posts" x="10" y="5" font-size="2" transform="rotate(-90 10 5)">8</text></g></g></svg>';
const digest = (bytes) => createHash('sha256').update(bytes).digest('hex');
const receipt = (bytes) => ({ sha256: digest(bytes), size_bytes: Buffer.byteLength(bytes) });
const writeJson = (path, value) => writeFile(path, JSON.stringify(value, null, 2));
const readJson = async (path) => JSON.parse(await readFile(path, 'utf8'));

async function fixture(t) {
  const root = await mkdtemp(join(tmpdir(), 'fcad-inspection-annotate-'));
  t.after(() => rm(root, { recursive: true, force: true }));
  const svgPath = join(root, 'part.svg');
  const bridgePath = join(root, 'traceability_bridge.json');
  const requirementsPath = join(root, 'requirements.json');
  const reviewDir = join(root, 'review');
  const reviewPath = join(reviewDir, 'review.json');
  const outPath = join(reviewDir, 'annotated.svg');
  const characteristics = [
    { id: 'height', drawing_ref: 'Board · front · height', unit: 'mm', lower: '7.95', upper: '8.05', samples: ['S1', 'S2', 'S3', 'S4', 'S5'] },
    { id: 'unbound', drawing_ref: 'Gap <&>', unit: 'mm', lower: '9', upper: '11', samples: ['Q1'] },
  ];
  const requirements = { part: 'Board', revision: 'A', characteristics };
  await writeFile(svgPath, svg);
  await writeJson(requirementsPath, requirements);
  const dummy = receipt('fixture');
  const bridge = {
    schema_version: 1, artifact_type: 'inspection_specification_bridge', part: 'Board', revision: 'A',
    requirements_file: 'requirements.json', requirements_sha256: digest(await readFile(requirementsPath)),
    binding_provenance: { status: 'verified', reason: 'connected_draw_receipts' },
    inputs: { config: dummy, drawing_intent: dummy, feature_catalog: dummy, traceability: dummy,
      output_manifest: dummy, dimension_map: dummy, svg: receipt(svg) },
    characteristics: [
      { ...characteristics[0], binding: { dimension_id: 'STANDOFF_HEIGHT', view: 'front', feature_id: 'posts', svg_element_id: null, svg_annotation_id: 'height-label', bbox: null } },
      { ...characteristics[1], binding: null },
    ], unresolved_dimensions: [],
  };
  await writeJson(bridgePath, bridge);
  const fields = ['part', 'revision', 'lot', 'sample', 'characteristic', 'value', 'unit', 'supplier_result'];
  const mappingPath = join(root, 'mapping.json'), csvPath = join(root, 'data.csv');
  await writeJson(mappingPath, Object.fromEntries(fields.map((name) => [name, name])));
  const csv = ['S1,height,8,mm,pass', 'S2,height,8.12,mm,pass', 'S3,height,8,mm,fail',
    'S5,height,N/A,mm,', 'Q1,unbound,9.4,mm,', 'X,OTHER<&>,3,mm,'];
  await writeFile(csvPath, [fields.join(','), ...csv.map((row) => 'Board,A,L,' + row)].join('\n'));
  execFileSync('python3', ['-B', '-m', 'incoming_inspection', 'review', '--requirements', requirementsPath,
    '--mapping', mappingPath, '--measurements', csvPath, '--supplier', 'Vendor<&>', '--lot', 'L', '--out', reviewDir],
  { cwd: ROOT, env: { ...process.env, PYTHONPATH: PY_SRC } });
  const { annotateInspectionSvg } = await import('../src/services/inspection-bridge/annotate-svg-service.js');
  return { root, svgPath, bridgePath, reviewPath, outPath, requirementsPath, bridge, requirements,
    annotate: (extra = {}) => annotateInspectionSvg({ svgPath, bridgePath, reviewPath, outPath, ...extra }) };
}

test('renders review v1 discrepancies, missing and unevaluable samples, and unmatched source rows', async (t) => {
  const f = await fixture(t);
  f.bridge.unresolved_dimensions.push({ id: 'width', name: 'Plate width', reason: 'no_source_critical_tolerance' });
  await writeJson(f.bridgePath, f.bridge);
  const { svgPath, reportPath } = await f.annotate();
  const annotated = await readFile(svgPath, 'utf8'), html = await readFile(reportPath, 'utf8');
  assert.equal(svgPath, f.outPath);
  assert.match(reportPath, /report\.html$/);
  assert.equal(await readFile(f.svgPath, 'utf8'), svg);
  assert.match(annotated, /NG · S2.*8\.12/);
  assert.match(annotated, /DISCREPANCY · S3/);
  assert.match(annotated, /MISSING · S4/);
  assert.match(annotated, /UNDETERMINED · S5/);
  assert.match(annotated, /No inspection limit · width/);
  assert.match(html, /<td>width<\/td><td>—<\/td><td>NO INSPECTION LIMIT<\/td><td>—<\/td>/);
  assert.match(annotated, /stroke-dasharray/);
  assert.doesNotMatch(annotated, /PASS · S1/);
  assert.match(annotated, /OTHER&lt;&amp;&gt;/);
  assert.match(html, /supplier_result_mismatch/);
  assert.match(html, /unknown_characteristic/);
  assert.match(html, /Vendor&lt;&amp;&gt;/);
  assert.match(html, /unbound/);
  const withPass = await f.annotate({ highlightPass: true });
  const passSvg = await readFile(withPass.svgPath, 'utf8');
  assert.match(passSvg, /PASS · S1/);
  assert.match(passSvg, /data-inspection-check=/);
  const check = JSON.parse(execFileSync('python3', ['-c', [
    'import json,sys,xml.etree.ElementTree as ET',
    'root=ET.parse(sys.argv[1]).getroot(); ns={"s":"http://www.w3.org/2000/svg"}',
    'source=root.find("s:svg",ns); lbl=source.find(".//s:text",ns)',
    'box=root.find(".//s:rect[@data-inspection-outline]",ns)',
    'print(json.dumps([source.get("viewBox"),lbl.text,lbl.get("transform"),float(box.get("x")),float(box.get("y"))]))',
  ].join('\n'), withPass.svgPath], { encoding: 'utf8' }));
  assert.deepEqual(check.slice(0,3), ['-5 -5 420 200', '8', 'rotate(-90 10 5)']);
  assert.ok(check[3] > 110 && check[3] < 121 && check[4] > 37 && check[4] < 51, 'outline must use transformed sheet coordinates');
});

test('missing, invisible and ambiguous labels are listed without placing an outline on another dimension', async (t) => {
  const f = await fixture(t);
  const text = svg.match(/<text\b[^>]+>8<\/text>/)[0];
  for (const changedDrawing of [svg.replace(text, text + text), svg.replace(text, ''),
    svg.replace('<g id="drawing-view-front"', '<g style="display: none !important" id="drawing-view-front"'),
    svg.replace('>8</text>', '><tspan x="175" y="112">8</tspan></text>'),
    svg.replace('<g id="drawing-view-front"', '<style>.sheet-hidden { display: none }</style><g class="sheet-hidden" id="drawing-view-front"'),
    svg.replace('font-size="2"', 'font-size="2" opacity="0%"'),
    svg.replace('font-size="2"', 'font-size="2" dx="52"')]) {
    await writeFile(f.svgPath, changedDrawing);
    await writeJson(f.bridgePath, { ...f.bridge, inputs: { ...f.bridge.inputs, svg: receipt(changedDrawing) } });
    const result = await f.annotate();
    const annotated = await readFile(result.svgPath, 'utf8');
    assert.doesNotMatch(annotated, /data-inspection-outline=/);
    assert.match(annotated, /Unmapped · height/);
  }
  const plainTextRun = svg.replace('>8</text>', '><tspan>8</tspan></text>');
  await writeFile(f.svgPath, plainTextRun);
  await writeJson(f.bridgePath, { ...f.bridge, inputs: { ...f.bridge.inputs, svg: receipt(plainTextRun) } });
  const result = await f.annotate();
  assert.match(await readFile(result.svgPath, 'utf8'), /data-inspection-outline=/);
});

test('reads the M6 XLSX supplier review and rejects disconnected worksheet or merged-cell evidence', async (t) => {
  const f = await fixture(t);
  const review = await readJson(join(ROOT, 'tests/fixtures/inspection-bridge/worksheet-supplier.synthetic.review.json'));
  await writeJson(f.reviewPath, review);
  const args = [join(ROOT, 'bin/fcad.js'), 'annotate-inspection-svg', '--bridge', f.bridgePath, '--review',
    f.reviewPath, '--svg', f.svgPath, '--out', f.outPath];
  execFileSync(process.execPath, args);
  const html = await readFile(join(f.root, 'review/report.html'), 'utf8');
  assert.match(html, /Readings/);
  assert.match(html, /8\.12 mm/);
  assert.equal(review.supplier_source, 'xlsx');
  for (const mutate of [
    (r) => { delete r.source.worksheet; },
    (r) => { r.inputs.measurements.path = 'inputs/measurements.csv'; },
    (r) => { r.source.rows[1].merged_from.A = 'A2'; },
    (r) => { delete r.source.worksheet.mapped_columns.supplier; },
    (r) => { r.source.worksheet.header_row = 3; },
  ]) {
    const invalid = structuredClone(review);
    mutate(invalid);
    await writeJson(f.reviewPath, invalid);
    await assert.rejects(f.annotate(), /worksheet|XLSX/i);
    assert.equal(await readFile(join(f.root, 'review/report.html'), 'utf8'), html);
  }
});

test('protects source and companion files that alias the output names', async (t) => {
  const f = await fixture(t);
  const caseAlias = join(f.root, 'PART.SVG');
  if (await stat(caseAlias).then(() => true, () => false)) {
    await assert.rejects(f.annotate({ outPath: caseAlias }));
    assert.equal(await readFile(f.svgPath, 'utf8'), svg);
  }
  const report = join(f.root, 'review/report.html');
  await link(f.svgPath, report);
  await assert.rejects(f.annotate());
  assert.equal(await readFile(f.svgPath, 'utf8'), svg);
  await assert.rejects(readFile(f.outPath), { code: 'ENOENT' });
  await rm(report);
  await writeFile(report, 'previous outputs');
  await link(report, f.outPath);
  await assert.rejects(f.annotate());
  assert.equal(await readFile(f.outPath, 'utf8'), 'previous outputs');
});

test('rejects digest, identity and pair-coverage changes before publishing either output', async (t) => {
  const f = await fixture(t);
  const review = await readJson(f.reviewPath);
  for (const mutate of [
    (r) => { r.inputs.requirements.sha256 = '0'.repeat(64); },
    (r) => { r.identity.revision = 'B'; },
    (r) => { r.results.pop(); },
    (r) => { r.results.push(r.results[0]); },
    (r) => { r.results[0].drawing_ref = 'Another drawing'; },
  ]) {
    const changed = structuredClone(review);
    mutate(changed);
    await writeJson(f.reviewPath, changed);
    await assert.rejects(f.annotate());
  }
  await writeJson(f.reviewPath, review);
  await writeFile(f.requirementsPath, JSON.stringify(f.requirements));
  await assert.rejects(f.annotate(), /requirements/i);
  await writeJson(f.requirementsPath, f.requirements);
  await writeFile(f.svgPath, svg + '\n');
  await assert.rejects(f.annotate(), /SVG/i);
  assert.deepEqual((await readdir(join(f.root, 'review'))).sort(), ['inputs', 'review.html', 'review.json']);
});

test('never overwrites an input or publishes only one member of the output pair', async (t) => {
  const f = await fixture(t);
  await assert.rejects(f.annotate({ outPath: f.svgPath }));
  const linked = join(f.root, 'alias.svg');
  await symlink(f.svgPath, linked);
  await assert.rejects(f.annotate({ outPath: linked }));
  assert.equal(await readFile(f.svgPath, 'utf8'), svg);
  await mkdir(join(f.root, 'review/report.html'));
  await assert.rejects(f.annotate());
  await assert.rejects(readFile(f.outPath), { code: 'ENOENT' });
});
