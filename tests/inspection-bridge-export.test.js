import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { spawnSync } from 'node:child_process';
import { link, mkdtemp, mkdir, readFile, realpath, rename, rm, stat, symlink, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join, resolve } from 'node:path';
import test from 'node:test';
import Ajv2020 from 'ajv/dist/2020.js';
import { buildArtifactManifest } from '../lib/artifact-manifest.js';
import { buildOutputManifest } from '../lib/output-manifest.js';
import { parseConfigText } from '../lib/config-schema.js';
import { exportInspectionRequirements } from '../src/services/inspection-bridge/export-requirements-service.js';
import { parseInspectionTolerance } from '../src/services/inspection-bridge/tolerance-parser.js';
import { pcbRuntimeInput } from './helpers/pcb-runtime-evidence.js';
import { standoffRuntimeInput } from './helpers/standoff-runtime-evidence.js';

const root = resolve(import.meta.dirname, '..');
const schema = JSON.parse(await readFile(join(root, 'schemas/traceability-bridge.schema.json'), 'utf8'));
const valid = new Ajv2020({ strict: false }).compile(schema);
const sha = (bytes) => createHash('sha256').update(bytes).digest('hex');
const asJson = (value) => JSON.stringify(value, null, 2) + '\n';
const limits = (targetMm, tolerance, unit = 'mm') => parseInspectionTolerance({ targetMm, tolerance, unit });

test('explicit deviations and bounded KS/ISO table positions preserve decimal boundaries', () => {
  for (const [target, tolerance, unit, lower, upper, resultUnit = unit] of [
    ['8.0', '±0.05', 'mm', '7.95', '8.05'],
    ['42.000000000000000001', '+0.10/-0.00', 'mm', '42.000000000000000001', '42.100000000000000001'],
    ['25.4', '±0.254', 'inch', '0.99', '1.01'],
    ['8', '±0.05', 'in', '7.95', '8.05', 'mm'],
    ['10', 'KS B 0401 H7', 'mm', '10', '10.015'],
    ['10', 'ISO 286-2 g6', 'mm', '9.986', '9.995'],
    ['10', 'KS B 0401 shaft H7/g6', 'mm', '9.986', '9.995'],
    ['10', 'ISO 286 K7', 'mm', '9.99', '10.005'],
    ['10', 'k6', 'mm', '10.001', '10.01'],
    ['25.4', '±0.001 inch', 'in', '0.999', '1.001'],
    ['25.4', '+0.1/-0.0 mm', 'mm', '25.4', '25.5'],
  ]) {
    assert.deepEqual(limits(target, tolerance, unit), { lower, upper, unit: resultUnit });
  }
  for (const [n, t] of [['8', ''], ['8', 'project default'], ['8', 'H7/g6'], ['0.5','H7'], ['501','H7'], ['8','H99'], ['8','+0.10'], ['8','±-0.1'], ['1e99999','±1']]) {
    assert.ok(limits(n,t).reason);
  }
});

async function fixture(t) {
  const dir = await realpath(await mkdtemp(join(tmpdir(), 'fcad-spec-export-')));
  t.after(() => rm(dir, { recursive: true, force: true }));
  const name = 'pcb_mount_plate';
  const file = (suffix) => join(dir, name + suffix);
  const options = { configPath: file('.toml'), drawingIntentPath: file('_drawing_intent.json'),
    featureCatalogPath: file('_feature_catalog.json'), traceabilityPath: file('_traceability.json'),
    samples: 'S1,S2', outDir: join(dir, 'spec') };
  const base = await readFile(join(root,'configs/examples/pcb_mount_plate.toml'), 'utf8');
  await writeFile(options.configPath, base + '\n[drawing.meta]\ndrawing_no = "PCB-MOUNT-PLATE-A"\n');
  const override = JSON.parse(await readFile(join(root,'configs/overrides/pcb_mount_plate_verified.json'),'utf8'));
  const pcb = pcbRuntimeInput(), stand = standoffRuntimeInput();
  const svg = pcb.svgContent.replace('<svg>', '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 300 220">').replace('</svg>', stand.svgContent.replace(/^<svg[^>]*>|<\/svg>$/g, '') + '</svg>')
    .replace('<text data-dim-id="STANDOFF_HEIGHT"', '<text data-annotation-id="stand-label" x="54.5" y="188" data-dim-id="STANDOFF_HEIGHT"')
    .replace('<text data-dim-id="CONNECTOR_SLOT_POSITION"', '<text data-annotation-id="slot-label" x="164.75" y="87" data-dim-id="CONNECTOR_SLOT_POSITION"');
  const entries = [...pcb.dimensionMap.plan_dimensions, ...stand.dimensionMap.plan_dimensions];
  const trace = { model_name: name, links: [...pcb.traceability.links,...stand.traceability.links],
    dimensions: entries.map(({dim_id,view,feature,value_mm}) => ({dim_id,view,feature,value_mm,rendered:true,status:'rendered'})) };
  const features = [...new Set(entries.flatMap(e => e.feature.split(',')))].map(feature_id => ({feature_id}));
  await writeFile(options.featureCatalogPath, asJson({artifact_type:'feature_catalog',config_name:name,features}));
  await writeFile(options.drawingIntentPath, asJson(override.drawing_intent));
  await writeFile(options.traceabilityPath, asJson(trace));
  await writeFile(file('_dimension_map.json'), asJson({plan_dimensions:entries}));
  await writeFile(file('_drawing.svg'), svg);
  return { dir, file, options, trace };
}

test('PCB requirements run through the independent reviewer with verified SVG identities', async (t) => {
  const f = await fixture(t);
  await producerManifests(f);
  const { options,dir,file } = f;
  const result = await exportInspectionRequirements(options);
  const { requirements, bridge } = result;
  assert.ok(valid(bridge), JSON.stringify(valid.errors));
  assert.deepEqual(Object.keys(requirements).sort(), ['characteristics','part','revision']);
  assert.equal(requirements.part, 'PCB-MOUNT-PLATE-A');
  assert.equal(requirements.revision,'A');
  assert.deepEqual(requirements.characteristics.map(c=>[c.id,c.lower,c.upper]), [
    ['cd-01','7.95','8.05'],['cd-02','41.9','42.1']]);
  assert.deepEqual(bridge.characteristics.map(c=>[c.binding.dimension_id,c.binding.view,c.binding.svg_annotation_id]),
    [['STANDOFF_HEIGHT','front','stand-label'],['CONNECTOR_SLOT_POSITION','top','slot-label']]);
  assert.equal(bridge.unresolved_dimensions.length,7);
  assert.equal(bridge.requirements_sha256,sha(await readFile(result.requirementsPath)));
  assert.equal(bridge.inputs.svg.sha256,sha(await readFile(file('_drawing.svg'))));
  assert.deepEqual(await readFile(result.bridgePath,'utf8'),asJson(bridge));
  const again=await exportInspectionRequirements(options);
  assert.deepEqual(again,result);
  const mapping=join(dir,'map.json'), measurements=join(dir,'supplier.csv');
  await writeFile(mapping,asJson(Object.fromEntries(['part','revision','lot','sample','characteristic','value','unit'].map(x=>[x,x]))));
  await writeFile(measurements,'part,revision,lot,sample,characteristic,value,unit\nPCB-MOUNT-PLATE-A,A,L1,S1,cd-01,7.95,mm\nPCB-MOUNT-PLATE-A,A,L1,S2,cd-01,8.051,mm\nPCB-MOUNT-PLATE-A,A,L1,S1,cd-02,42.1,mm\n');
  const out=join(dir,'review');
  const run=spawnSync('python3',['-m','incoming_inspection','review','--requirements',result.requirementsPath,'--mapping',mapping,'--measurements',measurements,'--supplier','Test','--lot','L1','--out',out],
    {encoding:'utf8',env:{...process.env,PYTHONPATH:join(root,'packages/incoming-inspection/src'),PYTHONDONTWRITEBYTECODE:'1'}});
  assert.equal(run.status,0,run.stderr);
  const review=JSON.parse(await readFile(join(out,'review.json'),'utf8'));
  assert.equal(review.inputs.requirements.sha256,bridge.requirements_sha256);
  assert.deepEqual(review.results.map(r=>r.computed_result),['in_tolerance','out_of_tolerance','in_tolerance','missing']);
});

test('original TOML and JSON numeric tokens and both inch policies survive the full service', async t => {
  const {options,file} = await fixture(t);
  await writeFile(options.configPath,
    'name="pcb_mount_plate"\n[product]\nrevision="A"\n[drawing]\nunits="inch"\n[quality]\ncritical_dimensions=[{id="PRECISE",name="precision",target_mm=8.0000000000000000001,tolerance="±0.05"},{id="IN",target_mm=25.4,tolerance="+0.254/-0.254"},{id="FIT",target_mm=10,tolerance="ISO 286 g6"},{id="SKIP",target_mm=1,tolerance="project default"}]\n');
  const toml=await exportInspectionRequirements(options);
  const values = toml.requirements.characteristics.map(c => [c.unit,c.lower,c.upper]);
  assert.deepEqual(values, [['mm','7.9500000000000000001','8.0500000000000000001'],['inch','0.99','1.01'],['mm','9.986','9.995']]);
  assert(toml.bridge.characteristics.every(c=>c.binding===null));
  assert.equal(toml.bridge.inputs.fit_table.sha256, sha(await readFile(join(root,'scripts/standards/ks_tables.json'))));
  assert(toml.bridge.unresolved_dimensions.some(d=>d.id==='SKIP' && d.reason==='unsupported_tolerance'));
  const jsonPath=file('.json');
  await writeFile(jsonPath,'{"name":"pcb_mount_plate","product":{"revision":"A"},"drawing":{"units":"inch"},"quality":{"critical_dimensions":[{"id":"PRECISE","target_mm":8.0000000000000000001,"tolerance":"±0.05"}]}}');
  const fromJson=await exportInspectionRequirements({...options,configPath:jsonPath});
  assert.deepEqual([fromJson.requirements.characteristics[0].lower,fromJson.requirements.characteristics[0].upper],values[0].slice(1));
});

test('invalid specification identity and unusable limits preserve the last published pair', async t => {
  const {options}=await fixture(t);
  const first=await exportInspectionRequirements(options);
  const checksums=async () => Promise.all([first.requirementsPath,first.bridgePath].map(async path=>sha(await readFile(path))));
  const before=await checksums();
  for (const samples of ['',[],['S1',' S1 '],'S1,,S2']) {
    await assert.rejects(exportInspectionRequirements({...options,samples}),/sample/i);
  }
  const raw=await readFile(options.configPath,'utf8');
  for (const [newText,reason] of [
    [raw.replace('revision = "A"','revision = ""'),/revision/i],
    [raw.replace('id = "cd-02"','id = " cd-01 "'),/duplicate/i],
    [raw.replace('±0.05','unspecified').replace('±0.10',''),/no exportable.*cd-01.*cd-02/i],
    [raw.replace('[drawing]','[drawing]\nunits="yard"'),/unsupported.*unit/i],
  ]) {
    await writeFile(options.configPath,newText);
    await assert.rejects(exportInspectionRequirements(options),reason);
    assert.deepEqual(await checksums(),before);
  }
});

test('unstated drawing identity, a missing feature or a conflicting runtime annotation cannot be rebound by value', async t => {
  const f = await fixture(t); const {options,file,trace}=f;
  const catalog=JSON.parse(await readFile(options.featureCatalogPath));
  catalog.features=catalog.features.filter(row=>row.feature_id!=='slot');
  await writeFile(options.featureCatalogPath,asJson(catalog));
  const raw=await readFile(options.configPath,'utf8');
  await writeFile(options.configPath,raw + '\n[[quality.critical_dimensions]]\nid="alternate"\nname="PCB stand-off height"\ntarget_mm=8\ntolerance="±0.01"\n');
  await producerManifests(f);
  const ambiguous=await exportInspectionRequirements(options);
  assert.equal(ambiguous.bridge.binding_provenance.status,'verified');
  assert(ambiguous.bridge.characteristics.every(c=>c.binding===null));
  await writeFile(options.configPath,raw);
  trace.links.find(l=>l.dim_id==='STANDOFF_HEIGHT').evidence.members.pop();
  await writeFile(options.traceabilityPath,asJson(trace));
  await producerManifests(f);
  const mismatched=await exportInspectionRequirements(options);
  assert.equal(mismatched.bridge.binding_provenance.status,'verified');
  assert(mismatched.bridge.characteristics.every(c=>c.binding===null));
  await rm(file('_dimension_map.json'));
  await rm(file('_drawing_artifact-manifest.json'));
  const withoutMap=await exportInspectionRequirements(options);
  assert(withoutMap.bridge.characteristics.every(c=>c.binding===null));
});

test('an output path that is also an input is never replaced', async t => {
  const {options}=await fixture(t);
  await mkdir(options.outDir);
  const alias=join(options.outDir,'requirements.json');
  const original=await readFile(options.featureCatalogPath);
  await writeFile(alias,original);
  await assert.rejects(exportInspectionRequirements({...options,featureCatalogPath:alias}),/overwrite an input/i);
  assert.deepEqual(await readFile(alias),original);
});

async function producerManifests(f) {
  const { options, file } = f;
  const source = parseConfigText(await readFile(options.configPath,'utf8'),options.configPath).parsed;
  const authored = { ...source, drawing_intent: JSON.parse(await readFile(options.drawingIntentPath)) };
  await writeFile(file('_authored_config.json'),asJson(authored));
  await writeFile(file('_effective_config.json'),asJson(authored));
  const runtimeDiagnostics = { available: false };
  const output = await buildOutputManifest({ projectRoot: root, command:'draw',commandArgs:[options.configPath],
    inputPath:options.configPath,status:'pass',runtimeDiagnostics,
    timings:{startedAt:'2026-01-05T10:00:00.000Z',finishedAt:'2026-01-05T10:00:02.000Z'},outputs:[
      {kind:'drawing.svg',path:file('_drawing.svg')},
      {kind:'drawing.authored-config-json',path:file('_authored_config.json')},
      {kind:'drawing.effective-config-json',path:file('_effective_config.json')},
      {kind:'drawing.intent-json',path:options.drawingIntentPath},
      {kind:'drawing.feature-catalog-json',path:options.featureCatalogPath},
    ] });
  const artifacts = await buildArtifactManifest({ projectRoot:root,interface:'cli',command:'draw',status:'succeeded',
    configPath:options.configPath,runtimeDiagnostics,timestamps:{finished_at:'2026-01-05T10:00:01.000Z'},artifacts:[
      {type:'drawing.svg',path:file('_drawing.svg')},
      {type:'draw.traceability',path:options.traceabilityPath},
      {type:'draw.dimension-map',path:file('_dimension_map.json')},
      {type:'config.effective',path:file('_effective_config.json')},
    ] });
  await writeFile(file('_drawing_manifest.json'),asJson(output));
  await writeFile(file('_drawing_artifact-manifest.json'),asJson(artifacts));
  return { output,artifacts };
}

test('producer receipts bind current bytes across directories and preserve relocated matching copies', async t => {
  const f=await fixture(t);
  const { options,file,dir }=f;
  const { output,artifacts }=await producerManifests(f);
  const first=await exportInspectionRequirements(options);
  assert.equal(first.bridge.characteristics[1].binding.dimension_id,'CONNECTOR_SLOT_POSITION');
  assert.equal(first.bridge.inputs.artifact_manifest.sha256,sha(asJson(artifacts)));
  const copied = join(dir,'copy');
  await mkdir(copied);
  const movedTrace=join(copied,'different-trace.json');
  const trace=await readFile(options.traceabilityPath);
  await writeFile(movedTrace,trace);
  const movedSvg=join(copied,'selected.svg');
  await writeFile(movedSvg,await readFile(file('_drawing.svg')));
  const args={...options,traceabilityPath:movedTrace,svgPath:movedSvg};
  assert.deepEqual((await exportInspectionRequirements(args)).bridge,first.bridge);
  await writeFile(movedTrace,Buffer.concat([trace,Buffer.from('\n')]));
  await assert.rejects(exportInspectionRequirements(args),/receipt mismatch.*traceability/i);
  await writeFile(movedTrace,trace);
  await writeFile(movedSvg,'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10"/>');
  await assert.rejects(exportInspectionRequirements(args),/receipt mismatch.*svg/i);
  for (const inputPath of [options.configPath,options.drawingIntentPath,options.featureCatalogPath,file('_dimension_map.json'),file('_authored_config.json')]) {
    const original=await readFile(inputPath);
    await writeFile(inputPath,Buffer.concat([original,Buffer.from('\n')]));
    await assert.rejects(exportInspectionRequirements(options),/receipt mismatch/i);
    await writeFile(inputPath,original);
  }
  const withoutIntent={...output,outputs:output.outputs.filter(o=>o.kind!=='drawing.intent-json')};
  await writeFile(file('_drawing_manifest.json'),asJson(withoutIntent));
  await assert.rejects(exportInspectionRequirements(options),/did not record.*drawing_intent/i);
  assert.equal(await readFile(first.bridgePath,'utf8'),asJson(first.bridge));
});

test('concurrent exports leave requirements and bridge from a single publication', async t => {
  const {options}=await fixture(t);
  const previous = await exportInspectionRequirements({ ...options, samples:'PRIOR' });
  const calls = await Promise.allSettled(['FIRST','SECOND','THIRD'].map(samples => exportInspectionRequirements({ ...options, samples })));
  const completed = [previous, ...calls.filter(r => r.status === 'fulfilled').map(r => r.value)];
  for (const result of calls.filter(r => r.status === 'rejected')) {
    assert.match(result.reason.message, /another inspection-plan publication|changed|ENOENT/i);
  }
  const requirements=await readFile(join(options.outDir,'requirements.json'));
  const bridge=JSON.parse(await readFile(join(options.outDir,'traceability_bridge.json')));
  assert.equal(sha(requirements),bridge.requirements_sha256);
  assert(completed.some(result => result.bridge.requirements_sha256 === bridge.requirements_sha256));
  assert.deepEqual(JSON.parse(requirements).characteristics,bridge.characteristics.map(({binding,...spec})=>spec));
  const retry = await exportInspectionRequirements({ ...options, samples: 'RETRY' });
  assert.deepEqual(retry.requirements.characteristics[0].samples, ['RETRY']);
});

test('an intent value rounded by CAD cannot certify a different exact inspection nominal', async t => {
  const f = await fixture(t); const {options}=f;
  const raw=await readFile(options.configPath,'utf8');
  await writeFile(options.configPath,raw.replace('target_mm = 8.0', 'target_mm = 8.00000000000000000001'));
  await producerManifests(f);
  const {bridge}=await exportInspectionRequirements(options);
  assert.equal(bridge.characteristics[0].lower,'7.95000000000000000001');
  assert.equal(bridge.characteristics[0].binding,null);
  assert.equal(bridge.characteristics[1].binding.dimension_id,'CONNECTOR_SLOT_POSITION');
});

test('staging a second output over a directory cannot partially replace requirements', async t => {
  const {options}=await fixture(t);
  await mkdir(options.outDir);
  const requirements=join(options.outDir,'requirements.json');
  await writeFile(requirements,'existing requirements');
  await mkdir(join(options.outDir,'traceability_bridge.json'));
  await assert.rejects(exportInspectionRequirements(options),/unsafe output target/i);
  assert.equal(await readFile(requirements,'utf8'),'existing requirements');
});

test('grouped features retain their measured label when the intent lists the same members in another order', async t => {
  const f = await fixture(t); const {options}=f;
  const intent=JSON.parse(await readFile(options.drawingIntentPath));
  const stand=intent.required_dimensions.find(row=>row.id==='STANDOFF_HEIGHT');
  stand.feature=stand.feature.split(',').reverse().join(',');
  await writeFile(options.drawingIntentPath,asJson(intent));
  await producerManifests(f);
  const {bridge}=await exportInspectionRequirements(options);
  assert.equal(bridge.characteristics[0].binding?.svg_annotation_id,'stand-label');
});

test('a second, unresolved claim to the same annotation makes the binding ambiguous', async t => {
  const f = await fixture(t); const {options,trace}=f;
  trace.links.push({dim_id:'STANDOFF_HEIGHT',source:'legacy',rendered:false,feature_id:null});
  await writeFile(options.traceabilityPath,asJson(trace));
  await producerManifests(f);
  const result=await exportInspectionRequirements(options);
  assert.equal(result.bridge.characteristics[0].binding,null);
  assert.equal(result.bridge.characteristics[1].binding.dimension_id,'CONNECTOR_SLOT_POSITION');
});

test('K7 uses verified ISO 286 hole bounds either side of each nominal threshold', () => {
  for (const [nominal, lower, upper] of [
    ['3','2.99','3'], ['3.001','2.992','3.004'],
    ['5.999','5.99','6.002'], ['6','5.991','6.003'], ['6.001','5.991','6.006'],
    ['9.999','9.989','10.004'], ['10','9.99','10.005'], ['10.001','9.989','10.007'],
    ['500','499.955','500.018'],
  ]) assert.deepEqual(limits(nominal,'ISO 286 K7'),{lower,upper,unit:'mm'});
  assert.deepEqual(limits('10','N7'),{lower:'9.981',upper:'9.996',unit:'mm'});
  assert.deepEqual(limits('10','P7'),{lower:'9.976',upper:'9.991',unit:'mm'});
  for (const spec of ['s6','H11','h11','d10','d11','p7','shaft H99/g6','hole H7/z99','shaft g6/g6','hole K7/H7']) {
    assert.ok(limits('10',spec).reason,spec);
  }
  assert.equal(limits('500.001','K7').reason,'fit_diameter_outside_table');
});

test('every supported fit band matches the independently extracted manufacturer limit chart', async () => {
  const scope = JSON.parse(await readFile(join(root,'src/services/inspection-bridge/verified-fit-scope.json')));
  const codes = [...scope.verified_bundled_classes, ...Object.keys(scope.verified_hole_upper_um_in_band_order)].sort();
  const micrometres = text => {
    const [integer, fraction = ''] = text.split('.');
    return Number(integer + fraction.padEnd(3, '0'));
  };
  const rows = [];
  for (const code of codes) {
    for (const diameter of scope.band_upper_mm) {
      const result = limits(String(diameter), code);
      rows.push([code, diameter, micrometres(result.lower) - diameter * 1000, micrometres(result.upper) - diameter * 1000]);
    }
  }
  assert.equal(rows.length,416);
  // SHA-256 of [class, nominal band end mm, lower deviation µm, upper deviation µm]
  // from MISUMI's published tables (sources in verified-fit-scope.json).
  assert.equal(sha(JSON.stringify(rows)), '2233c850d958a167d518df8aa35a2a27e6d7506b0e7f70044a9f415505d0569e');
});

test('the same model and SVG cannot locate revision B against revision A artifacts without connected receipts', async t => {
  const f = await fixture(t);
  const { options, file, dir } = f;
  const { output, artifacts } = await producerManifests(f);
  const verified = await exportInspectionRequirements(options);
  assert.deepEqual(verified.bridge.binding_provenance,{status:'verified',reason:'connected_draw_receipts'});
  const renamed = join(dir,'unclassified-producer.json');
  await rename(file('_drawing_artifact-manifest.json'),renamed);
  await rm(file('_drawing_manifest.json'));
  const original = await readFile(options.configPath, 'utf8');
  await writeFile(options.configPath,original.replace('revision = "A"','revision = "B"'));
  for (const opts of [options, {...options,manifestPath:renamed}]) {
    const result = await exportInspectionRequirements(opts);
    assert.equal(result.requirements.revision,'B');
    assert.equal(result.bridge.binding_provenance.status,'unverified');
    assert.ok(result.bridge.binding_provenance.reason);
    assert(result.bridge.characteristics.every(c=>c.binding===null && !/ · (front|top) · /.test(c.drawing_ref)));
    assert.equal(result.bridge.unresolved_dimensions.length,0,'stale drawing-only dimensions do not describe the new revision');
  }
  await writeFile(options.configPath,original);
  await writeFile(file('_drawing_manifest.json'),asJson(output));
  const incomplete = await exportInspectionRequirements(options);
  assert.equal(incomplete.bridge.binding_provenance.status,'unverified');
  assert(incomplete.bridge.characteristics.every(c=>c.binding===null));
  await writeFile(renamed,asJson({...artifacts,artifacts:artifacts.artifacts.filter(r=>r.type!=='config.effective')}));
  const unjoined = await exportInspectionRequirements({...options,manifestPath:renamed});
  assert.equal(unjoined.bridge.binding_provenance.status,'unverified','an identical SVG is an insufficient join on its own');
  const replayed = structuredClone(artifacts);
  replayed.timestamps.finished_at = '2026-02-05T10:00:01.000Z';
  await writeFile(renamed,asJson(replayed));
  const replay = await exportInspectionRequirements({...options,manifestPath:renamed});
  assert.equal(replay.bridge.binding_provenance.reason,'shared_draw_execution_unverified');
  assert(replay.bridge.characteristics.every(c=>c.binding===null));
  const wrongRun = structuredClone(artifacts);
  wrongRun.artifacts.find(r=>r.type==='config.effective').sha256='f'.repeat(64);
  await writeFile(renamed,asJson(wrongRun));
  await assert.rejects(exportInspectionRequirements({...options,manifestPath:renamed}),/receipt mismatch.*effective_config/i);
  // In one producer manifest all explicit sidecars can be directly hashed; no manifest join is necessary.
  for (const [type,kind] of [['draw.traceability','drawing.traceability-json'],['draw.dimension-map','drawing.dimension-map-json']]) {
    const a=artifacts.artifacts.find(r=>r.type===type);
    output.outputs.push({kind,path:a.path,sha256:a.sha256,size_bytes:a.size_bytes,exists:a.exists});
  }
  await writeFile(file('_drawing_manifest.json'),asJson(output));
  const direct=await exportInspectionRequirements(options);
  assert.equal(direct.bridge.binding_provenance.status,'verified');
  assert(direct.bridge.characteristics.every(c=>c.binding));
});

test('aliased existing output files cannot overwrite input bytes', async t => {
  for (const mode of ['link','symlink','case']) await t.test(mode,async sub => {
    const {options}=await fixture(sub);
    await mkdir(options.outDir);
    const target=join(options.outDir,'requirements.json');
    const alternate=join(options.outDir,mode==='case'?'REQUIREMENTS.JSON':'catalog-source.json');
    const bytes=await readFile(options.featureCatalogPath);
    await writeFile(alternate,bytes);
    if (mode==='case') {
      const file=await stat(target).catch(()=>null);
      if (!file) { sub.skip('filesystem distinguishes case'); return; }
    } else if (mode==='link') await link(alternate,target);
    else await symlink(alternate,target);
    await assert.rejects(exportInspectionRequirements({...options,featureCatalogPath:alternate}),/overwrite an input/);
    assert.deepEqual(await readFile(alternate),bytes);
  });
});
