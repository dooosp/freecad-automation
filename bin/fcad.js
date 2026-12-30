#!/usr/bin/env node

import { createHash } from 'node:crypto';
import { basename, resolve, join, dirname, extname, parse, sep } from 'node:path';
import { existsSync, mkdirSync, readFileSync, realpathSync, writeFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { writeRetrofitReport } from '../src/cli/retrofit-check.js';
import { runAnnotateInspectionSvg, runExportInspectionRequirements } from '../src/cli/inspection-bridge.js';
import {
  buildArtifactManifest,
  createManifestPath,
  writeArtifactManifest,
} from '../lib/artifact-manifest.js';
import { deepMerge } from '../lib/config-loader.js';
import { canonicalizeInspectionPlan } from '../lib/inspection-plan-contract.js';
import {
  loadConfigWithDiagnostics,
  migrateConfigDocument,
  readRawConfigFile,
  serializeConfig,
  validateConfigDocument,
} from '../lib/config-schema.js';
import {
  C_ARTIFACT_SCHEMA_VERSION,
  assertValidCArtifact,
  getCCommandContract,
} from '../lib/c-artifact-schema.js';
import {
  artifactPathFor,
  deriveArtifactStem,
  readJsonFile,
  readJsonIfExists,
  runPythonJsonScript,
  writeValidatedCArtifact,
  writeValidatedJsonArtifact,
  writeJsonFile,
} from '../lib/context-loader.js';
import {
  buildAfArtifactContractFromDocument,
  validateDocsManifestAgainstReadiness,
} from '../lib/af-execution-contract.js';
import {
  ArtifactSchemaValidationError,
  assertValidDArtifact,
  buildSourceArtifactRef,
  D_ANALYSIS_VERSION,
  D_ARTIFACT_SCHEMA_VERSION,
} from '../lib/d-artifact-schema.js';
import { parseInspectionEvidenceJsonBytes } from '../lib/inspection-evidence-onboarding.js';
import { resolveModelAnalysisInputs } from '../lib/model-analysis.js';
import {
  buildOutputManifest,
  collectRepoContext,
  createOutputManifestPath,
  writeOutputManifest,
} from '../lib/output-manifest.js';
import { runScript } from '../lib/runner.js';
import { hasFreeCADRuntime } from '../lib/paths.js';
import { readRevisionLineageFileSnapshot } from '../lib/revision-lineage-contract.js';
import {
  buildModelRuntimeDiagnostic,
  defaultMetadataFallbackHint,
  runtimeDiagnosticsToWarnings,
} from '../lib/runtime-diagnostics.js';
import { printRuntimeDiagnostics } from '../scripts/check-runtime.js';
import { parseCliArgs } from '../src/cli/args.js';
import { dispatchCliCommand, listDispatchableCliCommandNames } from '../src/cli/dispatch.js';
import {
  createArtifactPaths,
  createCliPathHelpers,
  createRunWithCliStderr,
  installCliStreamErrorHandlers,
  nowIso,
  siblingArtifactPath,
  stemFromContext,
} from '../src/cli/helpers.js';
import { createCliOptionValidators } from '../src/cli/options.js';
import {
  buildDrawLinkedArtifactsFromSvg,
  createCliOutputArtifactHelpers,
  createOutputEntry,
  createOutputEntriesFromExports,
  createOutputEntriesFromPartFiles,
} from '../src/cli/output-artifacts.js';
import {
  createDfmService,
  createCostService,
  isBrepDfmModelPath,
  runFem as runFemService,
  runTolerance as runToleranceService,
} from '../src/api/analysis.js';
import { runDesignTask } from '../src/api/design.js';
import { createDrawingService, runDrawPipeline } from '../src/api/drawing.js';
import {
  runReadinessReportWorkflow,
  runReleaseBundleWorkflow,
  runStandardDocsWorkflow,
  writeReadinessArtifacts,
} from '../src/api/manufacturing.js';
import { createModel, generateCreateQualityArtifact, inspectModel } from '../src/api/model.js';
import { createReportService } from '../src/api/report.js';
import { runReviewContextPipeline } from '../src/orchestration/review-context-pipeline.js';
import { generateCloseoutPackage } from '../src/services/closeout-package/closeout-package-service.js';
import {
  assertValidEvidenceGraph,
  buildEvidenceGraph,
} from '../src/services/evidence-graph/evidence-graph-service.js';
import { writeEvidenceReadinessAudit } from '../src/services/evidence-readiness-audit/evidence-readiness-audit-service.js';
import { writeMaintainerDecisionJournal } from '../src/services/evidence-readiness-audit/maintainer-decision-journal-service.js';
import { materializePr170EvidenceArtifacts } from '../src/services/evidence-readiness-audit/pr170-artifact-materializer.js';
import { discoverInspectionEvidenceIntake } from '../src/services/inspection-evidence-intake/inspection-evidence-intake-service.js';
import {
  buildInspectionPlanFromStepImpact,
  createInspectionPlanFromPaths,
  renderInspectionChecksheet,
  renderInspectionResultTemplate,
  renderSupplierInspectionRequest,
  writeInspectionPlanOutputs,
} from '../src/services/inspection-plan/inspection-plan-service.js';
import { generateManufacturingActionDataset } from '../src/services/manufacturing-action-dataset/manufacturing-action-dataset-service.js';
import {
  createInspectionPlanReleaseRecordFromPaths,
  writeInspectionPlanReleaseRecord,
} from '../src/services/inspection-plan/inspection-plan-release-service.js';
import {
  normalizeInspectionResultFromPaths,
  writeInspectionResultNormalizationOutputs,
} from '../src/services/inspection-result/inspection-result-normalization-service.js';
import {
  assertRegularReadinessPackHasNoInspectionEvidenceClaim,
  attachAuthorizedInspectionEvidence,
  authorizeQuarantinedInspectionEvidence,
  quarantineInspectionEvidenceCandidate,
  regenerateAuthorizedInspectionEvidenceReadiness,
  validateQuarantinedInspectionEvidence,
} from '../src/services/inspection-evidence-intake/inspection-evidence-onboarding-service.js';
import { writeInspectionEvidencePromotionDryRunManifest } from '../src/services/inspection-evidence-intake/promotion-dry-run-service.js';
import { writeStage5bEvidenceAuditBundle } from '../src/services/inspection-evidence-intake/stage5b-evidence-audit-service.js';
import { writeStage5bEvidenceAttachmentControlManifest } from '../src/services/inspection-evidence-intake/stage5b-evidence-attachment-controller-service.js';
import { writeStage5bEvidencePipelineDoctorManifest } from '../src/services/inspection-evidence-intake/stage5b-evidence-pipeline-doctor-service.js';
import {
  buildStage5bEvidenceSourceKit,
  preflightStage5bEvidenceSource,
} from '../src/services/inspection-evidence-intake/stage5b-evidence-source-kit-service.js';
import { writeStage5bEvidenceReviewDryRun } from '../src/services/inspection-evidence-intake/stage5b-evidence-review-dry-run-service.js';
import { writeStage5bSurrogateInspectionValidationBundle } from '../src/services/inspection-evidence-intake/stage5b-surrogate-inspection-validation-service.js';
import {
  isStage5bRuntimeValidationError,
  writeStage5bValidationDiagnosticsFile,
} from '../src/services/inspection-evidence-intake/stage5b-runtime-validation.js';
import {
  buildStepRevisionImpactReport,
  createRevisionImpactReportFromPaths,
  preflightRevisionImpactArtifactTargets,
  writeRevisionImpactArtifacts,
} from '../src/services/revision-impact/revision-impact-service.js';
import { runSweep } from '../src/services/sweep/sweep-service.js';
import { loadRuleProfile, summarizeRuleProfile } from '../src/services/config/rule-profile-service.js';
import {
  buildProcessPlanFromReviewPack,
  buildQualityRiskFromReviewPack,
  buildReadinessReportFromReviewPack,
  buildStabilizationReviewFromReadinessReports,
  writeCanonicalReadinessArtifacts,
} from '../src/workflows/canonical-readiness-builders.js';
import {
  GENERATE_STANDARD_DOCS_INPUT_MESSAGE,
  LEGACY_READINESS_REPORT_MESSAGE,
  renderCommandUsage,
  renderCliAllUsage,
  renderCliUsage,
  renderServeUsage,
} from '../src/shared/command-manifest.js';
import {
  collectCreateManifestArtifacts,
  collectDrawManifestArtifacts,
  collectReportManifestArtifacts,
  createArtifactEntry,
  createCanonicalReadinessArtifactEntry,
  createExportArtifactEntries,
  createPartFileArtifactEntries,
} from '../src/shared/artifact-surface.js';

const __dirname = dirname(fileURLToPath(import.meta.url));
const PROJECT_ROOT = resolve(__dirname, '..');
const VALID_DFM_PROCESSES = new Set(['machining', 'casting', 'sheet_metal', '3d_printing']);
const VALIDATE_TIMEOUT_MS = 30_000;
const EVIDENCE_GRAPH_USAGE = 'fcad evidence-graph --package <slug> --review-pack <review_pack.json> --readiness <readiness_report.json> --out <evidence_graph.json>';
const MANUFACTURING_ACTION_DATASET_USAGE = 'fcad manufacturing-action-dataset --config <authoritative-config> --review-pack <proof-review-pack> --inspection-plan <proof-inspection-plan> --robot-config <robot-config> --task-plan <task-plan.json> --proof-lineage --generated-at <iso8601> --out-dir <directory>';
const PROOF_LINEAGE_CLI_COMMANDS = new Set([
  'review-context',
  'readiness-pack',
  'readiness-report',
  'inspection-plan',
  'manufacturing-action-dataset',
  'generate-standard-docs',
  'pack',
]);

function strictProofLineageOption(command, options = {}, { supported = true } = {}) {
  if (!Object.hasOwn(options, 'proof-lineage')) return false;
  if (!supported) {
    throw new Error(`${command} is not proof-lineage eligible; use a supported authoritative ingress.`);
  }
  if (options['proof-lineage'] !== true) {
    throw new Error(`${command} --proof-lineage is a valueless flag and must not be assigned a value.`);
  }
  return true;
}

installCliStreamErrorHandlers();

const runWithCliStderr = createRunWithCliStderr(runScript);
const {
  ensureNumericOption,
  rejectUnsupportedOptions,
  requireExistingInputFile,
  requireOptionValue,
  requireRepoScopedPath,
} = createCliOptionValidators({ projectRoot: PROJECT_ROOT });
const {
  buildDefaultOutputDir,
  cliRelativePath,
  normalizeJsonOutputPath,
  repoRelativePath,
  resolveMaybe,
} = createCliPathHelpers({ projectRoot: PROJECT_ROOT });
const {
  buildExpectedDrawArtifacts,
  buildExpectedFemOutputs,
  buildExpectedModelOutputs,
  buildExpectedReportOutputs,
  buildExpectedToleranceOutputs,
} = createCliOutputArtifactHelpers({
  buildDefaultOutputDir,
  projectRoot: PROJECT_ROOT,
});

const runDfm = createDfmService();
const runCost = createCostService();
const generateDrawing = createDrawingService();
const generateReport = createReportService();

const USAGE = renderCliUsage();
const ALL_USAGE = renderCliAllUsage();
const SERVE_USAGE = renderServeUsage();

async function inspectModelIfAvailable(modelPath) {
  if (!modelPath || !hasFreeCADRuntime()) return null;
  try {
    return await inspectModel({
      runScript: runWithCliStderr,
      filePath: modelPath,
    });
  } catch (error) {
    return {
      success: false,
      diagnostic: buildModelRuntimeDiagnostic({
        stage: 'model-inspection',
        modelPath,
        message: `Runtime-backed model inspection failed: ${error.message}`,
        actionableHint: defaultMetadataFallbackHint(),
        fallbackMode: 'metadata-only',
        details: error.stack || error.message,
      }),
    };
  }
}

async function detectStepFeaturesIfAvailable(modelPath) {
  if (!modelPath || !hasFreeCADRuntime()) return null;
  const ext = modelPath.toLowerCase().split('.').pop();
  if (!['step', 'stp'].includes(ext)) return null;
  try {
    return await runWithCliStderr('step_feature_detector.py', { file: modelPath });
  } catch (error) {
    return {
      success: false,
      diagnostic: buildModelRuntimeDiagnostic({
        stage: 'step-feature-detection',
        modelPath,
        message: `STEP feature detection failed: ${error.message}`,
        actionableHint: 'Repair the STEP/shape if you need STEP-derived feature hints.',
        fallbackMode: 'no-step-features',
        details: error.stack || error.message,
      }),
    };
  }
}

async function cmdCloseoutPackage(rawArgs = []) {
  const { positional, options } = parseCliArgs(rawArgs);
  const slug = positional[0];
  if (!slug) {
    console.error('Error: canonical package slug required');
    process.exit(1);
  }
  const mode = requireOptionValue('--mode', options.mode, 'fcad closeout-package <slug> --mode software-demo [--out-dir <dir>] [--strict-boundary]');
  const outDir = Object.hasOwn(options, 'out-dir')
    ? requireOptionValue('--out-dir', options['out-dir'], 'fcad closeout-package <slug> --mode software-demo [--out-dir <dir>] [--strict-boundary]')
    : 'output';

  try {
    const result = await generateCloseoutPackage({
      slug,
      mode,
      outDir,
      projectRoot: PROJECT_ROOT,
      strictBoundary: options['strict-boundary'] === true,
    });

    console.log(`Generated software/demo closeout package for ${result.package_id}`);
    console.log(`Readiness: ${result.readiness_status} | score ${result.score} | gate ${result.gate_decision}`);
    console.log(`Missing inputs: ${result.missing_inputs.join(', ') || 'none recorded'}`);
    console.log('Packs:');
    result.packs.forEach((pack) => {
      console.log(`  - ${pack.directory_name}`);
    });
    return result;
  } catch (error) {
    console.error(`Error: ${error.message}`);
    process.exit(1);
  }
}

async function cmdEvidenceGraph(rawArgs = []) {
  const { options } = parseCliArgs(rawArgs);
  rejectUnsupportedOptions('evidence-graph', options, ['package', 'review-pack', 'readiness', 'out']);
  const packageId = requireOptionValue('--package', options.package, EVIDENCE_GRAPH_USAGE);
  const reviewPackPath = resolveMaybe(requireOptionValue('--review-pack', options['review-pack'], EVIDENCE_GRAPH_USAGE));
  const readinessPath = resolveMaybe(requireOptionValue('--readiness', options.readiness, EVIDENCE_GRAPH_USAGE));
  const outputPath = normalizeJsonOutputPath(requireOptionValue('--out', options.out, EVIDENCE_GRAPH_USAGE));

  requireExistingInputFile('review-pack', reviewPackPath);
  requireExistingInputFile('readiness report', readinessPath);
  requireRepoScopedPath('evidence graph output', outputPath);

  try {
    const reviewPack = await readJsonFile(reviewPackPath);
    const readinessReport = await readJsonFile(readinessPath);
    const graph = buildEvidenceGraph({
      packageId,
      reviewPack,
      readinessReport,
      reviewPackPath: repoRelativePath(reviewPackPath),
      readinessReportPath: repoRelativePath(readinessPath),
    });
    assertValidEvidenceGraph(graph);
    const writtenPath = await writeJsonFile(outputPath, graph);

    console.log(`Evidence graph: ${repoRelativePath(writtenPath)}`);
    console.log(`  Package: ${graph.package_id}`);
    console.log(`  Nodes: ${graph.summary.node_count}`);
    console.log(`  Edges: ${graph.summary.edge_count}`);
    console.log(`  Inspection evidence records: ${graph.summary.inspection_evidence_record_count}`);
    console.log(`  Generated artifacts: ${graph.summary.generated_artifact_count}`);
    console.log('  Inspection evidence attached: no');
    console.log('  Canonical readiness regenerated: no');
    return graph;
  } catch (error) {
    console.error(`Error: ${error.message}`);
    process.exit(1);
  }
}

async function cmdEvidenceReadinessAudit(rawArgs = []) {
  const { positional, options } = parseCliArgs(rawArgs);
  rejectUnsupportedOptions('evidence-readiness-audit', options, ['out-dir', 'package', 'packages', 'generated-at', 'clean']);
  const outDir = options['out-dir'] && options['out-dir'] !== true
    ? options['out-dir']
    : 'output/evidence-readiness-audit';
  const packageSelector = options.package || options.packages || positional[0] || null;
  const packageSlugs = packageSelector
    ? String(packageSelector).split(',').map((slug) => slug.trim()).filter(Boolean)
    : undefined;
  const generatedAt = options['generated-at'] && options['generated-at'] !== true
    ? String(options['generated-at'])
    : null;

  try {
    const result = await writeEvidenceReadinessAudit({
      projectRoot: PROJECT_ROOT,
      outDir,
      packageSlugs,
      generatedAt,
      clean: options.clean === true,
    });
    console.log(`Evidence/readiness audit: ${result.outputDir}`);
    console.log(`  Audit JSON: ${result.paths.audit}`);
    console.log(`  Audit summary: ${result.paths.summary}`);
    console.log(`  Decision: ${result.audit.summary.decision}`);
    console.log(`  Packages held: ${result.audit.summary.held_package_count}/${result.audit.summary.package_count}`);
    console.log(`  Trusted inspection evidence records: ${result.audit.summary.trusted_evidence_record_count}`);
    console.log(`  Generated review/control artifacts: ${result.audit.summary.generated_review_artifact_count}`);
    console.log('  Boundary: read-only, no evidence attachment, no readiness regeneration, no release publication');
    return result.audit;
  } catch (error) {
    console.error(`Error: ${error.message}`);
    process.exit(1);
  }
}

async function cmdEvidenceArtifactsMaterialize(rawArgs = []) {
  const { positional, options } = parseCliArgs(rawArgs);
  rejectUnsupportedOptions('evidence-artifacts-materialize', options, ['package', 'packages', 'generated-at', 'dry-run', 'force']);
  const packageSelector = options.package || options.packages || positional[0] || null;
  const packageSlugs = packageSelector
    ? String(packageSelector).split(',').map((slug) => slug.trim()).filter(Boolean)
    : undefined;
  const generatedAt = options['generated-at'] && options['generated-at'] !== true
    ? String(options['generated-at'])
    : null;

  try {
    const result = await materializePr170EvidenceArtifacts({
      projectRoot: PROJECT_ROOT,
      packageSlugs,
      generatedAt,
      dryRun: options['dry-run'] === true,
      force: options.force === true,
    });
    console.log(`PR #170 evidence artifacts: ${result.dry_run ? 'dry-run' : 'materialized'}`);
    console.log(`  Packages: ${result.summary.package_count}`);
    console.log(`  Planned artifacts: ${result.summary.planned_artifact_count}`);
    console.log(`  Written artifacts: ${result.summary.written_artifact_count}`);
    console.log(`  Unchanged artifacts: ${result.summary.unchanged_artifact_count}`);
    console.log('  Boundary: generated/control only, no evidence attachment, no readiness regeneration');
    result.packages.forEach((pkg) => {
      const states = pkg.artifacts.map((artifact) => `${artifact.artifact_type}:${artifact.status}`).join(', ');
      console.log(`  - ${pkg.slug}: ${states}`);
    });
    return result;
  } catch (error) {
    console.error(`Error: ${error.message}`);
    process.exit(1);
  }
}

async function cmdMaintainerDecisionJournal(rawArgs = []) {
  const { positional, options } = parseCliArgs(rawArgs);
  rejectUnsupportedOptions('maintainer-decision-journal', options, [
    'audit',
    'out-dir',
    'decision',
    'reason',
    'actor',
    'approver',
    'allow-release-exception',
    'generated-at',
    'clean',
  ]);
  const outDir = options['out-dir'] && options['out-dir'] !== true
    ? options['out-dir']
    : 'output/maintainer-decision-journal';
  const decision = options.decision && options.decision !== true
    ? String(options.decision)
    : 'hold';
  const reason = options.reason && options.reason !== true
    ? String(options.reason)
    : 'Maintainer decision journal records the current evidence/readiness audit decision.';
  const actor = options.actor && options.actor !== true ? String(options.actor) : 'local-maintainer';
  const approver = options.approver && options.approver !== true ? String(options.approver) : null;
  const generatedAt = options['generated-at'] && options['generated-at'] !== true
    ? String(options['generated-at'])
    : null;
  let auditPath = options.audit && options.audit !== true
    ? String(options.audit)
    : positional[0] || 'output/evidence-readiness-audit/evidence_readiness_audit.json';

  try {
    if (!existsSync(resolve(PROJECT_ROOT, auditPath))) {
      const auditResult = await writeEvidenceReadinessAudit({
        projectRoot: PROJECT_ROOT,
        outDir: 'output/evidence-readiness-audit',
        generatedAt,
        clean: false,
      });
      auditPath = auditResult.paths.audit;
    }
    const result = await writeMaintainerDecisionJournal({
      projectRoot: PROJECT_ROOT,
      auditPath,
      outDir,
      decision,
      reason,
      actor,
      approver,
      allowReleaseException: options['allow-release-exception'] === true,
      generatedAt,
      clean: options.clean === true,
    });
    console.log(`Maintainer decision journal: ${result.paths.journal}`);
    console.log(`  Summary: ${result.paths.summary}`);
    console.log(`  Latest decision: ${result.journal.summary.latest_decision}`);
    console.log(`  Audit decision: ${result.journal.summary.audit_decision}`);
    console.log(`  Release allowed: ${result.journal.summary.release_allowed ? 'yes' : 'no'}`);
    console.log('  Boundary: local decision record only, no evidence attachment, no readiness regeneration, no release publication');
    return result.journal;
  } catch (error) {
    console.error(`Error: ${error.message}`);
    process.exit(1);
  }
}

async function writeCliStage5bValidationDiagnostics(error, {
  diagnosticsPath,
  artifactType = null,
  artifactPath = null,
  command = null,
} = {}) {
  if (!isStage5bRuntimeValidationError(error) || !diagnosticsPath) return null;
  return writeStage5bValidationDiagnosticsFile(diagnosticsPath, error, {
    projectRoot: PROJECT_ROOT,
    artifactType,
    artifactPath,
    command,
  });
}

function printCliStage5bValidationError(error, diagnosticsResult = null) {
  const diagnostics = Array.isArray(error?.diagnostics) ? error.diagnostics : [];
  console.error(`Error: Stage 5B validation failed: ${error.message}`);
  diagnostics.slice(0, 3).forEach((diagnostic) => {
    const pointer = diagnostic.json_pointer || '/';
    const code = diagnostic.code || 'stage5b.validation_failed';
    console.error(`  - ${code} ${pointer}: ${diagnostic.message}`);
    if (diagnostic.remediation) {
      console.error(`    Remediation: ${diagnostic.remediation}`);
    }
  });
  if (diagnostics.length > 3) {
    console.error(`  - ${diagnostics.length - 3} additional diagnostic(s) omitted from console output.`);
  }
  if (diagnosticsResult?.path) {
    console.error(`  Diagnostics: ${diagnosticsResult.path}`);
  }
}

async function cmdInspectionEvidenceIntake(rawArgs = []) {
  const { positional, options } = parseCliArgs(rawArgs);
  rejectUnsupportedOptions('inspection-evidence-intake', options, ['package', 'packages', 'out', 'include-github']);
  const packageSelector = options.package || options.packages || positional[0] || null;
  const packageSlugs = packageSelector
    ? String(packageSelector).split(',').map((slug) => slug.trim()).filter(Boolean)
    : undefined;
  const includeGitHub = options['include-github'] === true;
  const outputPath = resolveMaybe(options.out);
  let report;
  try {
    report = await discoverInspectionEvidenceIntake({
      projectRoot: PROJECT_ROOT,
      packageSlugs,
      includeGitHub,
      githubRepo: 'dooosp/freecad-automation',
    });
  } catch (error) {
    if (isStage5bRuntimeValidationError(error)) {
      const diagnosticsResult = await writeCliStage5bValidationDiagnostics(error, {
        diagnosticsPath: outputPath ? join(dirname(outputPath), 'validation_diagnostics.json') : null,
        artifactType: 'inspection_evidence_intake_report',
        artifactPath: outputPath,
        command: 'inspection-evidence-intake',
      });
      printCliStage5bValidationError(error, diagnosticsResult);
      process.exit(1);
    }
    throw error;
  }

  if (outputPath) {
    const writtenPath = await writeJsonFile(outputPath, report);
    console.log(`Inspection evidence intake report: ${writtenPath}`);
    console.log(`  Genuine candidate found: ${report.summary.genuine_inspection_evidence_found ? 'yes' : 'no'}`);
    console.log('  Inspection evidence attached: no');
    console.log(`  Accepted candidates: ${report.summary.accepted_candidate_count}`);
    console.log(`  Rejected candidates: ${report.summary.rejected_candidate_count}`);
  } else {
    console.log(JSON.stringify(report, null, 2));
  }

  return report;
}

async function cmdInspectionEvidenceQuarantine(rawArgs = []) {
  const { options } = parseCliArgs(rawArgs);
  rejectUnsupportedOptions('inspection-evidence-quarantine', options, [
    'candidate', 'envelope', 'package', 'revision', 'actor',
  ]);
  const candidatePath = resolveMaybe(requireOptionValue('--candidate', options.candidate));
  const envelopePath = resolveMaybe(requireOptionValue('--envelope', options.envelope));
  try {
    const result = await quarantineInspectionEvidenceCandidate({
      projectRoot: PROJECT_ROOT,
      candidatePath,
      envelopePath,
      packageSlug: requireOptionValue('--package', options.package),
      packageRevision: requireOptionValue('--revision', options.revision),
      actorRef: requireOptionValue('--actor', options.actor),
    });
    console.log(`Inspection evidence quarantine record: ${repoRelativePath(result.recordPath)}`);
    console.log(`  State: ${result.record.state}`);
    console.log(`  Candidate SHA-256: ${result.record.candidate.sha256}`);
    console.log(`  Idempotent: ${result.idempotent ? 'yes' : 'no'}`);
    console.log('  Canonical evidence attached: no');
    console.log('  Canonical readiness regenerated: no');
    if (result.record.state === 'rejected') process.exitCode = 2;
    return result;
  } catch (error) {
    console.error(`Error: ${error.code || 'inspection_evidence_quarantine_failed'}: ${error.message}`);
    process.exit(1);
  }
}

async function cmdInspectionEvidenceValidate(rawArgs = []) {
  const { options } = parseCliArgs(rawArgs);
  rejectUnsupportedOptions('inspection-evidence-validate', options, ['record', 'actor']);
  try {
    const result = await validateQuarantinedInspectionEvidence({
      projectRoot: PROJECT_ROOT,
      recordPath: requireOptionValue('--record', options.record),
      actorRef: requireOptionValue('--actor', options.actor),
    });
    console.log(`Inspection evidence validation state: ${result.record.state}`);
    console.log(`  Validated record SHA-256: ${result.validatedRecordSha256}`);
    console.log('  Attachment authorization still required: yes');
    console.log('  Canonical evidence attached: no');
    console.log('  Canonical readiness regenerated: no');
    return result;
  } catch (error) {
    console.error(`Error: ${error.code || 'inspection_evidence_validation_failed'}: ${error.message}`);
    process.exit(1);
  }
}

async function cmdInspectionEvidenceAuthorize(rawArgs = []) {
  const { options } = parseCliArgs(rawArgs);
  rejectUnsupportedOptions('inspection-evidence-authorize', options, ['record', 'authorization', 'actor']);
  try {
    const result = await authorizeQuarantinedInspectionEvidence({
      projectRoot: PROJECT_ROOT,
      recordPath: requireOptionValue('--record', options.record),
      authorizationPath: resolveMaybe(requireOptionValue('--authorization', options.authorization)),
      actorRef: requireOptionValue('--actor', options.actor),
    });
    console.log(`Inspection evidence authorization state: ${result.record.state}`);
    console.log(`  Authorization id: ${result.record.authorization.authorization_id}`);
    console.log(`  Idempotent: ${result.idempotent ? 'yes' : 'no'}`);
    console.log('  Canonical evidence attached: no');
    console.log('  Canonical readiness regenerated: no');
    return result;
  } catch (error) {
    console.error(`Error: ${error.code || 'inspection_evidence_authorization_failed'}: ${error.message}`);
    process.exit(1);
  }
}

async function cmdInspectionEvidenceAttach(rawArgs = []) {
  const { options } = parseCliArgs(rawArgs);
  rejectUnsupportedOptions('inspection-evidence-attach', options, ['record', 'actor']);
  try {
    const result = await attachAuthorizedInspectionEvidence({
      projectRoot: PROJECT_ROOT,
      recordPath: requireOptionValue('--record', options.record),
      actorRef: requireOptionValue('--actor', options.actor),
    });
    console.log(`Inspection evidence attachment record: ${repoRelativePath(result.receiptPath)}`);
    console.log(`  Attachment id: ${result.receipt.attachment_id}`);
    console.log(`  Idempotent: ${result.idempotent ? 'yes' : 'no'}`);
    console.log('  Canonical readiness regenerated: no');
    return result;
  } catch (error) {
    console.error(`Error: ${error.code || 'inspection_evidence_attachment_failed'}: ${error.message}`);
    process.exit(1);
  }
}

async function cmdInspectionEvidenceRegenerateReadiness(rawArgs = []) {
  const { options } = parseCliArgs(rawArgs);
  rejectUnsupportedOptions('inspection-evidence-regenerate-readiness', options, [
    'attachment-record', 'authorization', 'review-pack', 'out',
  ]);
  const attachmentRecordPath = requireOptionValue('--attachment-record', options['attachment-record']);
  const readinessAuthorizationPath = resolveMaybe(requireOptionValue('--authorization', options.authorization));
  const reviewPackPath = resolveMaybe(requireOptionValue('--review-pack', options['review-pack']));
  const outputPath = resolveMaybe(requireOptionValue('--out', options.out));
  try {
    const result = await regenerateAuthorizedInspectionEvidenceReadiness({
      projectRoot: PROJECT_ROOT,
      attachmentRecordPath,
      readinessAuthorizationPath,
      reviewPackPath,
      readinessOutputPath: outputPath,
    });
    console.log(`Authorized inspection evidence readiness JSON: ${result.artifacts.json}`);
    console.log(`Authorized inspection evidence readiness Markdown: ${result.artifacts.markdown}`);
    console.log(`  Status: ${result.report.readiness_summary.status}`);
    return result;
  } catch (error) {
    console.error(`Error: ${error.code || 'inspection_evidence_readiness_regeneration_failed'}: ${error.message}`);
    process.exit(1);
  }
}

async function cmdInspectionEvidencePromotionDryRun(rawArgs = []) {
  const { positional, options } = parseCliArgs(rawArgs);
  rejectUnsupportedOptions('inspection-evidence-promotion-dry-run', options, ['intake-report', 'out']);
  const reportPath = resolveMaybe(options['intake-report'] || positional[0]);
  if (!reportPath) {
    console.error('Error: inspection-evidence-promotion-dry-run requires --intake-report <report.json>');
    process.exit(1);
  }
  requireExistingInputFile('inspection evidence intake report', reportPath);
  requireRepoScopedPath('inspection evidence intake report', reportPath);

  const outputPath = normalizeJsonOutputPath(options.out || 'output/promotion_dry_run_manifest.json');
  requireRepoScopedPath('promotion dry-run output', outputPath);
  let result;
  try {
    const intakeReport = await readJsonFile(reportPath);
    result = await writeInspectionEvidencePromotionDryRunManifest({
      projectRoot: PROJECT_ROOT,
      intakeReport,
      intakeReportPath: reportPath,
      outputPath,
    });
  } catch (error) {
    if (isStage5bRuntimeValidationError(error)) {
      const diagnosticsResult = await writeCliStage5bValidationDiagnostics(error, {
        diagnosticsPath: join(dirname(outputPath), 'validation_diagnostics.json'),
        artifactPath: cliRelativePath(reportPath),
        command: 'inspection-evidence-promotion-dry-run',
      });
      printCliStage5bValidationError(error, diagnosticsResult);
      process.exit(1);
    }
    throw error;
  }

  console.log(`Inspection evidence promotion dry-run manifest: ${result.output_path}`);
  console.log(`  Promotion can run: ${result.manifest.summary.promotion_can_run ? 'yes' : 'no'}`);
  console.log(`  Ready packages: ${result.manifest.summary.ready_package_count}`);
  console.log(`  Blocked packages: ${result.manifest.summary.blocked_package_count}`);
  console.log(`  Canonical artifacts mutated: ${result.manifest.summary.canonical_artifacts_mutated ? 'yes' : 'no'}`);
  return result.manifest;
}

async function cmdStage5bEvidenceAudit(rawArgs = []) {
  const { positional, options } = parseCliArgs(rawArgs);
  rejectUnsupportedOptions('stage5b-evidence-audit', options, ['out-dir', 'package', 'packages', 'include-github']);
  const outDir = options['out-dir'];
  if (!outDir || outDir === true) {
    console.error('Error: stage5b-evidence-audit requires --out-dir <dir>');
    process.exit(1);
  }
  const packageSelector = options.package || options.packages || positional[0] || null;
  const packageSlugs = packageSelector
    ? String(packageSelector).split(',').map((slug) => slug.trim()).filter(Boolean)
    : undefined;
  const includeGitHub = options['include-github'] === true;

  try {
    const result = await writeStage5bEvidenceAuditBundle({
      projectRoot: PROJECT_ROOT,
      outDir,
      packageSlugs,
      includeGitHub,
      githubRepo: 'dooosp/freecad-automation',
    });
    const manifest = result.manifest;
    console.log(`Stage 5B evidence audit bundle: ${result.output_dir}`);
    console.log(`  Intake report: ${result.paths.intake_report}`);
    console.log(`  Promotion dry-run manifest: ${result.paths.promotion_dry_run_manifest}`);
    console.log(`  Audit manifest: ${result.paths.stage5b_audit_manifest}`);
    console.log(`  Audit summary: ${result.paths.stage5b_audit_summary}`);
    console.log(`  Genuine candidate found: ${manifest.summary.genuine_inspection_evidence_found ? 'yes' : 'no'}`);
    console.log('  Inspection evidence attached: no');
    console.log(`  Promotion can run: ${manifest.summary.promotion_can_run ? 'yes' : 'no'}`);
    console.log(`  Readiness remains held: ${manifest.summary.readiness_remains_held ? 'yes' : 'no'}`);
    return manifest;
  } catch (error) {
    if (isStage5bRuntimeValidationError(error)) {
      const outputDir = resolve(PROJECT_ROOT, String(outDir));
      const diagnosticsResult = await writeCliStage5bValidationDiagnostics(error, {
        diagnosticsPath: join(outputDir, 'validation_diagnostics.json'),
        command: 'stage5b-evidence-audit',
      });
      printCliStage5bValidationError(error, diagnosticsResult);
      process.exit(1);
    }
    console.error(`Error: ${error.message}`);
    process.exit(1);
  }
}

async function cmdStage5bEvidenceSourceKit(rawArgs = []) {
  const { positional, options } = parseCliArgs(rawArgs);
  rejectUnsupportedOptions('stage5b-evidence-source-kit', options, ['package', 'packages', 'inbox-subdir', 'out']);
  const packageSelector = Object.hasOwn(options, 'package')
    ? requireOptionValue('--package', options.package)
    : Object.hasOwn(options, 'packages')
      ? requireOptionValue('--packages', options.packages)
      : positional[0] || null;
  const packageSlugs = packageSelector
    ? String(packageSelector).split(',').map((slug) => slug.trim()).filter(Boolean)
    : undefined;
  const outputPath = Object.hasOwn(options, 'out')
    ? normalizeJsonOutputPath(requireOptionValue('--out', options.out))
    : null;

  try {
    const report = await buildStage5bEvidenceSourceKit({
      projectRoot: PROJECT_ROOT,
      packageSlugs,
      inboxSubdir: Object.hasOwn(options, 'inbox-subdir')
        ? requireOptionValue('--inbox-subdir', options['inbox-subdir'])
        : null,
    });
    if (outputPath) {
      await writeJsonFile(outputPath, report);
    }
    console.log('Stage 5B evidence source kit:');
    console.log('  Acquisition/preflight only: yes');
    console.log('  Inspection evidence attached: no');
    console.log('  Canonical readiness regenerated: no');
    report.inboxes.forEach((inbox) => {
      console.log(`  Inbox: ${inbox.path}`);
      console.log(`    Checklist: ${inbox.checklist_path}`);
      console.log(`    JSON template: ${inbox.json_template_path}`);
      console.log(`    CSV template: ${inbox.csv_template_path}`);
      console.log(`    Ignored by git: ${inbox.ignored_by_git ? 'yes' : 'no'}`);
      console.log(`    Tracked by git: ${inbox.tracked_by_git ? 'yes' : 'no'}`);
    });
    if (outputPath) {
      console.log(`  Report: ${repoRelativePath(outputPath)}`);
    }
    return report;
  } catch (error) {
    console.error(`Error: ${error.message}`);
    process.exit(1);
  }
}

async function cmdStage5bEvidenceSourcePreflight(rawArgs = []) {
  const { positional, options } = parseCliArgs(rawArgs);
  rejectUnsupportedOptions('stage5b-evidence-source-preflight', options, ['package', 'source', 'inbox-subdir', 'out']);
  const packageSlug = Object.hasOwn(options, 'package')
    ? requireOptionValue('--package', options.package)
    : null;
  const sourcePath = Object.hasOwn(options, 'source')
    ? requireOptionValue('--source', options.source)
    : positional[0] || null;
  const outputPath = Object.hasOwn(options, 'out')
    ? normalizeJsonOutputPath(requireOptionValue('--out', options.out))
    : null;

  try {
    const report = await preflightStage5bEvidenceSource({
      projectRoot: PROJECT_ROOT,
      packageSlug,
      sourcePath,
      inboxSubdir: Object.hasOwn(options, 'inbox-subdir')
        ? requireOptionValue('--inbox-subdir', options['inbox-subdir'])
        : null,
    });
    if (outputPath) {
      await writeJsonFile(outputPath, report);
    }
    console.log('Stage 5B evidence source preflight:');
    console.log('  Acquisition/preflight only: yes');
    console.log(`  Classification: ${report.classification}`);
    console.log(`  Source status: ${report.summary.source_status}`);
    console.log('  Inspection evidence attached: no');
    console.log('  Canonical readiness regenerated: no');
    console.log(`  Ready for later Stage 5B review: ${report.summary.ready_for_later_attachment_flow ? 'yes' : 'no'}`);
    if (report.source?.path) {
      console.log(`  Source: ${report.source.path}`);
      console.log(`    Exists: ${report.source.exists ? 'yes' : 'no'}`);
      console.log(`    Ignored by git: ${report.source.ignored_by_git ? 'yes' : 'no'}`);
      console.log(`    Tracked by git: ${report.source.tracked_by_git ? 'yes' : 'no'}`);
    } else {
      console.log(`  Inbox: ${report.kit_inbox.path}`);
    }
    if (outputPath) {
      console.log(`  Report: ${repoRelativePath(outputPath)}`);
    }
    return report;
  } catch (error) {
    console.error(`Error: ${error.message}`);
    process.exit(1);
  }
}

async function cmdStage5bEvidenceReviewDryRun(rawArgs = []) {
  const { positional, options } = parseCliArgs(rawArgs);
  rejectUnsupportedOptions('stage5b-evidence-review-dry-run', options, ['package', 'source', 'out-dir', 'fixture']);
  const packageSlug = Object.hasOwn(options, 'package')
    ? requireOptionValue('--package', options.package)
    : positional[0] || null;
  const sourcePath = Object.hasOwn(options, 'source')
    ? requireOptionValue('--source', options.source)
    : null;
  const outDir = Object.hasOwn(options, 'out-dir')
    ? requireOptionValue('--out-dir', options['out-dir'])
    : null;
  if (!outDir) {
    console.error('Error: stage5b-evidence-review-dry-run requires --out-dir <dir>');
    process.exit(1);
  }
  if (!packageSlug) {
    console.error('Error: stage5b-evidence-review-dry-run requires --package <canonical-package-slug>');
    process.exit(1);
  }

  try {
    const result = await writeStage5bEvidenceReviewDryRun({
      projectRoot: PROJECT_ROOT,
      packageSlug,
      sourcePath,
      outDir,
      fixture: options.fixture === true,
    });
    const manifest = result.manifest;
    console.log(`Stage 5B evidence review dry-run manifest: ${result.paths.manifest}`);
    console.log(`  Package: ${manifest.package_slug}`);
    console.log(`  Fixture mode: ${manifest.test_scope.fixture_mode ? 'yes' : 'no'}`);
    console.log(`  Source status: ${manifest.summary.source_status}`);
    console.log(`  Source classification: ${manifest.summary.source_classification}`);
    console.log(`  Review candidate generated: ${manifest.summary.candidate_generated ? 'yes' : 'no'}`);
    console.log('  Inspection evidence attached: no');
    console.log('  Canonical readiness regenerated: no');
    console.log(`  Canonical readiness remains held: ${manifest.summary.readiness_remains_held ? 'yes' : 'no'}`);
    console.log(`  Next authorization required: ${manifest.next_required_authorization_step.required ? 'yes' : 'no'}`);
    return manifest;
  } catch (error) {
    if (isStage5bRuntimeValidationError(error)) {
      const outputDir = resolve(PROJECT_ROOT, String(outDir));
      const diagnosticsResult = await writeCliStage5bValidationDiagnostics(error, {
        diagnosticsPath: join(outputDir, 'validation_diagnostics.json'),
        artifactType: 'stage5b_evidence_review_dry_run_manifest',
        command: 'stage5b-evidence-review-dry-run',
      });
      printCliStage5bValidationError(error, diagnosticsResult);
      process.exit(1);
    }
    console.error(`Error: ${error.message}`);
    process.exit(1);
  }
}

async function cmdStage5bEvidenceAttachmentController(rawArgs = []) {
  const { options } = parseCliArgs(rawArgs);
  rejectUnsupportedOptions('stage5b-evidence-attachment-controller', options, ['review-manifest', 'authorization-record', 'out-dir', 'dry-run']);
  const reviewManifest = Object.hasOwn(options, 'review-manifest')
    ? requireOptionValue('--review-manifest', options['review-manifest'])
    : null;
  const authorizationRecord = Object.hasOwn(options, 'authorization-record')
    ? requireOptionValue('--authorization-record', options['authorization-record'])
    : null;
  const outDir = Object.hasOwn(options, 'out-dir')
    ? requireOptionValue('--out-dir', options['out-dir'])
    : null;
  if (!reviewManifest) {
    console.error('Error: stage5b-evidence-attachment-controller requires --review-manifest <path>');
    process.exit(1);
  }
  if (!authorizationRecord) {
    console.error('Error: stage5b-evidence-attachment-controller requires --authorization-record <path-or-url>');
    process.exit(1);
  }
  if (!outDir) {
    console.error('Error: stage5b-evidence-attachment-controller requires --out-dir <dir>');
    process.exit(1);
  }

  try {
    const result = await writeStage5bEvidenceAttachmentControlManifest({
      projectRoot: PROJECT_ROOT,
      reviewManifestPath: reviewManifest,
      authorizationRecord,
      outDir,
      dryRun: options['dry-run'] === true,
    });
    const manifest = result.manifest;
    console.log(`Stage 5B evidence attachment controller manifest: ${result.output_path}`);
    console.log(`  Decision: ${manifest.summary.decision.toUpperCase()}`);
    console.log(`  Status: ${manifest.summary.attachment_control_status}`);
    console.log(`  Blockers: ${manifest.summary.blocker_count}`);
    console.log('  Inspection evidence attached: no');
    console.log('  Canonical readiness regenerated: no');
    console.log(`  Canonical readiness remains held: ${manifest.readiness_held_truth.readiness_remains_held ? 'yes' : 'no'}`);
    if (manifest.summary.decision !== 'pass') {
      process.exit(2);
    }
    return manifest;
  } catch (error) {
    if (isStage5bRuntimeValidationError(error)) {
      const outputDir = resolve(PROJECT_ROOT, String(outDir));
      const diagnosticsResult = await writeCliStage5bValidationDiagnostics(error, {
        diagnosticsPath: join(outputDir, 'validation_diagnostics.json'),
        artifactType: 'stage5b_evidence_attachment_control_manifest',
        command: 'stage5b-evidence-attachment-controller',
      });
      printCliStage5bValidationError(error, diagnosticsResult);
      process.exit(1);
    }
    console.error(`Error: ${error.message}`);
    process.exit(1);
  }
}

async function cmdStage5bSurrogateInspectionValidation(rawArgs = []) {
  const { positional, options } = parseCliArgs(rawArgs);
  rejectUnsupportedOptions('stage5b-surrogate-inspection-validation', options, ['out-dir', 'package', 'packages']);
  const outDir = options['out-dir'];
  if (!outDir || outDir === true) {
    console.error('Error: stage5b-surrogate-inspection-validation requires --out-dir <dir>');
    process.exit(1);
  }
  const packageSelector = options.package || options.packages || positional[0] || null;
  const packageSlugs = packageSelector
    ? String(packageSelector).split(',').map((slug) => slug.trim()).filter(Boolean)
    : undefined;

  try {
    const result = await writeStage5bSurrogateInspectionValidationBundle({
      projectRoot: PROJECT_ROOT,
      outDir,
      packageSlugs,
    });
    const manifest = result.manifest;
    console.log(`Stage 5B surrogate inspection validation: ${result.manifest_path}`);
    console.log(`  Surrogate records accepted by surrogate lane: ${manifest.summary.surrogate_records_accepted_by_surrogate_lane}`);
    console.log('  Inspection evidence attached: no');
    console.log(`  Canonical readiness remains held: ${manifest.summary.readiness_remains_held ? 'yes' : 'no'}`);
    return manifest;
  } catch (error) {
    if (isStage5bRuntimeValidationError(error)) {
      const outputDir = resolve(PROJECT_ROOT, String(outDir));
      const diagnosticsResult = await writeCliStage5bValidationDiagnostics(error, {
        diagnosticsPath: join(outputDir, 'validation_diagnostics.json'),
        artifactType: 'surrogate_inspection_validation',
        command: 'stage5b-surrogate-inspection-validation',
      });
      printCliStage5bValidationError(error, diagnosticsResult);
      process.exit(1);
    }
    console.error(`Error: ${error.message}`);
    process.exit(1);
  }
}

async function cmdStage5bEvidencePipelineDoctor(rawArgs = []) {
  const { positional, options } = parseCliArgs(rawArgs);
  rejectUnsupportedOptions('stage5b-evidence-pipeline-doctor', options, ['package', 'out-dir', 'inbox-subdir', 'require-command']);
  const packageSlug = Object.hasOwn(options, 'package')
    ? requireOptionValue('--package', options.package)
    : positional[0] || 'quality-pass-bracket';
  const outDir = Object.hasOwn(options, 'out-dir')
    ? requireOptionValue('--out-dir', options['out-dir'])
    : 'output/stage5b-evidence-pipeline-doctor';
  const inboxSubdir = Object.hasOwn(options, 'inbox-subdir')
    ? requireOptionValue('--inbox-subdir', options['inbox-subdir'])
    : null;
  const extraRequiredCommands = Object.hasOwn(options, 'require-command')
    ? String(requireOptionValue('--require-command', options['require-command']))
      .split(',')
      .map((commandName) => commandName.trim())
      .filter(Boolean)
    : [];

  try {
    const result = await writeStage5bEvidencePipelineDoctorManifest({
      projectRoot: PROJECT_ROOT,
      packageSlug,
      outDir,
      inboxSubdir,
      extraRequiredCommands,
    });
    const manifest = result.manifest;
    console.log(`Stage 5B evidence pipeline doctor: ${result.manifest_path}`);
    console.log('  Fixture-only diagnostic: yes');
    console.log(`  Decision: ${manifest.summary.decision.toUpperCase()}`);
    console.log(`  Status: ${manifest.summary.pipeline_status}`);
    console.log(`  Blockers: ${manifest.summary.blocker_count}`);
    console.log('  Inspection evidence attached: no');
    console.log('  Canonical readiness regenerated: no');
    console.log(`  Canonical readiness remains held: ${manifest.readiness_held_truth.readiness_remains_held ? 'yes' : 'no'}`);
    console.log(`  Next human step: ${manifest.next_human_step.instructions}`);
    if (manifest.summary.decision !== 'pass') {
      manifest.blockers.slice(0, 5).forEach((blockerEntry) => {
        console.log(`  Blocker: ${blockerEntry.code} - ${blockerEntry.message}`);
      });
      process.exit(2);
    }
    return manifest;
  } catch (error) {
    if (isStage5bRuntimeValidationError(error)) {
      const outputDir = resolve(PROJECT_ROOT, String(outDir));
      const diagnosticsResult = await writeCliStage5bValidationDiagnostics(error, {
        diagnosticsPath: join(outputDir, 'validation_diagnostics.json'),
        artifactType: 'stage5b_evidence_pipeline_doctor_manifest',
        command: 'stage5b-evidence-pipeline-doctor',
      });
      printCliStage5bValidationError(error, diagnosticsResult);
      process.exit(1);
    }
    console.error(`Error: ${error.message}`);
    process.exit(1);
  }
}

const CLI_COMMAND_HANDLERS = Object.freeze({
  create: cmdCreate,
  review: cmdProductionReview,
  'process-plan': cmdProcessPlan,
  'line-plan': cmdLinePlan,
  'quality-risk': cmdQualityRisk,
  'investment-review': cmdInvestmentReview,
  'readiness-pack': cmdReadinessPack,
  'readiness-report': cmdReadinessReport,
  pack: cmdPack,
  'closeout-package': cmdCloseoutPackage,
  'evidence-graph': cmdEvidenceGraph,
  'evidence-readiness-audit': cmdEvidenceReadinessAudit,
  'evidence-artifacts-materialize': cmdEvidenceArtifactsMaterialize,
  'maintainer-decision-journal': cmdMaintainerDecisionJournal,
  'inspection-evidence-intake': cmdInspectionEvidenceIntake,
  'inspection-evidence-quarantine': cmdInspectionEvidenceQuarantine,
  'inspection-evidence-validate': cmdInspectionEvidenceValidate,
  'inspection-evidence-authorize': cmdInspectionEvidenceAuthorize,
  'inspection-evidence-attach': cmdInspectionEvidenceAttach,
  'inspection-evidence-regenerate-readiness': cmdInspectionEvidenceRegenerateReadiness,
  'inspection-evidence-promotion-dry-run': cmdInspectionEvidencePromotionDryRun,
  'stage5b-evidence-audit': cmdStage5bEvidenceAudit,
  'stage5b-evidence-source-kit': cmdStage5bEvidenceSourceKit,
  'stage5b-evidence-source-preflight': cmdStage5bEvidenceSourcePreflight,
  'stage5b-evidence-review-dry-run': cmdStage5bEvidenceReviewDryRun,
  'stage5b-evidence-attachment-controller': cmdStage5bEvidenceAttachmentController,
  'stage5b-surrogate-inspection-validation': cmdStage5bSurrogateInspectionValidation,
  'stage5b-evidence-pipeline-doctor': cmdStage5bEvidencePipelineDoctor,
  'stabilization-review': cmdStabilizationReview,
  'generate-standard-docs': cmdGenerateStandardDocs,
  'inspection-plan': cmdInspectionPlan,
  'export-inspection-requirements': runExportInspectionRequirements,
  'annotate-inspection-svg': runAnnotateInspectionSvg,
  'manufacturing-action-dataset': cmdManufacturingActionDataset,
  'inspection-plan-release-record': cmdInspectionPlanReleaseRecord,
  'inspection-result-normalize': cmdInspectionResultNormalize,
  ingest: cmdIngest,
  'analyze-part': cmdAnalyzePart,
  'quality-link': cmdQualityLink,
  'review-pack': cmdReviewPack,
  'review-context': cmdReviewContext,
  'compare-rev': cmdCompareRev,
  design: async (args) => cmdDesign(args.join(' ')),
  sweep: cmdSweep,
  draw: cmdDraw,
  fem: cmdFem,
  tolerance: cmdTolerance,
  report: cmdReport,
  validate: async (args) => {
    const flags = args.filter((arg) => arg.startsWith('--'));
    const configArg = args.find((arg) => !arg.startsWith('--'));
    await cmdValidate(configArg, flags);
  },
  'validate-config': cmdValidateConfig,
  'migrate-config': cmdMigrateConfig,
  dfm: cmdDfm,
  inspect: cmdInspect,
  'retrofit-check': cmdRetrofitCheck,
  serve: cmdServe,
});

export const CLI_DISPATCH_COMMANDS = listDispatchableCliCommandNames(CLI_COMMAND_HANDLERS);

async function main() {
  const argv = process.argv.slice(2);
  const command = argv[0] || '';
  if (command && !PROOF_LINEAGE_CLI_COMMANDS.has(command)) {
    const { options } = parseCliArgs(argv.slice(1));
    strictProofLineageOption(command, options, { supported: false });
  }
  await dispatchCliCommand({
    argv,
    usage: USAGE,
    allUsage: ALL_USAGE,
    renderCommandUsage,
    printRuntimeDiagnostics,
    commands: CLI_COMMAND_HANDLERS,
    projectRoot: PROJECT_ROOT,
  });
}

function resolveConfigCommandInput(rawArgs = []) {
  const { positional, options } = parseCliArgs(rawArgs);
  const configPath = resolveMaybe(positional[0]);
  const outputPath = normalizeJsonOutputPath(options.out);
  const outDir = buildDefaultOutputDir(outputPath || options['out-dir']);
  const stem = deriveArtifactStem(outputPath || configPath || 'manufacturing_output', 'manufacturing_output');
  return { configPath, options, outputPath, outDir, stem };
}

function resolveReadinessBuilderInput(rawArgs = []) {
  const { positional, options } = parseCliArgs(rawArgs);
  const configPath = resolveMaybe(positional[0]);
  const reviewPackPath = resolveMaybe(options['review-pack']);
  const outputPath = normalizeJsonOutputPath(options.out);
  const outDir = buildDefaultOutputDir(outputPath || options['out-dir']);
  const stem = deriveArtifactStem(outputPath || reviewPackPath || configPath || 'readiness_output', 'readiness_output');
  return { positional, options, configPath, reviewPackPath, outputPath, outDir, stem };
}

function resolvePackInput(rawArgs = []) {
  const { positional, options } = parseCliArgs(rawArgs);
  const readinessPath = resolveMaybe(options.readiness || positional[0]);
  const outputPath = options.out ? resolveMaybe(requireOptionValue('--out', options.out)) : null;
  const outDir = buildDefaultOutputDir(outputPath || options['out-dir']);
  const stem = deriveArtifactStem(outputPath || readinessPath || 'release_bundle', 'release_bundle');
  return { positional, options, readinessPath, outputPath, outDir, stem };
}

async function loadCanonicalReviewPackInput(rawArgs = [], command, {
  requireAuthoritativeLineage = false,
} = {}) {
  const input = resolveReadinessBuilderInput(rawArgs);
  if (!input.reviewPackPath) return null;

  requireExistingInputFile('review-pack', input.reviewPackPath);
  let reviewPackSnapshot = null;
  let reviewPack;
  if (requireAuthoritativeLineage) {
    reviewPackSnapshot = await readRevisionLineageFileSnapshot({
      projectRoot: PROJECT_ROOT,
      path: repoRelativePath(input.reviewPackPath),
    });
    try {
      reviewPack = parseInspectionEvidenceJsonBytes(reviewPackSnapshot.bytes, {
        requireCanonical: false,
      });
    } catch (error) {
      throw new Error(`${command} proof review pack is not valid JSON: ${error.message}`);
    }
  } else {
    reviewPack = await readJsonFile(input.reviewPackPath);
  }
  assertCanonicalReviewPackDocument(reviewPack, input.reviewPackPath, command);
  return { ...input, reviewPack, reviewPackSnapshot };
}

function assertCanonicalReviewPackDocument(reviewPack, pathValue, command) {
  buildAfArtifactContractFromDocument({
    jobType: command,
    target: 'review_pack',
    document: reviewPack,
    path: pathValue,
    strictReentry: true,
  });
  return reviewPack;
}

async function loadCanonicalReadinessReportInput(filePath, command, label = 'readiness report') {
  requireExistingInputFile(label, filePath);
  const readinessReport = await readJsonFile(filePath);
  buildAfArtifactContractFromDocument({
    jobType: command,
    target: 'readiness_report',
    document: readinessReport,
    path: filePath,
    strictReentry: true,
  });
  return readinessReport;
}

async function loadCanonicalReadinessSupportArtifacts(options = {}, command) {
  const processPlanPath = resolveMaybe(options['process-plan']);
  const qualityRiskPath = resolveMaybe(options['quality-risk']);
  const processPlan = processPlanPath
    ? await loadCanonicalCArtifact('process_plan', processPlanPath, command, 'process-plan')
    : null;
  const qualityRisk = qualityRiskPath
    ? await loadCanonicalCArtifact('quality_risk', qualityRiskPath, command, 'quality-risk')
    : null;
  return {
    processPlanPath,
    qualityRiskPath,
    processPlan,
    qualityRisk,
  };
}

async function loadCanonicalCArtifact(kind, filePath, command, label) {
  requireExistingInputFile(label, filePath);
  const artifact = await readJsonFile(filePath);
  assertValidCArtifact(kind, artifact, {
    command,
    path: filePath,
  });
  return artifact;
}

async function resolveOptionalDocsManifest({ explicitPath = null, readinessPath = null } = {}) {
  const warnings = [];
  const candidates = explicitPath
    ? [resolve(explicitPath)]
    : [
        join(dirname(readinessPath), 'standard_docs_manifest.json'),
        join(dirname(readinessPath), 'standard-docs', 'standard_docs_manifest.json'),
        join(dirname(readinessPath), 'standard_docs', 'standard_docs_manifest.json'),
      ];

  for (const candidate of candidates) {
    if (!existsSync(candidate)) continue;
    try {
      const manifest = await loadCanonicalCArtifact(
        'docs_manifest',
        candidate,
        'pack',
        explicitPath ? 'docs-manifest' : 'auto-discovered docs-manifest'
      );
      return {
        docsManifestPath: candidate,
        docsManifest: manifest,
        warnings,
      };
    } catch (error) {
      if (explicitPath) throw error;
      warnings.push(`Skipped auto-discovered docs manifest at ${candidate}: ${error.message}`);
    }
  }

  return {
    docsManifestPath: null,
    docsManifest: null,
    warnings,
  };
}

function emitConfigWarnings(summary) {
  for (const warning of summary?.warnings || []) {
    console.warn(`Warning: ${warning}`);
  }
}

async function loadConfigDocumentForCli(filepath) {
  const result = await loadConfigWithDiagnostics(filepath);
  emitConfigWarnings(result.summary);
  return result;
}

async function loadConfigForCli(filepath) {
  const result = await loadConfigDocumentForCli(filepath);
  return result.config;
}

async function buildCliManifest({
  command,
  status = 'succeeded',
  configPath = null,
  configSummary = null,
  config = null,
  profileName = null,
  artifacts = [],
  primaryOutputPath = null,
  outputDir = null,
  warnings = [],
  deprecations = [],
  details = undefined,
  related = undefined,
  effectivePolicy = null,
  revisionLineage = null,
  timestamps = null,
  manifestPath = null,
}) {
  const ruleProfile = config
    ? await loadRuleProfile(PROJECT_ROOT, config, {
        profileName,
        silent: true,
      })
    : null;

  const resolvedManifestPath = manifestPath || createManifestPath({
    primaryOutputPath,
    outputDir,
  });

  const manifest = await buildArtifactManifest({
    projectRoot: PROJECT_ROOT,
    interface: 'cli',
    command,
    jobType: command,
    status,
    configPath,
    configSummary,
    selectedProfile: profileName,
    ruleProfile: summarizeRuleProfile(ruleProfile),
    artifacts,
    warnings,
    deprecations,
    effectivePolicy,
    revisionLineage,
    ...(effectivePolicy?.proof_lineage === true ? {
      portablePathRoot: dirname(resolvedManifestPath),
    } : {}),
    timestamps: timestamps || {
      created_at: nowIso(),
      started_at: nowIso(),
      finished_at: nowIso(),
    },
    details,
    related,
  });
  return { manifest, manifestPath: resolvedManifestPath };
}

async function writeCliManifest(options) {
  const { manifest, manifestPath } = await buildCliManifest(options);
  return writeArtifactManifest(manifestPath, manifest);
}

function resolveOutputManifestStatus({ warnings = [], errors = [] } = {}) {
  if (errors.length > 0) return 'fail';
  if (warnings.length > 0) return 'warning';
  return 'pass';
}

function drawingQualityManifestWarnings(drawingQuality = null) {
  if (!drawingQuality || typeof drawingQuality !== 'object') return [];
  const warnings = [];
  const status = String(drawingQuality.status || '').trim().toLowerCase();
  if (status && status !== 'pass') {
    warnings.push(`Drawing quality status: ${status}.`);
  }
  for (const issue of drawingQuality.blocking_issues || []) {
    const message = typeof issue === 'string' ? issue : issue?.message;
    if (message) warnings.push(`Drawing quality blocker: ${message}`);
  }
  for (const warning of drawingQuality.warnings || []) {
    if (typeof warning === 'string' && warning.trim()) {
      warnings.push(`Drawing quality warning: ${warning.trim()}`);
    }
  }
  return uniqueStrings(warnings);
}

async function emitOutputManifestSafe({
  command,
  commandArgs = [],
  repoContext,
  startedAt,
  inputPath = null,
  inputRecord,
  effectiveInput = null,
  primaryOutputPath = null,
  outputDir = null,
  baseName = null,
  outputs = [],
  linkedArtifacts = {},
  warnings = [],
  errors = [],
  status = undefined,
}) {
  try {
    const finishedAt = nowIso();
    const manifest = await buildOutputManifest({
      projectRoot: PROJECT_ROOT,
      repoContext,
      command,
      commandArgs,
      inputPath,
      inputRecord,
      effectiveInput,
      outputs,
      linkedArtifacts,
      warnings,
      errors,
      status: status || resolveOutputManifestStatus({ warnings, errors }),
      timings: {
        startedAt,
        finishedAt,
      },
    });
    const manifestPath = createOutputManifestPath({
      primaryOutputPath,
      outputDir,
      inputPath,
      baseName,
      command,
    });
    return await writeOutputManifest(manifestPath, manifest);
  } catch (error) {
    console.error(`Output manifest warning: ${error.message}`);
    return null;
  }
}

function resolveManifestOutputPath(options = {}) {
  const rawPath = options['manifest-out'];
  if (rawPath === undefined) return null;
  return resolveMaybe(requireOptionValue('--manifest-out', rawPath));
}

function createInputArtifactEntries({ configPath = null, inputPath = null, inputType = null, inputLabel = null } = {}) {
  const artifacts = [];
  if (configPath) {
    artifacts.push(createArtifactEntry('config.input', configPath, {
      label: 'Input config',
      scope: 'internal',
      stability: 'stable',
    }));
  }
  if (inputPath && inputType) {
    artifacts.push(createArtifactEntry(inputType, inputPath, {
      label: inputLabel,
      scope: 'internal',
      stability: 'stable',
    }));
  }
  return artifacts;
}

function createAnalysisExportEntries(result, prefix) {
  return createExportArtifactEntries(result?.exports || [], prefix);
}

async function writeStdoutCommandManifest({
  manifestPath = null,
  command,
  status = 'succeeded',
  configPath = null,
  configSummary = null,
  config = null,
  inputPath = null,
  inputType = null,
  inputLabel = null,
  artifacts = [],
  details = undefined,
}) {
  if (!manifestPath) return null;

  return writeCliManifest({
    command,
    status,
    configPath,
    configSummary,
    config,
    manifestPath,
    artifacts: [
      ...createInputArtifactEntries({ configPath, inputPath, inputType, inputLabel }),
      ...artifacts,
    ],
    details,
  });
}

function defaultMigratedConfigPath(configPath, format) {
  const parsed = parse(configPath);
  return resolve(parsed.dir, `${parsed.name}.migrated.${format === 'json' ? 'json' : 'toml'}`);
}

function summarizeConfigValidation(label, validation, { strict = false } = {}) {
  const { summary } = validation;
  const effectiveValid = validation.valid && (!strict || summary.warnings.length === 0);
  console.log(`${effectiveValid ? 'VALID' : 'INVALID'}: ${label}`);
  console.log(`  Errors: ${summary.errors.length}`);
  console.log(`  Warnings: ${summary.warnings.length}${strict ? ' (strict mode)' : ''}`);
  console.log(`  Config version: ${summary.input_version ?? 'legacy'} -> ${summary.target_version}`);

  if (summary.changed_fields.length > 0) {
    console.log('  Changed fields:');
    for (const entry of summary.changed_fields) console.log(`    - ${entry}`);
  }
  if (summary.deprecated_fields.length > 0) {
    console.log('  Deprecated fields:');
    for (const entry of summary.deprecated_fields) console.log(`    - ${entry}`);
  }
  if (summary.errors.length > 0) {
    console.log('  Errors:');
    for (const entry of summary.errors) console.log(`    - ${entry}`);
  }
  if (summary.manual_follow_up.length > 0) {
    console.log('  Manual follow-up:');
    for (const entry of summary.manual_follow_up) console.log(`    - ${entry}`);
  }

  return effectiveValid;
}

async function loadRuntimeData(options = {}) {
  const runtimePath = resolveMaybe(options.runtime);
  if (!runtimePath) return null;
  return readJsonFile(runtimePath);
}

function uniqueStrings(values = []) {
  return [...new Set(
    values
      .filter((value) => typeof value === 'string' && value.trim())
      .map((value) => value.trim())
  )];
}

function mergeSourceArtifactRefs(primary = [], secondary = []) {
  const merged = [];
  const seen = new Set();
  for (const ref of [...primary, ...secondary]) {
    if (!ref?.artifact_type || !ref?.role) continue;
    const key = `${ref.artifact_type}|${ref.path || ''}|${ref.role}|${ref.label || ''}`;
    if (seen.has(key)) continue;
    seen.add(key);
    merged.push({
      artifact_type: ref.artifact_type,
      path: ref.path || null,
      role: ref.role,
      label: ref.label || null,
    });
  }
  return merged;
}

function buildCSourceArtifactRefs({ configPath = null, runtimePath = null } = {}) {
  return [
    configPath ? buildSourceArtifactRef('config', configPath, 'input', 'Input config') : null,
    runtimePath ? buildSourceArtifactRef('runtime', runtimePath, 'input', 'Runtime JSON') : null,
  ].filter(Boolean);
}

function buildCanonicalArtifactDescriptor(kind, contract = null) {
  return {
    json_is_source_of_truth: true,
    artifact_type: kind,
    artifact_filename: contract?.primary_output || `${kind}.json`,
    derived_outputs: contract?.derived_outputs || [],
    rationale: kind === 'readiness_report'
      ? 'readiness_report.json is the canonical C artifact; downstream docs and bundles derive from it.'
      : 'This JSON artifact is the canonical machine-readable source for the downstream C output.',
  };
}

function buildProcessPlanCoverage(processPlan = {}, sourceArtifactCount = 0) {
  return {
    process_step_count: (processPlan.process_flow || []).length,
    key_inspection_point_count: (processPlan.key_inspection_points || []).length,
    automation_candidate_count: (processPlan.automation_candidates || []).length,
    source_artifact_count: sourceArtifactCount,
  };
}

function buildQualityRiskCoverage(qualityRisk = {}, sourceArtifactCount = 0) {
  return {
    critical_dimension_count: (qualityRisk.critical_dimensions || []).length,
    quality_risk_count: (qualityRisk.quality_risks || []).length,
    quality_gate_count: (qualityRisk.quality_gates || []).length,
    source_artifact_count: sourceArtifactCount,
  };
}

function buildStabilizationCoverage(stabilizationReview = {}, sourceArtifactCount = 0) {
  const runtimeSummary = stabilizationReview.analysis_basis?.runtime_summary || {};
  return {
    station_runtime_review_count: (stabilizationReview.station_runtime_review || []).length,
    runtime_station_count: runtimeSummary.runtime_station_count || 0,
    stations_over_target_count: (runtimeSummary.stations_over_target || []).length,
    runtime_informed: Boolean(runtimeSummary.runtime_informed),
    source_artifact_count: sourceArtifactCount,
  };
}

function buildReadinessCoverage(report = {}, sourceArtifactCount = 0) {
  return {
    required_section_count: 7,
    available_section_count: [
      report.product_review,
      report.process_plan,
      report.line_plan,
      report.quality_risk,
      report.investment_review,
      report.summary,
      report.decision_summary,
    ].filter(Boolean).length,
    optional_stabilization_review: Boolean(report.stabilization_review),
    process_step_count: (report.process_plan?.process_flow || []).length,
    quality_gate_count: (report.quality_risk?.quality_gates || []).length,
    source_artifact_count: sourceArtifactCount,
  };
}

function withCArtifactEnvelope(payload, {
  kind,
  command,
  generatedAt,
  warnings = [],
  coverage = {},
  confidence,
  sourceArtifactRefs = [],
}) {
  const contract = getCCommandContract(command);
  return {
    ...payload,
    schema_version: C_ARTIFACT_SCHEMA_VERSION,
    artifact_type: kind,
    generated_at: payload.generated_at || generatedAt,
    warnings: uniqueStrings([...(payload.warnings || []), ...warnings]),
    coverage: payload.coverage || coverage,
    confidence: payload.confidence || confidence,
    source_artifact_refs: mergeSourceArtifactRefs(payload.source_artifact_refs || [], sourceArtifactRefs),
    canonical_artifact: payload.canonical_artifact || buildCanonicalArtifactDescriptor(kind, contract),
    contract: payload.contract || contract,
  };
}

function annotateReadinessArtifacts(report, {
  configPath = null,
  runtimePath = null,
  configWarnings = [],
} = {}) {
  const sourceArtifactRefs = buildCSourceArtifactRefs({ configPath, runtimePath });
  const generatedAt = report.generated_at || nowIso();
  const sharedWarnings = uniqueStrings(configWarnings);
  const sourceArtifactCount = sourceArtifactRefs.length;

  report.process_plan = withCArtifactEnvelope(report.process_plan, {
    kind: 'process_plan',
    command: 'process-plan',
    generatedAt,
    warnings: sharedWarnings,
    coverage: buildProcessPlanCoverage(report.process_plan, sourceArtifactCount),
    confidence: {
      level: 'heuristic',
      score: 0.56,
      rationale: 'Process plan is derived from config, DFM, and heuristics and still requires site-specific engineering validation.',
    },
    sourceArtifactRefs,
  });

  report.quality_risk = withCArtifactEnvelope(report.quality_risk, {
    kind: 'quality_risk',
    command: 'quality-risk',
    generatedAt,
    warnings: sharedWarnings,
    coverage: buildQualityRiskCoverage(report.quality_risk, sourceArtifactCount),
    confidence: {
      level: 'heuristic',
      score: 0.58,
      rationale: 'Quality-risk output packages rule-based readiness signals and should be validated against plant quality systems.',
    },
    sourceArtifactRefs,
  });

  if (report.stabilization_review) {
    const runtimeInformed = Boolean(report.stabilization_review.analysis_basis?.runtime_summary?.runtime_informed);
    report.stabilization_review = withCArtifactEnvelope(report.stabilization_review, {
      kind: 'stabilization_review',
      command: 'stabilization-review',
      generatedAt,
      warnings: sharedWarnings,
      coverage: buildStabilizationCoverage(report.stabilization_review, sourceArtifactCount),
      confidence: {
        level: runtimeInformed ? 'medium' : 'heuristic',
        score: runtimeInformed ? 0.7 : 0.46,
        rationale: runtimeInformed
          ? 'Stabilization review combines supplied runtime data with heuristic bottleneck interpretation.'
          : 'Without runtime data, stabilization review remains a heuristic-only readiness aid.',
      },
      sourceArtifactRefs,
    });
  }

  return withCArtifactEnvelope(report, {
    kind: 'readiness_report',
    command: 'readiness-report',
    generatedAt,
    warnings: uniqueStrings([
      ...sharedWarnings,
      ...(report.process_plan?.warnings || []),
      ...(report.quality_risk?.warnings || []),
      ...(report.stabilization_review?.warnings || []),
    ]),
    coverage: buildReadinessCoverage(report, sourceArtifactCount),
    confidence: {
      level: report.stabilization_review?.analysis_basis?.runtime_summary?.runtime_informed ? 'medium' : 'heuristic',
      score: report.stabilization_review?.analysis_basis?.runtime_summary?.runtime_informed ? 0.68 : 0.52,
      rationale: report.stabilization_review?.analysis_basis?.runtime_summary?.runtime_informed
        ? 'Readiness report packages heuristic planning outputs with supplied runtime-informed stabilization signals.'
        : 'Readiness report is derived from heuristic planning agents and should be refined with runtime evidence and plant review.',
    },
    sourceArtifactRefs,
  });
}

function markLegacyCompatibilityReadiness(report) {
  return {
    ...report,
    warnings: uniqueStrings([...(report.warnings || []), LEGACY_READINESS_REPORT_MESSAGE]),
    compatibility_mode: {
      type: 'legacy_config_compatibility',
      canonical_review_pack_backed: false,
      guidance: 'Use readiness-pack --review-pack or readiness-report --review-pack for canonical C output.',
    },
  };
}

async function runProductionReadiness(rawArgs = [], { persistArtifacts = true } = {}) {
  const { configPath, options, outputPath, outDir, stem } = resolveConfigCommandInput(rawArgs);
  if (!configPath) {
    console.error('Error: config file path required');
    process.exit(1);
  }

  const configDocument = await loadConfigDocumentForCli(configPath);
  const config = configDocument.config;
  const runtimeData = await loadRuntimeData(options);
  let report = await runReadinessReportWorkflow({
    freecadRoot: PROJECT_ROOT,
    runScript: runWithCliStderr,
    loadConfig: loadConfigForCli,
    configPath,
    config,
    options: {
      batchSize: ensureNumericOption('--batch', options.batch),
      profileName: options.profile || null,
      process: options.process || config?.manufacturing?.process || config?.process || null,
      material: options.material || config?.manufacturing?.material || config?.material || null,
      site: options.site || null,
      runtimeData,
      onStderr: (text) => process.stderr.write(text),
    },
  });
  report = annotateReadinessArtifacts(report, {
    configPath,
    runtimePath: resolveMaybe(options.runtime),
    configWarnings: configDocument.summary?.warnings || [],
  });

  const resolvedOutputPath = outputPath || artifactPathFor(outDir, stem, '_readiness_report.json');
  const artifacts = persistArtifacts
    ? await writeReadinessArtifacts(resolvedOutputPath, report, { projectRoot: PROJECT_ROOT })
    : null;
  return {
    report,
    artifacts,
    config,
    configPath,
    configSummary: configDocument.summary,
    profileName: options.profile || null,
    outputPath,
    outDir,
    stem,
  };
}

async function writeAgentArtifact(outputPath, fallbackDir, stem, suffix, payload) {
  const targetPath = outputPath || artifactPathFor(fallbackDir, stem, suffix);
  const kind = payload?.artifact_type || null;
  const jsonPath = kind
    ? await writeValidatedCArtifact(targetPath, kind, payload, { command: payload.contract?.command || undefined })
    : await writeJsonFile(targetPath, payload);
  return { json: jsonPath };
}

async function cmdProductionReview(rawArgs = []) {
  const { outputPath, outDir, stem } = resolveConfigCommandInput(rawArgs);
  const {
    report,
    config,
    configPath,
    configSummary,
    profileName,
  } = await runProductionReadiness(rawArgs, { persistArtifacts: false });
  const artifacts = await writeAgentArtifact(outputPath, outDir, stem, '_product_review.json', report.product_review);
  const manifestPath = await writeCliManifest({
    command: 'review',
    configPath,
    configSummary,
    config,
    profileName,
    primaryOutputPath: artifacts.json,
    artifacts: [
      createArtifactEntry('review.product.json', artifacts.json, { label: 'Product review JSON' }),
    ],
  });
  console.log(`Product review: ${artifacts.json}`);
  console.log(`Manifest: ${manifestPath}`);
  console.log(`  Part type: ${report.product_review.summary.part_type}`);
  console.log(`  DFM score: ${report.product_review.summary.dfm_score ?? 'n/a'}`);
}

async function cmdProcessPlan(rawArgs = []) {
  const reviewPackInput = await loadCanonicalReviewPackInput(rawArgs, 'process-plan');
  if (reviewPackInput) {
    const payload = buildProcessPlanFromReviewPack({
      reviewPack: reviewPackInput.reviewPack,
      reviewPackPath: reviewPackInput.reviewPackPath,
    });
    const artifacts = await writeAgentArtifact(
      reviewPackInput.outputPath,
      reviewPackInput.outDir,
      reviewPackInput.stem,
      '_process_plan.json',
      payload
    );
    const manifestPath = await writeCliManifest({
      command: 'process-plan',
      primaryOutputPath: artifacts.json,
      artifacts: [
        createArtifactEntry('review.process-plan.json', artifacts.json, { label: 'Process plan JSON' }),
        createArtifactEntry('input.review-pack', reviewPackInput.reviewPackPath, {
          label: 'Review pack JSON',
          scope: 'internal',
        }),
      ],
    });
    console.log(`Process plan: ${artifacts.json}`);
    console.log(`Manifest: ${manifestPath}`);
    console.log(`  Steps: ${payload.process_flow.length}`);
    console.log(`  Source: ${reviewPackInput.reviewPackPath}`);
    return;
  }

  const { outputPath, outDir, stem } = resolveConfigCommandInput(rawArgs);
  const {
    report,
    config,
    configPath,
    configSummary,
    profileName,
  } = await runProductionReadiness(rawArgs, { persistArtifacts: false });
  const artifacts = await writeAgentArtifact(outputPath, outDir, stem, '_process_plan.json', report.process_plan);
  const manifestPath = await writeCliManifest({
    command: 'process-plan',
    configPath,
    configSummary,
    config,
    profileName,
    primaryOutputPath: artifacts.json,
    artifacts: [
      createArtifactEntry('review.process-plan.json', artifacts.json, { label: 'Process plan JSON' }),
    ],
  });
  console.log(`Process plan: ${artifacts.json}`);
  console.log(`Manifest: ${manifestPath}`);
  console.log(`  Steps: ${report.process_plan.process_flow.length}`);
}

async function cmdLinePlan(rawArgs = []) {
  const { outputPath, outDir, stem } = resolveConfigCommandInput(rawArgs);
  const {
    report,
    config,
    configPath,
    configSummary,
    profileName,
  } = await runProductionReadiness(rawArgs, { persistArtifacts: false });
  const artifacts = await writeAgentArtifact(outputPath, outDir, stem, '_line_plan.json', report.line_plan);
  const manifestPath = await writeCliManifest({
    command: 'line-plan',
    configPath,
    configSummary,
    config,
    profileName,
    primaryOutputPath: artifacts.json,
    artifacts: [
      createArtifactEntry('review.line-plan.json', artifacts.json, { label: 'Line plan JSON' }),
    ],
  });
  console.log(`Line layout support: ${artifacts.json}`);
  console.log(`Manifest: ${manifestPath}`);
  console.log(`  Stations: ${report.line_plan.station_concept.length}`);
}

async function cmdQualityRisk(rawArgs = []) {
  const reviewPackInput = await loadCanonicalReviewPackInput(rawArgs, 'quality-risk');
  if (reviewPackInput) {
    const payload = buildQualityRiskFromReviewPack({
      reviewPack: reviewPackInput.reviewPack,
      reviewPackPath: reviewPackInput.reviewPackPath,
    });
    const artifacts = await writeAgentArtifact(
      reviewPackInput.outputPath,
      reviewPackInput.outDir,
      reviewPackInput.stem,
      '_quality_risk.json',
      payload
    );
    const manifestPath = await writeCliManifest({
      command: 'quality-risk',
      primaryOutputPath: artifacts.json,
      artifacts: [
        createArtifactEntry('review.quality-risk.json', artifacts.json, { label: 'Quality risk JSON' }),
        createArtifactEntry('input.review-pack', reviewPackInput.reviewPackPath, {
          label: 'Review pack JSON',
          scope: 'internal',
        }),
      ],
    });
    console.log(`Quality / traceability pack: ${artifacts.json}`);
    console.log(`Manifest: ${manifestPath}`);
    console.log(`  Critical dimensions: ${payload.critical_dimensions.length}`);
    console.log(`  Source: ${reviewPackInput.reviewPackPath}`);
    return;
  }

  const { outputPath, outDir, stem } = resolveConfigCommandInput(rawArgs);
  const {
    report,
    config,
    configPath,
    configSummary,
    profileName,
  } = await runProductionReadiness(rawArgs, { persistArtifacts: false });
  const artifacts = await writeAgentArtifact(outputPath, outDir, stem, '_quality_risk.json', report.quality_risk);
  const manifestPath = await writeCliManifest({
    command: 'quality-risk',
    configPath,
    configSummary,
    config,
    profileName,
    primaryOutputPath: artifacts.json,
    artifacts: [
      createArtifactEntry('review.quality-risk.json', artifacts.json, { label: 'Quality risk JSON' }),
    ],
  });
  console.log(`Quality / traceability pack: ${artifacts.json}`);
  console.log(`Manifest: ${manifestPath}`);
  console.log(`  Critical dimensions: ${report.quality_risk.critical_dimensions.length}`);
}

async function cmdInvestmentReview(rawArgs = []) {
  const { outputPath, outDir, stem } = resolveConfigCommandInput(rawArgs);
  const {
    report,
    config,
    configPath,
    configSummary,
    profileName,
  } = await runProductionReadiness(rawArgs, { persistArtifacts: false });
  const artifacts = await writeAgentArtifact(outputPath, outDir, stem, '_investment_review.json', report.investment_review);
  const manifestPath = await writeCliManifest({
    command: 'investment-review',
    configPath,
    configSummary,
    config,
    profileName,
    primaryOutputPath: artifacts.json,
    artifacts: [
      createArtifactEntry('review.investment-review.json', artifacts.json, { label: 'Investment review JSON' }),
    ],
  });
  console.log(`Cost / investment review: ${artifacts.json}`);
  console.log(`Manifest: ${manifestPath}`);
  console.log(`  Unit cost: ${report.investment_review.cost_breakdown.unit_cost ?? 'n/a'}`);
}

async function cmdReadinessPack(rawArgs = [], {
  manifestCommand = 'readiness-pack',
  optionalReviewPack = false,
  outputLabel = 'Readiness pack',
} = {}) {
  const parsedInput = resolveReadinessBuilderInput(rawArgs);
  const requireAuthoritativeLineage = strictProofLineageOption(manifestCommand, parsedInput.options);
  if (requireAuthoritativeLineage && parsedInput.configPath) {
    throw new Error(`${manifestCommand} --proof-lineage is available only with --review-pack; positional config compatibility mode is proof-ineligible.`);
  }
  const reviewPackInput = await loadCanonicalReviewPackInput(rawArgs, manifestCommand, {
    requireAuthoritativeLineage,
  });
  if (!reviewPackInput) {
    if (requireAuthoritativeLineage) {
      throw new Error(`${manifestCommand} --proof-lineage requires --review-pack <review_pack.json>.`);
    }
    if (optionalReviewPack) return false;
    console.error('Error: readiness-pack requires --review-pack <review_pack.json>');
    process.exit(1);
  }

  const {
    processPlanPath,
    qualityRiskPath,
    processPlan,
    qualityRisk,
  } = await loadCanonicalReadinessSupportArtifacts(reviewPackInput.options, manifestCommand);

  if (requireAuthoritativeLineage && (processPlanPath || qualityRiskPath)) {
    throw new Error(`${manifestCommand} --proof-lineage derives process-plan and quality-risk from the bound review pack; prebuilt support artifacts are not proof-eligible.`);
  }

  assertRegularReadinessPackHasNoInspectionEvidenceClaim(reviewPackInput.reviewPack);

  const report = buildReadinessReportFromReviewPack({
    reviewPack: reviewPackInput.reviewPack,
    reviewPackPath: reviewPackInput.reviewPackSnapshot?.path
      || repoRelativePath(reviewPackInput.reviewPackPath),
    reviewPackSnapshot: reviewPackInput.reviewPackSnapshot,
    requireAuthoritativeLineage,
    processPlan,
    qualityRisk,
  });
  const outputPath = reviewPackInput.outputPath || artifactPathFor(
    reviewPackInput.outDir,
    reviewPackInput.stem,
    '_readiness_report.json'
  );
  const artifacts = await writeCanonicalReadinessArtifacts(outputPath, report, {
    projectRoot: PROJECT_ROOT,
    reviewPackSnapshot: reviewPackInput.reviewPackSnapshot,
    requireAuthoritativeLineage,
  });
  const reviewPackManifestEntry = createArtifactEntry('input.review-pack', reviewPackInput.reviewPackPath, {
    label: 'Review pack JSON',
    scope: 'internal',
  });
  if (reviewPackInput.reviewPackSnapshot) {
    reviewPackManifestEntry.precomputed = {
      exists: true,
      size_bytes: reviewPackInput.reviewPackSnapshot.size_bytes,
      sha256: reviewPackInput.reviewPackSnapshot.sha256,
    };
  }
  const manifestPath = await writeCliManifest({
    command: manifestCommand,
    primaryOutputPath: artifacts.json,
    artifacts: [
      createArtifactEntry('review.readiness.json', artifacts.json, { label: 'Readiness report JSON' }),
      createArtifactEntry('review.readiness.markdown', artifacts.markdown, { label: 'Readiness report Markdown' }),
      reviewPackManifestEntry,
      ...(processPlanPath ? [createArtifactEntry('input.process-plan', processPlanPath, {
        label: 'Process plan JSON',
        scope: 'internal',
      })] : []),
      ...(qualityRiskPath ? [createArtifactEntry('input.quality-risk', qualityRiskPath, {
        label: 'Quality risk JSON',
        scope: 'internal',
      })] : []),
    ],
    ...(requireAuthoritativeLineage ? {
      effectivePolicy: { proof_lineage: true },
      revisionLineage: report.revision_lineage,
      details: {
        proof_lineage: {
          required: true,
          mode: 'proof',
          review_pack_path: report.revision_lineage.parents.find(
            (parent) => parent.role === 'review_pack'
          )?.path || null,
          review_pack_sha256: reviewPackInput.reviewPackSnapshot.sha256,
          review_pack_size_bytes: reviewPackInput.reviewPackSnapshot.size_bytes,
          config_sha256: report.revision_lineage.identity.config_sha256,
        },
      },
      timestamps: {
        created_at: report.generated_at,
        started_at: report.generated_at,
        finished_at: report.generated_at,
      },
    } : {}),
  });
  console.log(`${outputLabel} JSON: ${artifacts.json}`);
  console.log(`${outputLabel} Markdown: ${artifacts.markdown}`);
  console.log(`Manifest: ${manifestPath}`);
  console.log(`  Status: ${report.readiness_summary.status}`);
  console.log(`  Score: ${report.readiness_summary.score}`);
  console.log(`  Source: ${reviewPackInput.reviewPackPath}`);
  return true;
}

async function cmdReadinessReport(rawArgs = []) {
  if (await cmdReadinessPack(rawArgs, {
    manifestCommand: 'readiness-report',
    optionalReviewPack: true,
    outputLabel: 'Readiness report',
  })) {
    return;
  }

  const {
    report,
    artifacts,
    config,
    configPath,
    configSummary,
    profileName,
  } = await runProductionReadiness(rawArgs);
  const legacyReport = markLegacyCompatibilityReadiness(report);
  const manifestPath = await writeCliManifest({
    command: 'readiness-report',
    configPath,
    configSummary,
    config,
    profileName,
    primaryOutputPath: artifacts.json,
    artifacts: [
      createArtifactEntry('review.readiness.json', artifacts.json, { label: 'Readiness report JSON' }),
      createArtifactEntry('review.readiness.markdown', artifacts.markdown, { label: 'Readiness report Markdown' }),
    ],
    warnings: legacyReport.warnings || [],
    deprecations: [LEGACY_READINESS_REPORT_MESSAGE],
    details: {
      readiness_contract_mode: 'legacy_config_compatibility',
      canonical_review_pack_backed: false,
    },
  });
  await writeReadinessArtifacts(artifacts.json, legacyReport, { projectRoot: PROJECT_ROOT });
  console.warn(`Warning: ${LEGACY_READINESS_REPORT_MESSAGE}`);
  console.log(`Legacy readiness report JSON: ${artifacts.json}`);
  console.log(`Legacy readiness report Markdown: ${artifacts.markdown}`);
  console.log(`Manifest: ${manifestPath}`);
  console.log(`  Status: ${legacyReport.readiness_summary.status}`);
  console.log(`  Score: ${legacyReport.readiness_summary.score}`);
}

async function cmdPack(rawArgs = []) {
  const { readinessPath, options, outputPath, outDir, stem } = resolvePackInput(rawArgs);
  const requireAuthoritativeLineage = strictProofLineageOption('pack', options);
  if (!readinessPath) {
    console.error('Error: pack requires --readiness <readiness_report.json>');
    process.exit(1);
  }
  const generatedAt = options['generated-at'] === undefined
    ? null
    : requireOptionValue('--generated-at', options['generated-at'], 'fcad pack --readiness <readiness_report.json> --out <release_bundle.zip> [--generated-at <iso8601>]');
  if (generatedAt && Number.isNaN(Date.parse(generatedAt))) {
    console.error('Error: --generated-at must be parseable date/time text');
    process.exit(1);
  }

  const readinessReport = await loadCanonicalReadinessReportInput(readinessPath, 'pack', 'readiness report');
  const docsInput = await resolveOptionalDocsManifest({
    explicitPath: resolveMaybe(options['docs-manifest']),
    readinessPath,
  });
  if (docsInput.docsManifestPath && docsInput.docsManifest) {
    validateDocsManifestAgainstReadiness({
      readinessReport,
      readinessPath,
      docsManifest: docsInput.docsManifest,
      docsManifestPath: docsInput.docsManifestPath,
      projectRoot: PROJECT_ROOT,
      portablePathRoot: dirname(readinessPath),
    });
  }
  const resolvedOutputPath = outputPath || artifactPathFor(outDir, stem, '_release_bundle.zip');
  const result = await runReleaseBundleWorkflow({
    projectRoot: PROJECT_ROOT,
    readinessPath,
    readinessReport,
    outputPath: resolvedOutputPath,
    docsManifestPath: docsInput.docsManifestPath,
    docsManifest: docsInput.docsManifest,
    additionalWarnings: docsInput.warnings,
    generatedAt,
    requireAuthoritativeLineage,
  });

  const manifestPath = await writeCliManifest({
    command: 'pack',
    primaryOutputPath: result.bundle_zip_path,
    artifacts: [
      createArtifactEntry('release-bundle.zip', result.bundle_zip_path, { label: 'Release bundle ZIP' }),
      createArtifactEntry('release-bundle.manifest.json', result.manifest_path, { label: 'Release bundle manifest JSON' }),
      createArtifactEntry('release-bundle.checksums', result.checksums_path, { label: 'Release bundle checksums' }),
      createArtifactEntry('release-bundle.log.json', result.log_path, { label: 'Release bundle log JSON' }),
      createArtifactEntry('input.readiness-report', readinessPath, {
        label: 'Canonical readiness report JSON',
        scope: 'internal',
      }),
      ...(docsInput.docsManifestPath ? [createArtifactEntry('input.docs-manifest', docsInput.docsManifestPath, {
        label: 'Standard docs manifest JSON',
        scope: 'internal',
      })] : []),
    ],
    warnings: result.manifest.warnings || [],
    related: {
      release_bundle_manifest: result.manifest_path,
    },
    ...(requireAuthoritativeLineage ? {
      effectivePolicy: { proof_lineage: true },
      revisionLineage: readinessReport.revision_lineage,
      details: {
        proof_lineage: {
          required: true,
          mode: 'proof',
          config_sha256: readinessReport.revision_lineage?.identity?.config_sha256 || null,
        },
      },
      timestamps: {
        created_at: result.manifest.generated_at,
        started_at: result.manifest.generated_at,
        finished_at: result.manifest.generated_at,
      },
    } : {}),
  });

  console.log(`Release bundle ZIP: ${result.bundle_zip_path}`);
  console.log(`Release bundle manifest: ${result.manifest_path}`);
  console.log(`Release bundle checksums: ${result.checksums_path}`);
  console.log(`Release bundle log: ${result.log_path}`);
  console.log(`Manifest: ${manifestPath}`);
  console.log(`  Bundled artifacts: ${result.bundle_artifacts.length}`);
  console.log(`  Docs included: ${Boolean(docsInput.docsManifestPath)}`);
}

async function cmdStabilizationReview(rawArgs = []) {
  const { positional, options } = parseCliArgs(rawArgs);
  if (!options.runtime) {
    const baselinePath = resolveMaybe(options.baseline || positional[0]);
    const candidatePath = resolveMaybe(options.candidate || positional[1]);
    if (!baselinePath || !candidatePath) {
      console.error('Error: stabilization-review requires either --runtime <runtime.json> with a config input or two readiness-report JSON inputs.');
      process.exit(1);
    }

    const baselineReport = await loadCanonicalReadinessReportInput(
      baselinePath,
      'stabilization-review',
      'baseline readiness report'
    );
    const candidateReport = await loadCanonicalReadinessReportInput(
      candidatePath,
      'stabilization-review',
      'candidate readiness report'
    );
    const outputPath = normalizeJsonOutputPath(options.out);
    const outDir = buildDefaultOutputDir(outputPath || options['out-dir']);
    const stem = deriveArtifactStem(outputPath || candidatePath || baselinePath || 'stabilization_review', 'stabilization_review');
    const payload = buildStabilizationReviewFromReadinessReports({
      baselineReport,
      candidateReport,
      baselinePath,
      candidatePath,
    });
    const artifacts = await writeAgentArtifact(outputPath, outDir, stem, '_stabilization_review.json', payload);
    const manifestPath = await writeCliManifest({
      command: 'stabilization-review',
      primaryOutputPath: artifacts.json,
      artifacts: [
        createArtifactEntry('review.stabilization.json', artifacts.json, { label: 'Stabilization review JSON' }),
        createArtifactEntry('input.readiness.baseline', baselinePath, {
          label: 'Baseline readiness report JSON',
          scope: 'internal',
        }),
        createArtifactEntry('input.readiness.candidate', candidatePath, {
          label: 'Candidate readiness report JSON',
          scope: 'internal',
        }),
      ],
    });
    console.log(`Stabilization review: ${artifacts.json}`);
    console.log(`Manifest: ${manifestPath}`);
    console.log(`  Status change: ${payload.summary.status_change}`);
    console.log(`  Score delta: ${payload.summary.readiness_score_delta}`);
    return;
  }

  const { outputPath, outDir, stem } = resolveConfigCommandInput(rawArgs);

  const {
    report,
    config,
    configPath,
    configSummary,
    profileName,
  } = await runProductionReadiness(rawArgs, { persistArtifacts: false });
  if (!report.stabilization_review) {
    console.error('Error: stabilization review was not generated from the supplied inputs.');
    process.exit(1);
  }

  const artifacts = await writeAgentArtifact(outputPath, outDir, stem, '_stabilization_review.json', report.stabilization_review);
  const manifestPath = await writeCliManifest({
    command: 'stabilization-review',
    configPath,
    configSummary,
    config,
    profileName,
    primaryOutputPath: artifacts.json,
    artifacts: [
      createArtifactEntry('review.stabilization.json', artifacts.json, { label: 'Stabilization review JSON' }),
      createArtifactEntry('input.runtime', resolveMaybe(options.runtime), {
        label: 'Runtime JSON',
      }),
    ],
  });
  console.log(`Stabilization review: ${artifacts.json}`);
  console.log(`Manifest: ${manifestPath}`);
  console.log(`  Runtime basis: ${report.stabilization_review.summary.runtime_basis}`);
  console.log(`  Top bottlenecks: ${(report.stabilization_review.summary.top_bottlenecks || []).length}`);
}

async function cmdInspectionPlan(rawArgs = []) {
  const { options } = parseCliArgs(rawArgs);
  rejectUnsupportedOptions('inspection-plan', options, [
    'review-pack', 'revision-impact', 'readiness', 'config', 'requirements', 'scope', 'out', 'checksheet-out', 'request-out', 'result-template-out', 'generated-at', 'proof-lineage',
  ]);
  const requireAuthoritativeLineage = strictProofLineageOption('inspection-plan', options);
  const reviewPackOption = requireOptionValue('--review-pack', options['review-pack']);
  const revisionImpactOption = options['revision-impact'] ? requireOptionValue('--revision-impact', options['revision-impact']) : null;
  const readinessOption = options.readiness ? requireOptionValue('--readiness', options.readiness) : null;
  const configOption = options.config ? requireOptionValue('--config', options.config) : null;
  const requirementsOption = options.requirements ? requireOptionValue('--requirements', options.requirements) : null;
  const reviewPackPath = resolveMaybe(reviewPackOption);
  const revisionImpactPath = resolveMaybe(revisionImpactOption);
  const readinessPath = resolveMaybe(readinessOption);
  const configPath = resolveMaybe(configOption);
  const requirementsPath = resolveMaybe(requirementsOption);
  const scope = requireOptionValue('--scope', options.scope);
  const outputPath = resolveMaybe(requireOptionValue('--out', options.out));
  const checksheetPath = options['checksheet-out'] ? resolveMaybe(requireOptionValue('--checksheet-out', options['checksheet-out'])) : null;
  const requestPath = options['request-out'] ? resolveMaybe(requireOptionValue('--request-out', options['request-out'])) : null;
  const resultTemplatePath = options['result-template-out'] ? resolveMaybe(requireOptionValue('--result-template-out', options['result-template-out'])) : null;
  const generatedAt = options['generated-at'] === undefined ? nowIso() : requireOptionValue('--generated-at', options['generated-at']);
  if (!Number.isFinite(Date.parse(generatedAt))) throw new Error('--generated-at must be parseable ISO-8601 date/time text');
  if (requireAuthoritativeLineage && !configPath) {
    throw new Error('inspection-plan --proof-lineage requires --config <config.toml|json>.');
  }
  if (requireAuthoritativeLineage) {
    const proofRunRoot = dirname(reviewPackPath);
    const proofOutputPaths = [outputPath, checksheetPath, requestPath, resultTemplatePath].filter(Boolean);
    if (proofOutputPaths.some((pathValue) => dirname(resolve(pathValue)) !== proofRunRoot)) {
      throw new Error(
        'inspection-plan --proof-lineage outputs must share the review-pack run directory so run/ parents remain revalidatable.'
      );
    }
  }

  const plan = await createInspectionPlanFromPaths({
    projectRoot: PROJECT_ROOT,
    reviewPackPath: requireAuthoritativeLineage ? reviewPackOption : reviewPackPath,
    revisionImpactPath: requireAuthoritativeLineage ? revisionImpactOption : revisionImpactPath,
    readinessPath: requireAuthoritativeLineage ? readinessOption : readinessPath,
    configPath: requireAuthoritativeLineage ? configOption : configPath,
    requirementsPath: requireAuthoritativeLineage ? requirementsOption : requirementsPath,
    scope,
    generatedAt,
    requireAuthoritativeLineage,
  });
  const planJson = canonicalizeInspectionPlan(plan);
  const planSha = createHash('sha256').update(planJson).digest('hex');
  const plannedOutputs = [
    { type: 'inspection-plan.json', path: outputPath, label: 'Canonical inspection plan JSON', content: planJson },
    ...(checksheetPath ? [{ type: 'inspection-checksheet.csv', path: checksheetPath, label: 'Supplier/lab inspection checksheet CSV', content: renderInspectionChecksheet(plan) }] : []),
    ...(requestPath ? [{ type: 'supplier-inspection-request.md', path: requestPath, label: 'Supplier inspection request Markdown', content: renderSupplierInspectionRequest(plan, planSha) }] : []),
    ...(resultTemplatePath ? [{ type: 'inspection-result-template.csv', path: resultTemplatePath, label: 'Blank inspection result template CSV', content: renderInspectionResultTemplate(plan) }] : []),
  ];
  const manifestArtifacts = [
    ...plannedOutputs.map((entry) => ({
      ...createArtifactEntry(entry.type, entry.path, { label: entry.label }),
      precomputed: { exists: true, size_bytes: Buffer.byteLength(entry.content), sha256: createHash('sha256').update(entry.content).digest('hex') },
    })),
    createArtifactEntry('input.review-pack', reviewPackPath, { label: 'Canonical review pack JSON', scope: 'internal' }),
    ...(revisionImpactPath ? [createArtifactEntry('input.revision-impact', revisionImpactPath, { label: 'Canonical revision impact report JSON', scope: 'internal' })] : []),
    ...(readinessPath ? [createArtifactEntry('input.readiness-report', readinessPath, { label: 'Canonical readiness report JSON', scope: 'internal' })] : []),
    ...(configPath ? [createArtifactEntry('input.config', configPath, { label: 'Configuration input', scope: 'internal' })] : []),
    ...(requirementsPath ? [createArtifactEntry('input.inspection-requirements', requirementsPath, { label: 'Explicit inspection requirements JSON', scope: 'internal' })] : []),
  ];
  const manifestPath = createManifestPath({ primaryOutputPath: outputPath });
  const { manifest } = await buildCliManifest({
    command: 'inspection-plan',
    primaryOutputPath: outputPath,
    outputDir: dirname(outputPath),
    artifacts: manifestArtifacts,
    ...(requireAuthoritativeLineage ? {
      effectivePolicy: { proof_lineage: true },
      revisionLineage: plan.revision_lineage,
    } : {}),
    details: {
      scope,
      plan_id: plan.plan_id,
      human_release_required: true,
      inspection_evidence: false,
      source_snapshot: plan.source_snapshot,
      ...(requireAuthoritativeLineage ? {
        proof_lineage: {
          required: true,
          mode: 'proof',
          config_sha256: plan.revision_lineage?.identity?.config_sha256 || null,
        },
      } : {}),
    },
    timestamps: { created_at: generatedAt, started_at: generatedAt, finished_at: generatedAt },
  });
  const outputs = await writeInspectionPlanOutputs({
    projectRoot: PROJECT_ROOT,
    plan,
    outputPath,
    checksheetPath,
    requestPath,
    resultTemplatePath,
    additionalOutputs: [{ path: manifestPath, content: `${JSON.stringify(manifest, null, 2)}\n` }],
  });
  console.log(`Inspection plan: ${outputs.inspection_plan}`);
  if (outputs.checksheet) console.log(`Checksheet: ${outputs.checksheet}`);
  if (outputs.supplier_request) console.log(`Supplier request: ${outputs.supplier_request}`);
  if (outputs.result_template) console.log(`Result template: ${outputs.result_template}`);
  console.log(`Manifest: ${manifestPath}`);
  console.log(`  Status: ${plan.status}`);
  console.log('  Human release required: yes');
}

async function cmdManufacturingActionDataset(rawArgs = []) {
  const { positional, options } = parseCliArgs(rawArgs);
  if (positional.length > 0) {
    console.error('Error: manufacturing-action-dataset does not accept positional arguments');
    console.error(`  ${MANUFACTURING_ACTION_DATASET_USAGE}`);
    process.exit(1);
  }
  rejectUnsupportedOptions('manufacturing-action-dataset', options, [
    'config', 'review-pack', 'inspection-plan', 'robot-config', 'task-plan',
    'proof-lineage', 'generated-at', 'out-dir',
  ]);
  const proofLineage = strictProofLineageOption('manufacturing-action-dataset', options);
  if (!proofLineage) {
    console.error('Error: manufacturing-action-dataset requires --proof-lineage');
    console.error(`  ${MANUFACTURING_ACTION_DATASET_USAGE}`);
    process.exit(1);
  }

  const configPath = requireOptionValue('--config', options.config, MANUFACTURING_ACTION_DATASET_USAGE);
  const reviewPackPath = requireOptionValue('--review-pack', options['review-pack'], MANUFACTURING_ACTION_DATASET_USAGE);
  const inspectionPlanPath = requireOptionValue('--inspection-plan', options['inspection-plan'], MANUFACTURING_ACTION_DATASET_USAGE);
  const robotConfigPath = requireOptionValue('--robot-config', options['robot-config'], MANUFACTURING_ACTION_DATASET_USAGE);
  const taskPlanPath = requireOptionValue('--task-plan', options['task-plan'], MANUFACTURING_ACTION_DATASET_USAGE);
  const generatedAt = requireOptionValue('--generated-at', options['generated-at'], MANUFACTURING_ACTION_DATASET_USAGE);
  const outDir = requireOptionValue('--out-dir', options['out-dir'], MANUFACTURING_ACTION_DATASET_USAGE);

  try {
    const result = await generateManufacturingActionDataset({
      projectRoot: PROJECT_ROOT,
      configPath,
      reviewPackPath,
      inspectionPlanPath,
      robotConfigPath,
      taskPlanPath,
      generatedAt,
      proofLineage,
      outDir,
    });
    console.log(`Manufacturing action dataset: ${repoRelativePath(result.output_dir)}`);
    console.log(`  Status: ${result.status}`);
    console.log(`  Artifact ID: ${result.artifact_id}`);
    console.log('  Runtime: offline artifact-driven Node; FreeCAD and robot execution not used');
    console.log('  Boundary: synthetic demo only; no shop-floor data, computer vision, LeRobot export, training readiness, inspection evidence, readiness regeneration, or product release');
    console.log('  Human review required: yes');
    return result;
  } catch (error) {
    const code = typeof error?.code === 'string' && error.code ? `${error.code}: ` : '';
    console.error(`Error: ${code}${error?.message || String(error)}`);
    if (typeof error?.stage === 'string' && error.stage) console.error(`  Stage: ${error.stage}`);
    if (typeof error?.json_pointer === 'string' && error.json_pointer) console.error(`  Path: ${error.json_pointer}`);
    if (typeof error?.remediation === 'string' && error.remediation) console.error(`  Remediation: ${error.remediation}`);
    process.exit(1);
  }
}

async function cmdInspectionPlanReleaseRecord(rawArgs = []) {
  const { options } = parseCliArgs(rawArgs);
  rejectUnsupportedOptions('inspection-plan-release-record', options, ['inspection-plan', 'authorization', 'out']);
  const inspectionPlanPath = resolveMaybe(requireOptionValue('--inspection-plan', options['inspection-plan']));
  const authorizationPath = resolveMaybe(requireOptionValue('--authorization', options.authorization));
  const outputPath = resolveMaybe(requireOptionValue('--out', options.out));
  const record = await createInspectionPlanReleaseRecordFromPaths({
    projectRoot: PROJECT_ROOT,
    inspectionPlanPath,
    authorizationPath,
    generatorVersion: process.env.npm_package_version || '1.0.0',
  });
  const path = await writeInspectionPlanReleaseRecord({ projectRoot: PROJECT_ROOT, record, outputPath });
  console.log(`Inspection plan release record: ${path}`);
  console.log(`  State: ${record.state}`);
  console.log('  Scope: inspection execution only');
  console.log('  Inspection evidence: no');
}

async function cmdInspectionResultNormalize(rawArgs = []) {
  const { options } = parseCliArgs(rawArgs);
  rejectUnsupportedOptions('inspection-result-normalize', options, ['inspection-plan', 'plan-release-record', 'source', 'submission-metadata', 'adapter', 'adapter-version', 'out', 'summary-out', 'generated-at']);
  const inspectionPlanPath = resolveMaybe(requireOptionValue('--inspection-plan', options['inspection-plan']));
  const planReleaseRecordPath = resolveMaybe(requireOptionValue('--plan-release-record', options['plan-release-record']));
  const sourcePath = resolveMaybe(requireOptionValue('--source', options.source));
  const submissionMetadataPath = resolveMaybe(requireOptionValue('--submission-metadata', options['submission-metadata']));
  const adapterId = requireOptionValue('--adapter', options.adapter);
  const adapterVersion = options['adapter-version'] === undefined ? '1.0' : requireOptionValue('--adapter-version', options['adapter-version']);
  const outputPath = resolveMaybe(requireOptionValue('--out', options.out));
  const summaryPath = options['summary-out'] ? resolveMaybe(requireOptionValue('--summary-out', options['summary-out'])) : null;
  const generatedAt = options['generated-at'] === undefined ? nowIso() : requireOptionValue('--generated-at', options['generated-at']);
  const result = await normalizeInspectionResultFromPaths({ projectRoot: PROJECT_ROOT, inspectionPlanPath, planReleaseRecordPath, sourcePath, submissionMetadataPath, adapterId, adapterVersion, generatedAt });
  const outputs = await writeInspectionResultNormalizationOutputs({ projectRoot: PROJECT_ROOT, normalization: result.normalization, snapshots: result.snapshots, outputPath, summaryPath });
  console.log(`Inspection result normalization: ${outputs.json}`);
  console.log(`Summary: ${outputs.markdown}`);
  console.log(`Manifest: ${outputs.manifest}`);
  console.log(`  Status: ${result.normalization.status}`);
  console.log('  Inspection evidence: no');
  console.log('  Human review and quarantine still required: yes');
  if (result.normalization.status === 'blocked') process.exitCode = 2;
  return result.normalization;
}

async function cmdGenerateStandardDocs(rawArgs = []) {
  const { configPath, options } = resolveConfigCommandInput(rawArgs);
  const requireAuthoritativeLineage = strictProofLineageOption('generate-standard-docs', options);
  if (!configPath) {
    console.error('Error: config file path required');
    process.exit(1);
  }

  if (requireAuthoritativeLineage && options.runtime !== undefined) {
    throw new Error('generate-standard-docs --proof-lineage does not accept unbound --runtime input.');
  }
  const configDocument = requireAuthoritativeLineage
    ? null
    : await loadConfigDocumentForCli(configPath);
  const config = configDocument?.config || null;
  const runtimeData = requireAuthoritativeLineage ? null : await loadRuntimeData(options);
  const readinessReportPath = resolveMaybe(options['readiness-report']);
  if (options['review-pack'] !== undefined) {
    console.error('Error: generate-standard-docs no longer accepts --review-pack; provide --readiness-report <readiness_report.json> instead.');
    process.exit(1);
  }
  if (!readinessReportPath) {
    console.error(`Error: ${GENERATE_STANDARD_DOCS_INPUT_MESSAGE}`);
    process.exit(1);
  }
  const generatedAt = options['generated-at'] === undefined
    ? null
    : requireOptionValue('--generated-at', options['generated-at']);
  if (generatedAt && Number.isNaN(Date.parse(generatedAt))) {
    throw new Error('--generated-at must be parseable ISO-8601 date/time text.');
  }
  const readinessReport = await loadCanonicalReadinessReportInput(
    readinessReportPath,
    'generate-standard-docs',
    'readiness-report'
  );
  let proofManifestPath = null;
  const result = await runStandardDocsWorkflow({
    freecadRoot: PROJECT_ROOT,
    runScript: runWithCliStderr,
    loadConfig: loadConfigForCli,
    configPath: requireAuthoritativeLineage ? repoRelativePath(configPath) : configPath,
    config,
    options: {
      batchSize: ensureNumericOption('--batch', options.batch),
      profileName: options.profile || null,
      process: options.process || config?.manufacturing?.process || config?.process || null,
      material: options.material || config?.manufacturing?.material || config?.material || null,
      site: options.site || null,
      runtimeData,
      outDir: resolveMaybe(options['out-dir']),
      report: readinessReport,
      reportPath: requireAuthoritativeLineage
        ? repoRelativePath(readinessReportPath)
        : readinessReportPath,
      generatedAt,
      requireAuthoritativeLineage,
      prepareProofPublicationOutputs: requireAuthoritativeLineage
        ? async ({
            artifacts,
            manifest,
            revisionLineage,
            configSnapshot,
            readinessSnapshot,
            precomputedMetadata,
          }) => {
            proofManifestPath = join(dirname(artifacts.manifest), 'artifact-manifest.json');
            const manifestArtifacts = [
              ...Object.entries(artifacts).map(([filename, filePath]) => ({
                ...createArtifactEntry(
                  filename === 'manifest' ? 'standard-docs.summary' : `standard-docs.${filename}`,
                  filePath,
                  {
                    label: filename,
                    stability: filename === 'manifest' ? 'best-effort' : 'stable',
                  }
                ),
                precomputed: precomputedMetadata[resolve(filePath)],
              })),
              {
                ...createArtifactEntry('input.readiness-report', readinessReportPath, {
                  label: 'Canonical readiness report JSON',
                  scope: 'internal',
                }),
                precomputed: {
                  exists: true,
                  size_bytes: readinessSnapshot.size_bytes,
                  sha256: readinessSnapshot.sha256,
                },
              },
              {
                ...createArtifactEntry('input.config', configPath, {
                  label: 'Authoritative configuration input',
                  scope: 'internal',
                }),
                precomputed: {
                  exists: true,
                  size_bytes: configSnapshot.size_bytes,
                  sha256: configSnapshot.sha256,
                },
              },
            ];
            const { manifest: artifactManifest } = await buildCliManifest({
              command: 'generate-standard-docs',
              configPath,
              config: configSnapshot.config,
              profileName: options.profile || null,
              outputDir: dirname(artifacts.manifest),
              manifestPath: proofManifestPath,
              artifacts: manifestArtifacts,
              effectivePolicy: { proof_lineage: true },
              revisionLineage,
              details: {
                readiness_contract_mode: 'explicit_readiness_report',
                canonical_review_pack_backed: true,
                proof_lineage: {
                  required: true,
                  mode: 'proof',
                  config_sha256: configSnapshot.sha256,
                  readiness_sha256: readinessSnapshot.sha256,
                },
              },
              timestamps: {
                created_at: manifest.generated_at,
                started_at: manifest.generated_at,
                finished_at: manifest.generated_at,
              },
            });
            return [{
              path: proofManifestPath,
              content: `${JSON.stringify(artifactManifest, null, 2)}\n`,
            }];
          }
        : null,
      onStderr: (text) => process.stderr.write(text),
    },
  });

  console.log(`Standard docs output: ${result.out_dir}`);
  if (readinessReportPath) {
    console.log(`Canonical readiness source: ${readinessReportPath}`);
  }
  console.log(`  Process flow: ${result.artifacts['process_flow.md']}`);
  console.log(`  Control plan: ${result.artifacts['control_plan_draft.csv']}`);
  console.log(`  Work instruction: ${result.artifacts['work_instruction_draft.md']}`);
  const manifestPath = requireAuthoritativeLineage
    ? proofManifestPath
    : await writeCliManifest({
        command: 'generate-standard-docs',
        configPath,
        configSummary: configDocument.summary,
        config,
        profileName: options.profile || null,
        outputDir: result.out_dir,
        artifacts: [
          ...Object.entries(result.artifacts).map(([filename, filePath]) => createArtifactEntry(
            filename === 'manifest' ? 'standard-docs.summary' : `standard-docs.${filename}`,
            filePath,
            {
              label: filename,
              stability: filename === 'manifest' ? 'best-effort' : 'stable',
            }
          )),
          ...(result.readiness_report_path ? [createCanonicalReadinessArtifactEntry(
            result.readiness_report_path,
            buildAfArtifactContractFromDocument({
              jobType: 'generate-standard-docs',
              target: 'readiness_report',
              document: readinessReport,
              path: result.readiness_report_path,
              strictReentry: true,
            })
          )] : []),
        ],
        details: {
          readiness_contract_mode: 'explicit_readiness_report',
          canonical_review_pack_backed: true,
        },
      });
  if (!manifestPath) {
    throw new Error('Proof standard-docs publication did not return its staged artifact manifest path.');
  }
  console.log(`Manifest: ${manifestPath}`);
}

async function cmdIngest(rawArgs = []) {
  const { options } = parseCliArgs(rawArgs);
  strictProofLineageOption('ingest', options, { supported: false });
  const modelPath = resolveMaybe(options.model);
  const bomPath = resolveMaybe(options.bom);
  const inspectionPath = resolveMaybe(options.inspection);
  const qualityPath = resolveMaybe(options.quality);

  if (!modelPath && !bomPath && !inspectionPath && !qualityPath) {
    console.error('Error: ingest requires at least one engineering input');
    console.error('  fcad ingest --model part.step --inspection inspection.csv --out output/part_context.json');
    process.exit(1);
  }

  requireExistingInputFile('model', modelPath);
  requireExistingInputFile('bom', bomPath);
  requireExistingInputFile('inspection', inspectionPath);
  requireExistingInputFile('quality', qualityPath);

  const baseStem = deriveArtifactStem(options.out || modelPath || bomPath || inspectionPath || qualityPath, 'engineering_part');
  const outputPath = normalizeJsonOutputPath(options.out) || resolve(join(PROJECT_ROOT, 'output', `${baseStem}_context.json`));
  const paths = createArtifactPaths(outputPath, deriveArtifactStem(outputPath, baseStem), {
    context: '',
    ingestLog: '_ingest_log.json',
  });
  if (!paths.context.endsWith('.json')) {
    paths.context = `${paths.context}.json`;
  }

  const result = await runPythonJsonScript(PROJECT_ROOT, 'scripts/ingest_context.py', {
    model: modelPath,
    bom: bomPath,
    inspection: inspectionPath,
    quality: qualityPath,
    part_name: options['part-name'],
    part_id: options['part-id'],
    revision: options.revision,
    material: options.material,
    process: options.process,
    facility: options.facility,
    supplier: options.supplier,
    manufacturing_notes: options['manufacturing-notes'],
  }, {
    onStderr: (text) => process.stderr.write(text),
  });

  await writeJsonFile(paths.context, result.context);
  await writeJsonFile(paths.ingestLog, result.ingest_log);
  const manifestPath = await writeCliManifest({
    command: 'ingest',
    primaryOutputPath: paths.context,
    artifacts: [
      createArtifactEntry('context.json', paths.context, { label: 'Engineering context JSON' }),
      createArtifactEntry('ingest.log.json', paths.ingestLog, { label: 'Ingest log JSON' }),
      ...(modelPath ? [createArtifactEntry('input.model', modelPath, { label: 'Input model' })] : []),
      ...(bomPath ? [createArtifactEntry('input.bom', bomPath, { label: 'Input BOM CSV' })] : []),
      ...(inspectionPath ? [createArtifactEntry('input.inspection', inspectionPath, { label: 'Input inspection CSV' })] : []),
      ...(qualityPath ? [createArtifactEntry('input.quality', qualityPath, { label: 'Input quality CSV' })] : []),
    ],
  });

  console.log(`Context JSON: ${paths.context}`);
  console.log(`Ingest log:   ${paths.ingestLog}`);
  console.log(`Manifest:     ${manifestPath}`);
  console.log(`  BOM entries: ${result.ingest_log.summary?.bom_entries || 0}`);
  console.log(`  Inspection results: ${result.ingest_log.summary?.inspection_results || 0}`);
  console.log(`  Quality issues: ${result.ingest_log.summary?.quality_issues || 0}`);
}

async function cmdAnalyzePart(rawArgs = []) {
  const { positional, options } = parseCliArgs(rawArgs);
  const firstPositional = typeof positional[0] === 'string' ? positional[0] : null;
  const contextPath = resolveMaybe(options.context || (firstPositional?.toLowerCase()?.endsWith('.json') ? firstPositional : null));
  const directModelPath = resolveMaybe(options.model || (!contextPath ? firstPositional : null));
  const context = contextPath ? await readJsonFile(contextPath) : null;
  const modelPath = directModelPath || resolveMaybe(context?.geometry_source?.path);
  const analysisInputs = await resolveModelAnalysisInputs({
    modelPath,
    modelMetadata: context?.geometry_source?.model_metadata || null,
    featureHints: context?.geometry_source?.feature_hints || null,
    inspectModelIfAvailable,
    detectStepFeaturesIfAvailable,
  });

  let modelMetadata = analysisInputs.modelMetadata;
  let featureHints = analysisInputs.featureHints;
  for (const warning of analysisInputs.warningMessages) {
    console.warn(`Warning: ${warning}`);
  }

  if (!modelMetadata) {
    console.error('Error: analyze-part requires either a context with geometry_source.model_metadata or an inspectable CAD model path.');
    process.exit(1);
  }

  const primaryOutputPath = normalizeJsonOutputPath(options.out);
  const generatedAt = nowIso();
  const sourceArtifactRefs = [
    contextPath ? buildSourceArtifactRef('engineering_context', contextPath, 'input', 'Input context JSON') : null,
    modelPath ? buildSourceArtifactRef('cad_model', modelPath, 'input', 'Input model') : null,
  ].filter(Boolean);
  const result = await runPythonJsonScript(PROJECT_ROOT, 'scripts/analyze_part.py', {
    context,
    model_metadata: modelMetadata,
    feature_hints: featureHints,
    geometry_source: {
      ...(context?.geometry_source || (modelPath ? { path: modelPath } : {})),
      ...(analysisInputs.geometrySourcePatch || {}),
    },
    part: context?.part || { name: deriveArtifactStem(modelPath || contextPath, 'part') },
    generated_at: generatedAt,
    source_artifact_refs: sourceArtifactRefs,
    warnings: analysisInputs.warningMessages,
    runtime_diagnostics: analysisInputs.runtimeDiagnostics,
    allow_metadata_only_fallback: true,
    used_metadata_only_fallback: analysisInputs.usedMetadataOnlyFallback,
  }, {
    onStderr: (text) => process.stderr.write(text),
  });

  const stem = deriveArtifactStem(primaryOutputPath || contextPath || modelPath || stemFromContext(context, 'part'));
  const outputBase = primaryOutputPath || buildDefaultOutputDir(options['out-dir']);
  const paths = createArtifactPaths(outputBase, stem, {
    geometry: '_geometry_intelligence.json',
    hotspots: '_manufacturing_hotspots.json',
  });
  if (primaryOutputPath) {
    paths.geometry = primaryOutputPath;
  }

  await writeValidatedJsonArtifact(paths.geometry, 'geometry_intelligence', result.geometry_intelligence, {
    command: 'analyze-part',
  });
  await writeValidatedJsonArtifact(paths.hotspots, 'manufacturing_hotspots', result.manufacturing_hotspots, {
    command: 'analyze-part',
  });
  const manifestPath = await writeCliManifest({
    command: 'analyze-part',
    primaryOutputPath: paths.geometry,
    artifacts: [
      createArtifactEntry('analysis.geometry.json', paths.geometry, { label: 'Geometry intelligence JSON' }),
      createArtifactEntry('analysis.hotspots.json', paths.hotspots, { label: 'Manufacturing hotspots JSON' }),
      ...(contextPath ? [createArtifactEntry('input.context', contextPath, { label: 'Input context JSON' })] : []),
      ...(modelPath ? [createArtifactEntry('input.model', modelPath, { label: 'Input model' })] : []),
    ],
  });

  console.log(`Geometry intelligence: ${paths.geometry}`);
  console.log(`Manufacturing hotspots: ${paths.hotspots}`);
  console.log(`Manifest: ${manifestPath}`);
  console.log(`  Complexity score: ${result.geometry_intelligence.features?.complexity_score ?? 'n/a'}`);
  console.log(`  Hotspots: ${result.manufacturing_hotspots.hotspots?.length || 0}`);
}

async function cmdQualityLink(rawArgs = []) {
  const { positional, options } = parseCliArgs(rawArgs);
  const contextPath = resolveMaybe(options.context || positional[0]);
  const geometryPath = resolveMaybe(options.geometry);

  if (!contextPath || !geometryPath) {
    console.error('Error: quality-link requires --context and --geometry');
    console.error('  fcad quality-link --context output/part_context.json --geometry output/part_geometry_intelligence.json');
    process.exit(1);
  }

  const context = await readJsonFile(contextPath);
  const geometryIntelligence = await readJsonFile(geometryPath);
  const primaryOutputPath = normalizeJsonOutputPath(options.out);
  const stem = deriveArtifactStem(primaryOutputPath || contextPath || geometryPath, stemFromContext(context, 'part'));
  const geometryStem = deriveArtifactStem(geometryPath, stemFromContext(context, 'part'));
  const hotspotsPath = resolveMaybe(options.hotspots) || artifactPathFor(dirname(geometryPath), geometryStem, '_manufacturing_hotspots.json');
  const manufacturingHotspots = await readJsonIfExists(hotspotsPath) || { hotspots: [] };
  const generatedAt = nowIso();
  const sourceArtifactRefs = [
    buildSourceArtifactRef('engineering_context', contextPath, 'input', 'Input context JSON'),
    buildSourceArtifactRef('geometry_intelligence', geometryPath, 'input', 'Input geometry JSON'),
    hotspotsPath ? buildSourceArtifactRef('manufacturing_hotspots', hotspotsPath, 'input', 'Input hotspots JSON') : null,
  ].filter(Boolean);

  const result = await runPythonJsonScript(PROJECT_ROOT, 'scripts/quality_link.py', {
    context,
    geometry_intelligence: geometryIntelligence,
    manufacturing_hotspots: manufacturingHotspots,
    generated_at: generatedAt,
    source_artifact_refs: sourceArtifactRefs,
  }, {
    onStderr: (text) => process.stderr.write(text),
  });

  const outputBase = primaryOutputPath || buildDefaultOutputDir(options['out-dir'] || dirname(geometryPath));
  const paths = createArtifactPaths(outputBase, stem, {
    inspectionLinkage: '_inspection_linkage.json',
    inspectionOutliers: '_inspection_outliers.json',
    qualityLinkage: '_quality_linkage.json',
    qualityHotspots: '_quality_hotspots.json',
    reviewPriorities: '_review_priorities.json',
  });
  if (primaryOutputPath) {
    paths.reviewPriorities = primaryOutputPath;
  }

  await writeValidatedJsonArtifact(paths.inspectionLinkage, 'inspection_linkage', result.inspection_linkage, {
    command: 'quality-link',
  });
  await writeJsonFile(paths.inspectionOutliers, result.inspection_outliers);
  await writeValidatedJsonArtifact(paths.qualityLinkage, 'quality_linkage', result.quality_linkage, {
    command: 'quality-link',
  });
  await writeJsonFile(paths.qualityHotspots, result.quality_hotspots);
  await writeValidatedJsonArtifact(paths.reviewPriorities, 'review_priorities', result.review_priorities, {
    command: 'quality-link',
  });
  const manifestPath = await writeCliManifest({
    command: 'quality-link',
    primaryOutputPath: paths.reviewPriorities,
    artifacts: [
      createArtifactEntry('quality-link.inspection-linkage.json', paths.inspectionLinkage, { label: 'Inspection linkage JSON' }),
      createArtifactEntry('quality-link.inspection-outliers.json', paths.inspectionOutliers, { label: 'Inspection outliers JSON' }),
      createArtifactEntry('quality-link.quality-linkage.json', paths.qualityLinkage, { label: 'Quality linkage JSON' }),
      createArtifactEntry('quality-link.quality-hotspots.json', paths.qualityHotspots, { label: 'Quality hotspots JSON' }),
      createArtifactEntry('quality-link.review-priorities.json', paths.reviewPriorities, { label: 'Review priorities JSON' }),
      createArtifactEntry('input.context', contextPath, { label: 'Input context JSON' }),
      createArtifactEntry('input.geometry', geometryPath, { label: 'Input geometry JSON' }),
    ],
  });

  console.log(`Inspection linkage: ${paths.inspectionLinkage}`);
  console.log(`Inspection outliers: ${paths.inspectionOutliers}`);
  console.log(`Quality linkage: ${paths.qualityLinkage}`);
  console.log(`Quality hotspots: ${paths.qualityHotspots}`);
  console.log(`Review priorities: ${paths.reviewPriorities}`);
  console.log(`Manifest: ${manifestPath}`);
}

async function cmdReviewPack(rawArgs = []) {
  const { positional, options } = parseCliArgs(rawArgs);
  strictProofLineageOption('review-pack', options, { supported: false });
  const contextPath = resolveMaybe(options.context || positional[0]);
  const geometryPath = resolveMaybe(options.geometry);
  const reviewPath = resolveMaybe(options.review);

  if (!contextPath || !geometryPath) {
    console.error('Error: review-pack requires --context and --geometry');
    process.exit(1);
  }

  const context = await readJsonFile(contextPath);
  const geometryIntelligence = await readJsonFile(geometryPath);
  const primaryOutputPath = normalizeJsonOutputPath(options.out);
  const stem = deriveArtifactStem(primaryOutputPath || contextPath || geometryPath, stemFromContext(context, 'part'));
  const outputDir = buildDefaultOutputDir(primaryOutputPath || options['out-dir'] || dirname(geometryPath));
  const geometryStem = deriveArtifactStem(geometryPath, stemFromContext(context, 'part'));
  const reviewStem = deriveArtifactStem(reviewPath || geometryPath, geometryStem);
  const sourceDir = dirname(reviewPath || geometryPath);

  const hotspotsPath = resolveMaybe(options.hotspots) || artifactPathFor(sourceDir, geometryStem, '_manufacturing_hotspots.json');
  const inspectionLinkagePath = resolveMaybe(options['inspection-linkage']) || artifactPathFor(sourceDir, reviewStem, '_inspection_linkage.json');
  const inspectionOutliersPath = resolveMaybe(options['inspection-outliers']) || artifactPathFor(sourceDir, reviewStem, '_inspection_outliers.json');
  const qualityLinkagePath = resolveMaybe(options['quality-linkage']) || artifactPathFor(sourceDir, reviewStem, '_quality_linkage.json');
  const qualityHotspotsPath = resolveMaybe(options['quality-hotspots']) || artifactPathFor(sourceDir, reviewStem, '_quality_hotspots.json');
  const reviewPrioritiesPath = reviewPath || artifactPathFor(sourceDir, reviewStem, '_review_priorities.json');

  const manufacturingHotspots = await readJsonIfExists(hotspotsPath) || { hotspots: [] };
  const inspectionLinkage = await readJsonIfExists(inspectionLinkagePath) || { records: [] };
  const inspectionOutliers = await readJsonIfExists(inspectionOutliersPath) || { records: [] };
  const qualityLinkage = await readJsonIfExists(qualityLinkagePath) || { records: [] };
  const qualityHotspots = await readJsonIfExists(qualityHotspotsPath) || { records: [] };
  const reviewPriorities = await readJsonIfExists(reviewPrioritiesPath) || { records: [], recommended_actions: [] };

  const outputJsonPath = primaryOutputPath || artifactPathFor(outputDir, stem, '_review_pack.json');
  const outputStem = deriveArtifactStem(outputJsonPath, stem);
  const outputMarkdownPath = siblingArtifactPath(outputJsonPath, '_review_pack.md');
  const outputPdfPath = siblingArtifactPath(outputJsonPath, '_review_pack.pdf');
  const generatedAt = nowIso();
  const sourceArtifactRefs = [
    buildSourceArtifactRef('engineering_context', contextPath, 'input', 'Input context JSON'),
    buildSourceArtifactRef('geometry_intelligence', geometryPath, 'input', 'Input geometry JSON'),
    hotspotsPath ? buildSourceArtifactRef('manufacturing_hotspots', hotspotsPath, 'input', 'Input hotspots JSON') : null,
    inspectionLinkagePath ? buildSourceArtifactRef('inspection_linkage', inspectionLinkagePath, 'intermediate', 'Inspection linkage JSON') : null,
    inspectionOutliersPath ? buildSourceArtifactRef('inspection_outliers', inspectionOutliersPath, 'intermediate', 'Inspection outliers JSON') : null,
    qualityLinkagePath ? buildSourceArtifactRef('quality_linkage', qualityLinkagePath, 'intermediate', 'Quality linkage JSON') : null,
    qualityHotspotsPath ? buildSourceArtifactRef('quality_hotspots', qualityHotspotsPath, 'intermediate', 'Quality hotspots JSON') : null,
    reviewPrioritiesPath ? buildSourceArtifactRef('review_priorities', reviewPrioritiesPath, 'input', 'Review priorities JSON') : null,
  ].filter(Boolean);

  const result = await runPythonJsonScript(PROJECT_ROOT, 'scripts/reporting/review_pack.py', {
    context,
    geometry_intelligence: geometryIntelligence,
    manufacturing_hotspots: manufacturingHotspots,
    inspection_linkage: inspectionLinkage,
    inspection_outliers: inspectionOutliers,
    quality_linkage: qualityLinkage,
    quality_hotspots: qualityHotspots,
    review_priorities: reviewPriorities,
    output_dir: outputDir,
    output_stem: outputStem,
    output_json_path: outputJsonPath,
    output_markdown_path: outputMarkdownPath,
    output_pdf_path: outputPdfPath,
    generated_at: generatedAt,
    source_artifact_refs: sourceArtifactRefs,
  }, {
    timeout: 180_000,
    onStderr: (text) => process.stderr.write(text),
  });

  await writeValidatedJsonArtifact(outputJsonPath, 'review_pack', result.summary, {
    command: 'review-pack',
  });

  console.log(`Review pack JSON: ${result.artifacts.json}`);
  console.log(`Review pack Markdown: ${result.artifacts.markdown}`);
  console.log(`Review pack PDF: ${result.artifacts.pdf}`);
  const manifestPath = await writeCliManifest({
    command: 'review-pack',
    primaryOutputPath: result.artifacts.json,
    artifacts: [
      createArtifactEntry('review-pack.json', result.artifacts.json, { label: 'Review pack JSON' }),
      createArtifactEntry('review-pack.markdown', result.artifacts.markdown, { label: 'Review pack Markdown' }),
      createArtifactEntry('review-pack.pdf', result.artifacts.pdf, { label: 'Review pack PDF' }),
      createArtifactEntry('input.context', contextPath, { label: 'Input context JSON' }),
      createArtifactEntry('input.geometry', geometryPath, { label: 'Input geometry JSON' }),
    ],
  });
  console.log(`Manifest: ${manifestPath}`);
}

async function cmdReviewContext(rawArgs = []) {
  const { positional, options } = parseCliArgs(rawArgs);
  const requireAuthoritativeLineage = strictProofLineageOption('review-context', options);
  const authoritativeConfigOption = Object.hasOwn(options, 'config')
    ? requireOptionValue('--config', options.config)
    : null;
  const authoritativeConfigPath = resolveMaybe(authoritativeConfigOption);
  const authoritativeConfigLocator = authoritativeConfigOption;
  const contextPath = resolveMaybe(options.context);
  const modelPath = resolveMaybe(options.model || (!contextPath ? positional[0] : null));
  const bomPath = resolveMaybe(options.bom);
  const inspectionPath = resolveMaybe(options.inspection);
  const qualityPath = resolveMaybe(options.quality);
  const createQualityPath = resolveMaybe(options['create-quality']);
  const drawingQualityPath = resolveMaybe(options['drawing-quality']);
  const drawingQaPath = resolveMaybe(options['drawing-qa']);
  const drawingIntentPath = resolveMaybe(options['drawing-intent']);
  const featureCatalogPath = resolveMaybe(options['feature-catalog']);
  const dfmReportPath = resolveMaybe(options['dfm-report']);
  const inspectionEvidencePath = resolveMaybe(options['inspection-evidence']);
  const attachmentAuthorizationPath = resolveMaybe(options['attachment-authorization']);
  const attachmentRecordPath = resolveMaybe(options['evidence-attachment-record']);
  const compareToPath = resolveMaybe(options['compare-to']);

  if (requireAuthoritativeLineage && !authoritativeConfigPath) {
    throw new Error('review-context --proof-lineage requires --config <config.toml|json>.');
  }
  if (!requireAuthoritativeLineage && Object.hasOwn(options, 'config')) {
    throw new Error('review-context --config is accepted only with the valueless --proof-lineage flag.');
  }

  if (!modelPath && !contextPath) {
    console.error('Error: review-context requires --model <file> or --context <context.json>');
    console.error('  fcad review-context --model part.step [--bom bom.csv] [--inspection insp.csv] [--quality ncr.csv] [--create-quality create_quality.json] --out output/review_pack.json');
    process.exit(1);
  }

  requireExistingInputFile('context', contextPath);
  requireExistingInputFile('model', modelPath);
  requireExistingInputFile('bom', bomPath);
  requireExistingInputFile('inspection', inspectionPath);
  requireExistingInputFile('quality', qualityPath);
  requireExistingInputFile('create-quality', createQualityPath);
  requireExistingInputFile('drawing-quality', drawingQualityPath);
  requireExistingInputFile('drawing-qa', drawingQaPath);
  requireExistingInputFile('drawing-intent', drawingIntentPath);
  requireExistingInputFile('feature-catalog', featureCatalogPath);
  requireExistingInputFile('dfm-report', dfmReportPath);
  requireExistingInputFile('inspection-evidence', inspectionEvidencePath);
  requireExistingInputFile('attachment-authorization', attachmentAuthorizationPath);
  requireExistingInputFile('evidence-attachment-record', attachmentRecordPath);
  requireExistingInputFile('compare-to', compareToPath);
  requireExistingInputFile('config', authoritativeConfigPath);

  if (inspectionEvidencePath && (!attachmentAuthorizationPath || !attachmentRecordPath)) {
    console.error('Error: --inspection-evidence requires both --attachment-authorization and --evidence-attachment-record from the canonical onboarding flow');
    process.exit(1);
  }
  if (!inspectionEvidencePath && (attachmentAuthorizationPath || attachmentRecordPath)) {
    console.error('Error: attachment authorization/record inputs are valid only with --inspection-evidence');
    process.exit(1);
  }

  const workflow = [contextPath ? 'context-input' : 'ingest', 'analyze-part', 'quality-link', 'review-pack', ...(compareToPath ? ['compare-rev'] : [])];
  const buildReviewContextManifestArtifacts = (artifacts, {
    precomputedMetadata = {},
    authoritativeConfig = null,
  } = {}) => {
    const entries = [
      createArtifactEntry('context.json', artifacts.context, { label: 'Engineering context JSON' }),
      createArtifactEntry('ingest.log.json', artifacts.ingestLog, { label: 'Ingest log JSON' }),
      createArtifactEntry('analysis.geometry.json', artifacts.geometry, { label: 'Geometry intelligence JSON' }),
      createArtifactEntry('analysis.hotspots.json', artifacts.hotspots, { label: 'Manufacturing hotspots JSON' }),
      createArtifactEntry('quality-link.inspection-linkage.json', artifacts.inspectionLinkage, { label: 'Inspection linkage JSON' }),
      createArtifactEntry('quality-link.inspection-outliers.json', artifacts.inspectionOutliers, { label: 'Inspection outliers JSON' }),
      createArtifactEntry('quality-link.quality-linkage.json', artifacts.qualityLinkage, { label: 'Quality linkage JSON' }),
      createArtifactEntry('quality-link.quality-hotspots.json', artifacts.qualityHotspots, { label: 'Quality hotspots JSON' }),
      createArtifactEntry('quality-link.review-priorities.json', artifacts.reviewPriorities, { label: 'Review priorities JSON' }),
      createArtifactEntry('review-pack.json', artifacts.reviewPackJson, { label: 'Review pack JSON' }),
      createArtifactEntry('review-pack.markdown', artifacts.reviewPackMarkdown, { label: 'Review pack Markdown' }),
      createArtifactEntry('review-pack.pdf', artifacts.reviewPackPdf, { label: 'Review pack PDF' }),
      ...(artifacts.revisionComparison ? [createArtifactEntry('revision-comparison.json', artifacts.revisionComparison, { label: 'Revision comparison JSON' })] : []),
      ...(contextPath ? [createArtifactEntry('input.context', contextPath, { label: 'Input context JSON' })] : []),
      ...(modelPath ? [createArtifactEntry('input.model', modelPath, { label: 'Input model' })] : []),
      ...(bomPath ? [createArtifactEntry('input.bom', bomPath, { label: 'Input BOM CSV' })] : []),
      ...(inspectionPath ? [createArtifactEntry('input.inspection', inspectionPath, { label: 'Input inspection CSV' })] : []),
      ...(qualityPath ? [createArtifactEntry('input.quality', qualityPath, { label: 'Input quality CSV' })] : []),
      ...(createQualityPath ? [createArtifactEntry('input.create-quality', createQualityPath, { label: 'Input create quality report' })] : []),
      ...(drawingQualityPath ? [createArtifactEntry('input.drawing-quality', drawingQualityPath, { label: 'Input drawing quality report' })] : []),
      ...(drawingQaPath ? [createArtifactEntry('input.drawing-qa', drawingQaPath, { label: 'Input drawing QA report' })] : []),
      ...(drawingIntentPath ? [createArtifactEntry('input.drawing-intent', drawingIntentPath, { label: 'Input drawing intent JSON' })] : []),
      ...(featureCatalogPath ? [createArtifactEntry('input.feature-catalog', featureCatalogPath, { label: 'Input feature catalog JSON' })] : []),
      ...(dfmReportPath ? [createArtifactEntry('input.dfm-report', dfmReportPath, { label: 'Input DFM report' })] : []),
      ...(inspectionEvidencePath ? [createArtifactEntry('input.inspection-evidence', inspectionEvidencePath, { label: 'Input inspection evidence JSON' })] : []),
      ...(attachmentAuthorizationPath ? [createArtifactEntry('input.inspection-evidence-attachment-authorization', attachmentAuthorizationPath, { label: 'Inspection evidence attachment authorization record' })] : []),
      ...(attachmentRecordPath ? [createArtifactEntry('input.inspection-evidence-attachment-record', attachmentRecordPath, { label: 'Immutable inspection evidence attachment record' })] : []),
      ...(compareToPath ? [createArtifactEntry('input.baseline', compareToPath, { label: 'Baseline review-pack JSON' })] : []),
      ...(authoritativeConfig ? [createArtifactEntry('input.config', authoritativeConfigPath, {
        label: 'Authoritative proof-lineage config',
        scope: 'internal',
      })] : []),
    ];
    return entries.map((entry) => {
      const generatedMetadata = precomputedMetadata[resolve(entry.path)];
      if (generatedMetadata) return { ...entry, precomputed: generatedMetadata };
      if (authoritativeConfig && entry.type === 'input.config') {
        return {
          ...entry,
          precomputed: {
            exists: true,
            size_bytes: authoritativeConfig.size_bytes,
            sha256: authoritativeConfig.sha256,
          },
        };
      }
      return entry;
    });
  };

  let proofManifestPath = null;
  const result = await runReviewContextPipeline({
    projectRoot: PROJECT_ROOT,
    authoritativeConfigPath: authoritativeConfigLocator,
    requireAuthoritativeLineage,
    contextPath,
    modelPath,
    bomPath,
    inspectionPath,
    qualityPath,
    createQualityPath,
    drawingQualityPath,
    drawingQaPath,
    drawingIntentPath,
    featureCatalogPath,
    dfmReportPath,
    inspectionEvidencePath,
    attachmentAuthorizationPath,
    attachmentRecordPath,
    compareToPath,
    outputPath: options.out || null,
    outDir: resolveMaybe(options['out-dir']) || null,
    partName: options['part-name'] || null,
    partId: options['part-id'] || null,
    revision: options.revision || null,
    material: options.material || null,
    manufacturingProcess: options.process || null,
    facility: options.facility || null,
    supplier: options.supplier || null,
    manufacturingNotes: options['manufacturing-notes'] || null,
    prepareProofPublicationOutputs: requireAuthoritativeLineage
      ? async ({ artifacts, reviewPack, revisionLineage, authoritativeConfig, precomputedMetadata }) => {
          const manifestArtifacts = buildReviewContextManifestArtifacts(artifacts, {
            precomputedMetadata,
            authoritativeConfig,
          });
          const { manifest, manifestPath } = await buildCliManifest({
            command: 'review-context',
            configPath: authoritativeConfigPath,
            primaryOutputPath: artifacts.reviewPackJson,
            artifacts: manifestArtifacts,
            effectivePolicy: { proof_lineage: true },
            revisionLineage,
            details: {
              workflow,
              proof_lineage: {
                required: true,
                mode: 'proof',
                authoritative_config_path: authoritativeConfig.path,
                config_sha256: authoritativeConfig.sha256,
                config_size_bytes: authoritativeConfig.size_bytes,
              },
            },
            timestamps: {
              created_at: reviewPack.generated_at,
              started_at: reviewPack.generated_at,
              finished_at: reviewPack.generated_at,
            },
          });
          proofManifestPath = manifestPath;
          return [{
            path: manifestPath,
            content: `${JSON.stringify(manifest, null, 2)}\n`,
          }];
        }
      : null,
    runPythonJsonScript,
    inspectModelIfAvailable,
    detectStepFeaturesIfAvailable,
  });

  for (const warning of runtimeDiagnosticsToWarnings(result.context?.metadata?.runtime_diagnostics || [])) {
    console.warn(`Warning: ${warning}`);
  }

  console.log(`Context JSON: ${result.artifacts.context}`);
  console.log(`Geometry intelligence: ${result.artifacts.geometry}`);
  console.log(`Review priorities: ${result.artifacts.reviewPriorities}`);
  console.log(`Review pack JSON: ${result.artifacts.reviewPackJson}`);
  console.log(`Review pack Markdown: ${result.artifacts.reviewPackMarkdown}`);
  console.log(`Review pack PDF: ${result.artifacts.reviewPackPdf}`);
  if (result.artifacts.revisionComparison) {
    console.log(`Revision comparison: ${result.artifacts.revisionComparison}`);
  }

  const manifestPath = requireAuthoritativeLineage
    ? proofManifestPath
    : await writeCliManifest({
        command: 'review-context',
        primaryOutputPath: result.artifacts.reviewPackJson,
        artifacts: buildReviewContextManifestArtifacts(result.artifacts),
        details: { workflow },
      });
  if (!manifestPath) {
    throw new Error('Proof review-context publication did not return its staged artifact manifest path.');
  }
  console.log(`Manifest: ${manifestPath}`);
}

function isStepArtifactPath(filePath) {
  if (typeof filePath !== 'string' || !filePath.trim()) return false;
  const ext = extname(filePath.trim()).toLowerCase();
  return ext === '.step' || ext === '.stp';
}

function sha256File(filePath) {
  return createHash('sha256').update(readFileSync(filePath)).digest('hex');
}

async function cmdCompareRevStep({
  baselineStepPath,
  candidateStepPath,
  options,
}) {
  const jsonOnlyOptionNames = [
    'baseline-readiness',
    'candidate-readiness',
    'baseline-config',
    'candidate-config',
    'baseline-evidence-envelope',
    'candidate-evidence-envelope',
    'baseline-evidence-receipt',
    'candidate-evidence-receipt',
  ];
  const forbiddenOption = jsonOnlyOptionNames.find((name) => options[name] !== undefined);
  if (forbiddenOption) {
    console.error(`Error: compare-rev cannot mix STEP inputs with JSON review option --${forbiddenOption}`);
    process.exit(1);
  }
  if (!isStepArtifactPath(baselineStepPath) || !isStepArtifactPath(candidateStepPath)) {
    console.error('Error: compare-rev STEP mode cannot mix non-STEP or JSON files; both --baseline-step and --candidate-step must be .step/.stp files');
    process.exit(1);
  }
  if (!existsSync(baselineStepPath)) {
    console.error(`Error: baseline STEP file not found: ${baselineStepPath}`);
    process.exit(1);
  }
  if (!existsSync(candidateStepPath)) {
    console.error(`Error: candidate STEP file not found: ${candidateStepPath}`);
    process.exit(1);
  }
  if (!hasFreeCADRuntime()) {
    console.error('Error [FREECAD_RUNTIME_UNAVAILABLE]: FreeCAD runtime is required for 3D STEP revision comparison.');
    process.exit(1);
  }

  const impactRequested = options['impact-out'] !== undefined;
  if (!impactRequested && options['impact-md-out'] !== undefined) {
    console.error('Error: --impact-md-out requires --impact-out <revision_impact_report.json>');
    process.exit(1);
  }

  const comparisonGeneratedAt = options['generated-at'] !== undefined
    ? requireOptionValue('--generated-at', options['generated-at'])
    : nowIso();

  let stepDiff;
  try {
    stepDiff = await runWithCliStderr('step_diff.py', {
      baseline_file: baselineStepPath,
      candidate_file: candidateStepPath,
    }, {
      timeout: 180_000,
    });
  } catch (error) {
    const codePrefix = error?.code ? ` [${error.code}]` : '';
    console.error(`Error${codePrefix}: ${error.message}`);
    process.exit(1);
  }

  const baselineSha = sha256File(baselineStepPath);
  const candidateSha = sha256File(candidateStepPath);

  const impactReport = buildStepRevisionImpactReport({
    stepDiff,
    baselineStepRef: 'step-input/baseline.step',
    candidateStepRef: 'step-input/candidate.step',
    baselineStepSha256: baselineSha,
    candidateStepSha256: candidateSha,
    generatedAt: comparisonGeneratedAt,
  });

  const outputPath = normalizeJsonOutputPath(options.out)
    || artifactPathFor(buildDefaultOutputDir(options['out-dir']), deriveArtifactStem(candidateStepPath, 'step_revision'), '_step_diff.json');
  const impactOutputPath = impactRequested
    ? normalizeJsonOutputPath(requireOptionValue('--impact-out', options['impact-out']))
    : null;
  const impactMarkdownPath = impactRequested
    ? (options['impact-md-out'] !== undefined
        ? resolveMaybe(requireOptionValue('--impact-md-out', options['impact-md-out']))
        : impactOutputPath.replace(/\.json$/i, '.md'))
    : null;

  if (impactOutputPath && resolve(outputPath) === resolve(impactOutputPath)) {
    console.error('Error: --out and --impact-out must use distinct file paths');
    process.exit(1);
  }

  let impactArtifacts = null;
  if (impactRequested) {
    mkdirSync(dirname(impactOutputPath), { recursive: true });
    impactArtifacts = await writeRevisionImpactArtifacts({
      projectRoot: PROJECT_ROOT,
      report: impactReport,
      jsonPath: impactOutputPath,
      markdownPath: impactMarkdownPath,
      trustedOutputRoots: [dirname(impactOutputPath)],
    });
  }

  const inspectionPlan = buildInspectionPlanFromStepImpact({
    revisionImpact: impactReport,
    impactPath: 'step-input/step-impact.json',
    impactSha256: impactArtifacts?.jsonSha256 || null,
    generatedAt: comparisonGeneratedAt,
  });

  const planOutputPath = options['inspection-plan-out'] !== undefined
    ? normalizeJsonOutputPath(requireOptionValue('--inspection-plan-out', options['inspection-plan-out']))
    : null;
  const checksheetOutputPath = options['checksheet-out'] !== undefined
    ? resolveMaybe(requireOptionValue('--checksheet-out', options['checksheet-out']))
    : null;

  if (planOutputPath) {
    mkdirSync(dirname(planOutputPath), { recursive: true });
    writeFileSync(planOutputPath, canonicalizeInspectionPlan(inspectionPlan), 'utf8');
  }
  if (checksheetOutputPath) {
    mkdirSync(dirname(checksheetOutputPath), { recursive: true });
    writeFileSync(checksheetOutputPath, renderInspectionChecksheet(inspectionPlan), 'utf8');
  }

  const enrichedStepDiff = {
    ...stepDiff,
    generated_at: comparisonGeneratedAt,
    source_hashes: {
      baseline_step: baselineSha,
      candidate_step: candidateSha,
    },
    revision_impact_summary: impactReport.summary,
    inspection_plan_summary: {
      plan_id: inspectionPlan.plan_id,
      status: inspectionPlan.status,
      scope: inspectionPlan.scope,
      item_count: inspectionPlan.items.length,
      blocked_item_count: inspectionPlan.authority_summary.blocked_item_count,
      human_release_required: true,
    },
  };

  mkdirSync(dirname(outputPath), { recursive: true });
  await writeJsonFile(outputPath, enrichedStepDiff);

  const manifestOutputPath = createManifestPath({ primaryOutputPath: outputPath });
  const manifestArtifacts = [
    createArtifactEntry('step-diff.json', outputPath, { label: '3D STEP B-Rep diff JSON' }),
    createArtifactEntry('input.baseline-step', baselineStepPath, { label: 'Baseline STEP model' }),
    createArtifactEntry('input.candidate-step', candidateStepPath, { label: 'Candidate STEP model' }),
  ];
  if (impactArtifacts) {
    manifestArtifacts.push(
      createArtifactEntry('revision-impact.report-json', impactArtifacts.jsonPath, { label: 'Revision impact report JSON' }),
      createArtifactEntry('revision-impact.report-markdown', impactArtifacts.markdownPath, { label: 'Revision impact report Markdown' }),
    );
  }
  if (planOutputPath) {
    manifestArtifacts.push(createArtifactEntry('inspection-plan.json', planOutputPath, { label: 'Delta inspection plan JSON' }));
  }
  if (checksheetOutputPath) {
    manifestArtifacts.push(createArtifactEntry('inspection-checksheet.csv', checksheetOutputPath, { label: 'Delta inspection checksheet CSV' }));
  }
  const manifestPath = await writeCliManifest({
    command: 'compare-rev',
    primaryOutputPath: outputPath,
    manifestPath: manifestOutputPath,
    artifacts: manifestArtifacts,
  });

  console.log(`STEP revision diff: ${outputPath}`);
  console.log(`  Geometry changes: ${stepDiff.geometry_change_count}`);
  console.log(`  Reinspection required: ${stepDiff.reinspection_required ? 'yes' : 'no'}`);
  console.log(`  Approval / auto-pass: blocked (${impactReport.summary.decision})`);
  if (impactArtifacts) {
    console.log(`Revision impact report: ${impactArtifacts.jsonPath}`);
    console.log(`Revision impact Markdown: ${impactArtifacts.markdownPath}`);
  }
  if (planOutputPath) console.log(`Delta inspection plan: ${planOutputPath}`);
  if (checksheetOutputPath) console.log(`Delta checksheet CSV: ${checksheetOutputPath}`);
  console.log(`Manifest: ${manifestPath}`);
}

async function cmdCompareRev(rawArgs = []) {
  const { positional, options } = parseCliArgs(rawArgs);
  const hasBaselineStepFlag = Object.hasOwn(options, 'baseline-step');
  const hasCandidateStepFlag = Object.hasOwn(options, 'candidate-step');
  const anyStepFlag = hasBaselineStepFlag || hasCandidateStepFlag;

  if (anyStepFlag) {
    if (positional.length > 0) {
      console.error('Error: compare-rev cannot mix positional JSON arguments with --baseline-step / --candidate-step');
      process.exit(1);
    }
    if (!hasBaselineStepFlag || !hasCandidateStepFlag) {
      console.error('Error: compare-rev STEP mode requires both --baseline-step <baseline.step> and --candidate-step <candidate.step>');
      process.exit(1);
    }
    const baselineStepPath = resolveMaybe(requireOptionValue('--baseline-step', options['baseline-step']));
    const candidateStepPath = resolveMaybe(requireOptionValue('--candidate-step', options['candidate-step']));
    return cmdCompareRevStep({ baselineStepPath, candidateStepPath, options });
  }

  const pos0IsStep = isStepArtifactPath(positional[0]);
  const pos1IsStep = isStepArtifactPath(positional[1]);
  if (pos0IsStep || pos1IsStep) {
    if (pos0IsStep !== pos1IsStep || positional.length !== 2) {
      console.error('Error: compare-rev cannot mix STEP and JSON inputs; pass either two JSON artifacts or --baseline-step <a.step> --candidate-step <b.step>');
      process.exit(1);
    }
    return cmdCompareRevStep({
      baselineStepPath: resolveMaybe(positional[0]),
      candidateStepPath: resolveMaybe(positional[1]),
      options,
    });
  }

  const baselinePath = resolveMaybe(positional[0]);
  const candidatePath = resolveMaybe(positional[1]);
  const impactOnlyOptionNames = [
    'impact-md-out',
    'baseline-readiness',
    'candidate-readiness',
    'baseline-config',
    'candidate-config',
    'baseline-evidence-envelope',
    'candidate-evidence-envelope',
    'baseline-evidence-receipt',
    'candidate-evidence-receipt',
    'generated-at',
  ];
  const impactRequested = options['impact-out'] !== undefined;

  if (!baselinePath || !candidatePath) {
    console.error('Error: compare-rev requires two JSON artifacts');
    console.error('  fcad compare-rev output/rev_a_review_pack.json output/rev_b_review_pack.json');
    console.error('  fcad compare-rev --baseline-step rev_a.step --candidate-step rev_b.step --out step-diff.json --impact-out step-impact.json');
    process.exit(1);
  }

  if (!impactRequested && impactOnlyOptionNames.some((name) => options[name] !== undefined)) {
    console.error('Error: revision-impact companion options require --impact-out <revision_impact_report.json>');
    process.exit(1);
  }

  const comparisonGeneratedAt = impactRequested && options['generated-at'] !== undefined
    ? requireOptionValue('--generated-at', options['generated-at'])
    : nowIso();
  let impactAnalysis = null;
  let impactOutputPath = null;
  let impactMarkdownPath = null;
  let impactArtifactPlan = null;
  let baseline;
  let candidate;
  if (impactRequested) {
    const resolveImpactInputPath = (optionName) => options[optionName] === undefined
      ? null
      : resolveMaybe(requireOptionValue(`--${optionName}`, options[optionName]));
    impactOutputPath = normalizeJsonOutputPath(requireOptionValue('--impact-out', options['impact-out']));
    impactMarkdownPath = options['impact-md-out'] !== undefined
      ? resolveMaybe(requireOptionValue('--impact-md-out', options['impact-md-out']))
      : impactOutputPath.replace(/\.json$/i, '.md');
    impactAnalysis = await createRevisionImpactReportFromPaths({
      projectRoot: PROJECT_ROOT,
      baselineReviewPackPath: baselinePath,
      candidateReviewPackPath: candidatePath,
      baselineReadinessPath: resolveImpactInputPath('baseline-readiness'),
      candidateReadinessPath: resolveImpactInputPath('candidate-readiness'),
      baselineConfigPath: resolveImpactInputPath('baseline-config'),
      candidateConfigPath: resolveImpactInputPath('candidate-config'),
      baselineEvidenceEnvelopePath: resolveImpactInputPath('baseline-evidence-envelope'),
      candidateEvidenceEnvelopePath: resolveImpactInputPath('candidate-evidence-envelope'),
      baselineEvidenceReceiptPath: resolveImpactInputPath('baseline-evidence-receipt'),
      candidateEvidenceReceiptPath: resolveImpactInputPath('candidate-evidence-receipt'),
      generatedAt: comparisonGeneratedAt,
    });
    baseline = assertCanonicalReviewPackDocument(
      impactAnalysis.baseline.reviewPack,
      baselinePath,
      'compare-rev'
    );
    candidate = assertCanonicalReviewPackDocument(
      impactAnalysis.candidate.reviewPack,
      candidatePath,
      'compare-rev'
    );
  } else {
    baseline = await loadCanonicalReviewPackInput([
      '--review-pack',
      baselinePath,
    ], 'compare-rev').then((input) => input.reviewPack);
    candidate = await loadCanonicalReviewPackInput([
      '--review-pack',
      candidatePath,
    ], 'compare-rev').then((input) => input.reviewPack);
  }
  const result = await runPythonJsonScript(PROJECT_ROOT, 'scripts/reporting/revision_diff.py', {
    baseline,
    candidate,
    baseline_path: baselinePath,
    candidate_path: candidatePath,
  }, {
    onStderr: (text) => process.stderr.write(text),
  });
  const diff = result.comparison;
  const comparison = {
    artifact_type: 'revision_comparison',
    schema_version: D_ARTIFACT_SCHEMA_VERSION,
    analysis_version: D_ANALYSIS_VERSION,
    generated_at: comparisonGeneratedAt,
    part_id: baseline?.part?.part_id && baseline?.part?.part_id === candidate?.part?.part_id
      ? baseline.part.part_id
      : null,
    warnings: [],
    coverage: {
      source_artifact_count: 2,
      source_file_count: 2,
      review_priority_count: (baseline?.review_priorities || []).length + (candidate?.review_priorities || []).length,
    },
    confidence: {
      level: 'heuristic',
      score: 0.58,
      rationale: 'Revision comparison is derived from canonical review-pack evidence and summary deltas.',
    },
    source_artifact_refs: [
      buildSourceArtifactRef('review_pack', baselinePath, 'comparison_baseline', 'Baseline review pack JSON'),
      buildSourceArtifactRef('review_pack', candidatePath, 'comparison_candidate', 'Candidate review pack JSON'),
    ],
    ...diff,
  };

  const outputPath = normalizeJsonOutputPath(options.out)
    || artifactPathFor(buildDefaultOutputDir(options['out-dir']), deriveArtifactStem(candidatePath, 'revision'), '_revision_comparison.json');
  const manifestOutputPath = createManifestPath({ primaryOutputPath: outputPath });
  const comparisonContent = `${JSON.stringify(comparison, null, 2)}\n`;
  let impactArtifacts = null;
  let manifestPath;
  if (impactAnalysis) {
    const reservedPaths = [outputPath, manifestOutputPath].map((pathValue) => resolve(pathValue));
    const impactPaths = [impactOutputPath, impactMarkdownPath].map((pathValue) => resolve(pathValue));
    if (new Set(impactPaths).size !== impactPaths.length || impactPaths.some((pathValue) => reservedPaths.includes(pathValue))) {
      throw new Error('Revision comparison, impact JSON, impact Markdown, and artifact manifest outputs must use distinct paths');
    }
    assertValidDArtifact('revision_comparison', comparison, { command: 'compare-rev', path: outputPath });
    const comparisonCompanion = {
      path: outputPath,
      extension: '.json',
      label: 'revision comparison JSON',
      content: comparisonContent,
    };
    const previewPlan = await preflightRevisionImpactArtifactTargets({
      projectRoot: PROJECT_ROOT,
      report: impactAnalysis.report,
      jsonPath: impactOutputPath,
      markdownPath: impactMarkdownPath,
      companionArtifacts: [comparisonCompanion],
    });
    const precomputedEntry = (pathValue) => {
      const entry = previewPlan.entries.find((item) => item.target === resolve(pathValue));
      if (!entry) throw new Error(`Missing prepared output metadata for ${pathValue}`);
      return {
        exists: true,
        size_bytes: Buffer.byteLength(entry.content),
        sha256: createHash('sha256').update(entry.content).digest('hex'),
      };
    };
    const precomputedInputSnapshot = (side) => ({
      exists: true,
      size_bytes: side.sources.review_pack.bytes.length,
      sha256: side.sources.review_pack.sha256,
    });
    const manifestOptions = {
      command: 'compare-rev',
      primaryOutputPath: outputPath,
      manifestPath: manifestOutputPath,
      timestamps: {
        created_at: comparisonGeneratedAt,
        started_at: comparisonGeneratedAt,
        finished_at: comparisonGeneratedAt,
      },
      artifacts: [
        {
          ...createArtifactEntry('revision-comparison.json', outputPath, { label: 'Revision comparison JSON' }),
          precomputed: precomputedEntry(outputPath),
        },
        {
          ...createArtifactEntry('revision-impact.report-json', impactOutputPath, { label: 'Revision impact report JSON' }),
          precomputed: precomputedEntry(impactOutputPath),
        },
        {
          ...createArtifactEntry('revision-impact.report-markdown', impactMarkdownPath, { label: 'Revision impact report Markdown' }),
          precomputed: precomputedEntry(impactMarkdownPath),
        },
        {
          ...createArtifactEntry('input.baseline', baselinePath, { label: 'Baseline JSON' }),
          precomputed: precomputedInputSnapshot(impactAnalysis.baseline),
        },
        {
          ...createArtifactEntry('input.candidate', candidatePath, { label: 'Candidate JSON' }),
          precomputed: precomputedInputSnapshot(impactAnalysis.candidate),
        },
      ],
    };
    const builtManifest = await buildCliManifest(manifestOptions);
    const manifestContent = `${JSON.stringify(builtManifest.manifest, null, 2)}\n`;
    impactArtifactPlan = await preflightRevisionImpactArtifactTargets({
      projectRoot: PROJECT_ROOT,
      report: impactAnalysis.report,
      jsonPath: impactOutputPath,
      markdownPath: impactMarkdownPath,
      companionArtifacts: [
        comparisonCompanion,
        {
          path: manifestOutputPath,
          extension: '.json',
          label: 'revision comparison artifact manifest',
          content: manifestContent,
        },
      ],
    });
    impactArtifacts = await writeRevisionImpactArtifacts({
      preparedPlan: impactArtifactPlan,
    });
    manifestPath = manifestOutputPath;
  } else {
    await writeValidatedJsonArtifact(outputPath, 'revision_comparison', comparison, {
      command: 'compare-rev',
    });
    manifestPath = await writeCliManifest({
      command: 'compare-rev',
      primaryOutputPath: outputPath,
      manifestPath: manifestOutputPath,
      artifacts: [
        createArtifactEntry('revision-comparison.json', outputPath, { label: 'Revision comparison JSON' }),
        createArtifactEntry('input.baseline', baselinePath, { label: 'Baseline JSON' }),
        createArtifactEntry('input.candidate', candidatePath, { label: 'Candidate JSON' }),
      ],
    });
  }
  console.log(`Revision comparison: ${outputPath}`);
  if (impactArtifacts) {
    console.log(`Revision impact report: ${impactArtifacts.jsonPath}`);
    console.log(`Revision impact Markdown: ${impactArtifacts.markdownPath}`);
  }
  console.log(`Manifest: ${manifestPath}`);
}

async function cmdValidate(configPath, flags = []) {
  if (!configPath) {
    console.error('Error: config file path required');
    console.error('  fcad validate configs/examples/ks_flange.toml');
    process.exit(1);
  }

  const absPath = resolveMaybe(configPath);
  const config = await loadConfigForCli(absPath);
  const plan = config.drawing_plan;

  if (!plan || typeof plan !== 'object' || Object.keys(plan).length === 0) {
    console.error('Error: no drawing_plan found in config');
    console.error('Hint: validate expects a plan file (output/*_plan.toml), not a raw config.');
    console.error('  Generate one first: fcad draw configs/examples/ks_flange.toml');
    process.exit(1);
  }

  const { spawn } = await import('node:child_process');

  const pyArgs = [
    join(PROJECT_ROOT, 'scripts', 'plan_validator.py'),
    '-',
    '--json',
  ];
  if (flags.includes('--strict')) pyArgs.push('--strict');

  const proc = spawn('python3', pyArgs, {
    stdio: ['pipe', 'pipe', 'pipe'],
    env: {
      ...process.env,
      PYTHONUTF8: '1',
      PYTHONIOENCODING: 'utf-8',
    },
  });

  let stdout = '';
  let stderr = '';
  let timeoutError = null;
  let hardKillTimer = null;
  proc.stdout.on('data', (c) => { stdout += c; });
  proc.stderr.on('data', (c) => { stderr += c; });

  const timer = setTimeout(() => {
    timeoutError = new Error(`plan_validator.py timed out after ${VALIDATE_TIMEOUT_MS}ms`);
    try {
      proc.kill('SIGTERM');
    } catch {
      // Ignore kill race; close/error handlers will finalize.
    }
    hardKillTimer = setTimeout(() => {
      if (proc.exitCode === null && proc.signalCode === null) {
        try {
          proc.kill('SIGKILL');
        } catch {
          // Process already exited.
        }
      }
    }, 5000);
    hardKillTimer.unref?.();
  }, VALIDATE_TIMEOUT_MS);

  proc.stdin.write(JSON.stringify({ drawing_plan: plan }));
  proc.stdin.end();

  let code;
  try {
    code = await new Promise((resolveCode, rejectCode) => {
      proc.on('close', resolveCode);
      proc.on('error', rejectCode);
    });
  } catch (error) {
    clearTimeout(timer);
    if (hardKillTimer) clearTimeout(hardKillTimer);
    console.error(`Failed to start validator: ${error.message}`);
    process.exit(1);
  }

  clearTimeout(timer);
  if (hardKillTimer) clearTimeout(hardKillTimer);
  if (timeoutError) {
    console.error(timeoutError.message);
    process.exit(1);
  }

  let result;
  try {
    result = JSON.parse(stdout.trim());
  } catch {
    console.error('Failed to parse validator output:', stdout);
    if (stderr) console.error(stderr);
    process.exit(1);
  }

  // Pretty output
  if (result.valid) {
    console.log(`VALID (0 errors, ${result.warnings.length} warning(s))`);
  } else {
    console.log(`INVALID (${result.errors.length} error(s), ${result.warnings.length} warning(s))`);
  }
  for (const e of result.errors) {
    console.log(`  ERROR: ${e}`);
  }
  for (const w of result.warnings) {
    console.log(`  WARN:  ${w}`);
  }

  process.exit(Number.isInteger(code) ? code : 1);
}

async function cmdValidateConfig(rawArgs = []) {
  const { positional, options } = parseCliArgs(rawArgs);
  const configPath = resolveMaybe(positional[0]);

  if (!configPath) {
    console.error('Error: config file path required');
    console.error('  fcad validate-config configs/examples/ks_bracket.toml');
    process.exit(1);
  }

  const { parsed } = await readRawConfigFile(configPath);
  const validation = validateConfigDocument(parsed, { filepath: configPath });
  const strict = options.strict === true;
  const effectiveValid = validation.valid && (!strict || validation.summary.warnings.length === 0);

  if (options.json === true) {
    console.log(JSON.stringify({
      valid: effectiveValid,
      strict,
      counts: {
        errors: validation.summary.errors.length,
        warnings: validation.summary.warnings.length,
        changed_fields: validation.summary.changed_fields.length,
        deprecated_fields: validation.summary.deprecated_fields.length,
        manual_follow_up: validation.summary.manual_follow_up.length,
      },
      ...validation.summary,
    }, null, 2));
  } else {
    summarizeConfigValidation(configPath, validation, { strict });
  }

  process.exit(effectiveValid ? 0 : 1);
}

async function cmdMigrateConfig(rawArgs = []) {
  const { positional, options } = parseCliArgs(rawArgs);
  const configPath = resolveMaybe(positional[0]);

  if (!configPath) {
    console.error('Error: config file path required');
    console.error('  fcad migrate-config configs/examples/ks_bracket.toml --out output/ks_bracket.migrated.toml');
    process.exit(1);
  }

  const { parsed, format } = await readRawConfigFile(configPath);
  const migration = migrateConfigDocument(parsed, { filepath: configPath });
  if (migration.summary.errors.length > 0) {
    summarizeConfigValidation(configPath, { valid: false, summary: migration.summary });
    process.exit(1);
  }

  const outputPath = resolveMaybe(options.out) || defaultMigratedConfigPath(configPath, format);
  const outputFormat = extname(outputPath).toLowerCase() === '.json' ? 'json' : 'toml';
  mkdirSync(dirname(outputPath), { recursive: true });
  writeFileSync(outputPath, serializeConfig(migration.config, outputFormat), 'utf8');

  console.log(`Migrated config written to: ${outputPath}`);
  summarizeConfigValidation(configPath, { valid: true, summary: migration.summary });
}

async function cmdServe(rawArgs = []) {
  const { positional, options } = parseCliArgs(rawArgs);
  const requestedPort = positional[0];

  if (requestedPort === 'help' || options.help === true || options.h === true) {
    console.log(SERVE_USAGE);
    return;
  }

  if (positional.length > 1) {
    console.error(`Error: unexpected extra positional arguments for serve: ${positional.slice(1).join(' ')}`);
    console.error(SERVE_USAGE);
    process.exit(1);
  }

  if (requestedPort !== undefined && !/^\d+$/.test(requestedPort)) {
    console.error(`Error: serve port must be a positive integer, received "${requestedPort}"`);
    console.error(SERVE_USAGE);
    process.exit(1);
  }

  const port = Number.parseInt(requestedPort || '3000', 10);

  if (options.legacy === true || options['legacy-viewer'] === true) {
    console.warn('Warning: fcad serve --legacy-viewer starts the legacy viewer shell.');
    const { startServer } = await import('../server.js');
    startServer(port);
    return;
  }

  const jobsDir = resolveMaybe(options['jobs-dir']) || resolve(PROJECT_ROOT, 'output', 'jobs');
  const { startLocalApiServer } = await import('../src/server/local-api-server.js');
  await startLocalApiServer({
    port,
    jobsDir,
    projectRoot: PROJECT_ROOT,
  });
}

async function cmdDesign(description) {
  if (!description || !description.trim()) {
    console.error('Error: description string required');
    console.error('  fcad design "shaft with two bearings"');
    process.exit(1);
  }

  console.log(`Generating design from: "${description}"`);
  const result = await runDesignTask({
    freecadRoot: PROJECT_ROOT,
    runScript,
    loadConfig: loadConfigForCli,
    mode: 'design',
    description: description.trim(),
  });

  if (!result.toml) {
    console.error('Error: Failed to generate valid TOML');
    process.exit(1);
  }

  // Derive filename from mechanism_type or description
  const rawName = result.report?.mechanism_type || description;
  const fileName = rawName.toLowerCase().replace(/[^a-z0-9]+/g, '_').replace(/^_|_$/g, '').slice(0, 60);
  const safeFileName = fileName || 'generated_design';

  // Save to configs/generated/
  const generatedDir = resolve(import.meta.dirname, '..', 'configs', 'generated');
  mkdirSync(generatedDir, { recursive: true });
  const tomlPath = resolve(generatedDir, `${safeFileName}.toml`);
  if (!tomlPath.startsWith(`${generatedDir}${sep}`)) {
    console.error('Error: invalid output path');
    process.exit(1);
  }
  writeFileSync(tomlPath, result.toml, 'utf8');
  console.log(`TOML saved: ${tomlPath}`);

  if (result.report) {
    console.log(`\nDesign: ${result.report.mechanism_type || 'unknown'}`);
    console.log(`  DOF: ${result.report.dof || '?'}`);
    if (result.report.motion_chain) {
      console.log(`  Chain: ${result.report.motion_chain.join(' → ')}`);
    }
  }

  // Build the generated TOML
  console.log('\nBuilding model...');
  await cmdCreate(tomlPath);
  console.log('\nLegacy viewer: fcad serve --legacy-viewer → http://localhost:3000');
}

async function cmdDraw(rawArgs = []) {
  const repoContext = collectRepoContext(PROJECT_ROOT);
  const startedAt = nowIso();
  // Parse: fcad draw <config> [--override <path>] [--flags...]
  const flags = [];
  const positional = [];
  let overridePath = null;
  let failUnderValue = null;
  let weightsPresetValue = null;
  let strictQuality = false;
  for (let i = 0; i < rawArgs.length; i++) {
    const arg = rawArgs[i];
    if (arg === '--override') {
      overridePath = requireOptionValue('--override', rawArgs[i + 1], 'fcad draw <config> --override <path>');
      i += 1;
    } else if (arg === '--fail-under') {
      failUnderValue = requireOptionValue('--fail-under', rawArgs[i + 1], 'fcad draw <config> --fail-under <number>');
      i += 1;
      flags.push('--fail-under');
    } else if (arg.startsWith('--fail-under=')) {
      failUnderValue = requireOptionValue('--fail-under', arg.split('=')[1], 'fcad draw <config> --fail-under <number>');
      flags.push('--fail-under');
    } else if (arg === '--weights-preset') {
      weightsPresetValue = requireOptionValue('--weights-preset', rawArgs[i + 1], 'fcad draw <config> --weights-preset <preset>');
      i += 1;
      flags.push('--weights-preset');
    } else if (arg.startsWith('--weights-preset=')) {
      weightsPresetValue = requireOptionValue('--weights-preset', arg.split('=')[1], 'fcad draw <config> --weights-preset <preset>');
      flags.push('--weights-preset');
    } else if (arg === '--strict-quality') {
      strictQuality = true;
      flags.push('--strict-quality');
    } else if (arg.startsWith('--')) {
      flags.push(arg);
    } else {
      positional.push(arg);
    }
  }
  const configPath = positional[0];

  if (!configPath) {
    console.error('Error: config file path required');
    console.error('  fcad draw configs/examples/ks_flange.toml');
    process.exit(1);
  }
  const absPath = resolveMaybe(configPath);
  let configDocument = null;
  try {
    configDocument = await loadConfigDocumentForCli(absPath);
    const result = await runDrawPipeline({
      projectRoot: PROJECT_ROOT,
      configPath: absPath,
      flags,
      overridePath,
      failUnderValue,
      weightsPresetValue,
      strictQuality,
      loadConfig: loadConfigForCli,
      loadConfigSnapshot: loadConfigDocumentForCli,
      deepMerge,
      generateDrawing,
      runScript: runWithCliStderr,
      onInfo: (message) => console.log(message),
      onError: (message) => console.error(message),
    });
    const svgPath = result?.drawing_paths?.find((entry) => entry.format === 'svg')?.path
      || result?.svg_path
      || result?.drawing_path
      || configDocument.config.export?.directory
      || null;
    const manifestPath = await writeCliManifest({
      command: 'draw',
      configPath: absPath,
      configSummary: configDocument.summary,
      config: configDocument.config,
      primaryOutputPath: svgPath,
      outputDir: configDocument.config.export?.directory || null,
      artifacts: collectDrawManifestArtifacts(result, { surface: 'cli' }),
    });
    const drawManifestWarnings = uniqueStrings([
      ...(configDocument.summary?.warnings || []),
      ...drawingQualityManifestWarnings(result.drawing_quality),
    ]);
    const configSource = result.effective_input?.sources?.find((entry) => entry.role === 'config');
    await emitOutputManifestSafe({
      command: 'draw',
      commandArgs: rawArgs,
      repoContext,
      startedAt,
      inputPath: absPath,
      inputRecord: configSource && {
        path: configSource.path,
        sha256: configSource.sha256,
        size_bytes: configSource.size_bytes,
      },
      effectiveInput: result.effective_input || null,
      primaryOutputPath: svgPath,
      outputDir: configDocument.config.export?.directory || null,
      outputs: (result.drawing_paths || [])
        .map((entry) => createOutputEntry(`drawing.${String(entry.format).toLowerCase()}`, entry.path))
        .concat(result.drawing_quality_path ? [createOutputEntry('drawing.quality-json', result.drawing_quality_path)] : [])
        .concat(result.extracted_drawing_semantics_path ? [createOutputEntry('drawing.extracted-semantics-json', result.extracted_drawing_semantics_path)] : [])
        .concat(result.drawing_intent_json ? [createOutputEntry('drawing.intent-json', result.drawing_intent_json)] : [])
        .concat(result.feature_catalog_json ? [createOutputEntry('drawing.feature-catalog-json', result.feature_catalog_json)] : [])
        .concat(result.authored_config_path ? [createOutputEntry('drawing.authored-config-json', result.authored_config_path)] : [])
        .concat(result.effective_config_path ? [createOutputEntry('drawing.effective-config-json', result.effective_config_path)] : [])
        .filter(Boolean),
      linkedArtifacts: {
        ...buildDrawLinkedArtifactsFromSvg(svgPath),
        ...(result.reviewer_feedback_path ? { reviewer_feedback_json: result.reviewer_feedback_path } : {}),
      },
      warnings: drawManifestWarnings,
    });
    console.log(`Manifest: ${manifestPath}`);
    return result;
  } catch (error) {
    if (error?.result && configDocument?.config) {
      const strictSvgPath = error.result?.drawing_paths?.find((entry) => entry.format === 'svg')?.path
        || error.result?.svg_path
        || error.result?.drawing_path
        || configDocument.config.export?.directory
        || null;
      const failureManifestPath = await writeCliManifest({
        command: 'draw',
        status: 'failed',
        configPath: absPath,
        configSummary: configDocument.summary,
        config: configDocument.config,
        primaryOutputPath: strictSvgPath,
        outputDir: configDocument.config.export?.directory || null,
        artifacts: collectDrawManifestArtifacts(error.result, { surface: 'cli' }),
        warnings: configDocument.summary?.warnings || [],
        details: {
          strict_quality: true,
          strict_quality_failure: true,
        },
      });
      console.error(`Manifest: ${failureManifestPath}`);
    }
    const predicted = buildExpectedDrawArtifacts(configDocument?.config || {});
    await emitOutputManifestSafe({
      command: 'draw',
      commandArgs: rawArgs,
      repoContext,
      startedAt,
      inputPath: absPath,
      primaryOutputPath: predicted.primaryOutputPath,
      outputDir: configDocument?.config?.export?.directory || null,
      outputs: predicted.outputs,
      linkedArtifacts: predicted.linkedArtifacts,
      warnings: configDocument?.summary?.warnings || [],
      errors: [error.message],
      status: 'fail',
    });
    throw error;
  }
}

async function cmdSweep(rawArgs = []) {
  const { positional, options } = parseCliArgs(rawArgs);
  const configPath = resolveMaybe(positional[0]);
  const matrixPath = resolveMaybe(options.matrix);
  const outputDir = resolveMaybe(options['out-dir']);

  if (!configPath) {
    console.error('Error: config file path required');
    console.error('  fcad sweep configs/examples/ks_bracket.toml --matrix configs/examples/sweeps/ks_bracket_geometry_sweep.toml');
    process.exit(1);
  }

  if (!matrixPath) {
    console.error('Error: sweep requires --matrix <file>');
    console.error('  fcad sweep configs/examples/ks_bracket.toml --matrix configs/examples/sweeps/ks_bracket_geometry_sweep.toml');
    process.exit(1);
  }

  requireExistingInputFile('config', configPath);
  requireExistingInputFile('matrix', matrixPath);

  const result = await runSweep({
    projectRoot: PROJECT_ROOT,
    configPath,
    matrixPath,
    outputDir,
    loadConfig: loadConfigForCli,
    onInfo: (message) => console.log(message),
    onStderr: (text) => process.stderr.write(text),
  });

  console.log(`Sweep output directory: ${result.output_dir}`);
  console.log(`Sweep summary JSON: ${result.summary_json}`);
  console.log(`Sweep summary CSV: ${result.summary_csv}`);
  console.log(`Sweep manifest: ${result.manifest_path}`);
  console.log(`  Successful variants: ${result.summary.successful_variants}`);
  console.log(`  Failed variants: ${result.summary.failed_variants}`);
  if (result.summary.best_by_min_mass) {
    console.log(`  Min mass: ${result.summary.best_by_min_mass.variant_id} (${result.summary.best_by_min_mass.value} kg)`);
  }
  if (result.summary.best_by_min_cost) {
    console.log(`  Min cost: ${result.summary.best_by_min_cost.variant_id} (${result.summary.best_by_min_cost.value})`);
  }
  if (result.summary.stress_threshold) {
    console.log(
      `  Stress threshold ${result.summary.stress_threshold.threshold_mpa} MPa: `
      + `${result.summary.stress_threshold.pass_count} pass / ${result.summary.stress_threshold.fail_count} fail`
    );
  }
}

async function cmdCreate(rawArgs = []) {
  const { positional, options } = parseCliArgs(rawArgs);
  if (positional.length > 1) {
    console.error('Error: create accepts a single config file path');
    process.exit(1);
  }
  const [configPath] = positional;
  const strictQuality = Boolean(options['strict-quality']);
  const repoContext = collectRepoContext(PROJECT_ROOT);
  const startedAt = nowIso();
  if (!configPath) {
    console.error('Error: config file path required');
    process.exit(1);
  }

  const absPath = resolveMaybe(configPath);
  console.log(`Loading config: ${absPath}`);

  let configDocument = null;
  let config = null;
  try {
    configDocument = await loadConfigDocumentForCli(absPath);
    config = configDocument.config;
    console.log(`Creating model: ${config.name || 'unnamed'}`);
    console.log(`  Shapes: ${config.shapes?.length || 0}`);
    console.log(`  Operations: ${config.operations?.length || 0}`);

    const runtimeInput = structuredClone(config);
    const result = await createModel({
      freecadRoot: PROJECT_ROOT,
      runScript: (script, input, opts = {}) => runScript(script, input, {
        ...opts,
        onStderr: (text) => process.stderr.write(text),
      }),
      loadConfig: loadConfigForCli,
      config,
    });

    if (!result.success) {
      throw new Error(result.error || 'Model creation failed');
    }

    const createQuality = await generateCreateQualityArtifact({
      createResult: result,
      configPath: absPath,
      config,
      strictQuality,
      runScript: (script, input, opts = {}) => runScript(script, input, {
        ...opts,
        onStderr: (text) => process.stderr.write(text),
      }),
    });
    const effectiveConfigPath = createQuality.path.replace(/_create_quality\.json$/i, '_create_effective_config.json');
    writeFileSync(effectiveConfigPath, JSON.stringify(runtimeInput, null, 2));
    result.effective_config_path = effectiveConfigPath;

    const outputManifestWarnings = [
      ...(configDocument.summary?.warnings || []),
      ...createQuality.report.warnings.map((warning) => `Create quality: ${warning}`),
      ...(!createQuality.strictFailure
        ? createQuality.report.blocking_issues.map((warning) => `Create quality blocking issue: ${warning}`)
        : []),
    ];
    const outputManifestErrors = createQuality.strictFailure
      ? createQuality.report.blocking_issues.map((issue) => `Create quality blocking issue: ${issue}`)
      : [];
    const firstExportPath = result.exports?.[0]?.path || config.export?.directory || null;
    const manifestPath = await writeCliManifest({
      command: 'create',
      configPath: absPath,
      configSummary: configDocument.summary,
      config,
      primaryOutputPath: firstExportPath,
      outputDir: config.export?.directory || null,
      artifacts: [
        ...collectCreateManifestArtifacts(result, { prefix: 'model' }),
        ...createPartFileArtifactEntries(result.assembly?.part_files),
        createArtifactEntry('model.create-quality', createQuality.path, {
          label: 'Create quality JSON',
          scope: 'user-facing',
          stability: 'stable',
        }),
      ].filter(Boolean),
    });
    await emitOutputManifestSafe({
      command: 'create',
      commandArgs: strictQuality ? [configPath, '--strict-quality'] : [configPath],
      repoContext,
      startedAt,
      inputPath: absPath,
      inputRecord: configDocument.input_record,
      effectiveInput: {
        schema_version: '1.0',
        authored_config_kind: 'model.effective-config-json',
        runtime_config_kind: 'model.effective-config-json',
        sources: [{ role: 'config', ...configDocument.input_record }],
        recipe: { kind: 'create-v1' },
      },
      primaryOutputPath: result.exports?.[0]?.path || null,
      outputDir: config.export?.directory || null,
      outputs: [
        ...createOutputEntriesFromExports(result.exports, 'model'),
        ...createOutputEntriesFromPartFiles(result.assembly?.part_files),
        createOutputEntry('model.create-quality-json', createQuality.path),
        createOutputEntry('model.effective-config-json', effectiveConfigPath),
      ],
      linkedArtifacts: {
        quality_json: createQuality.path,
      },
      warnings: outputManifestWarnings,
      errors: outputManifestErrors,
      status: resolveOutputManifestStatus({
        warnings: outputManifestWarnings,
        errors: outputManifestErrors,
      }),
    });
    console.log('\nModel created successfully!');
    console.log(`  Volume: ${result.model.volume} mm³`);
    console.log(`  Faces: ${result.model.faces}, Edges: ${result.model.edges}`);
    const bb = result.model.bounding_box;
    console.log(`  Bounding box: ${bb.size[0]} × ${bb.size[1]} × ${bb.size[2]} mm`);
    if (result.assembly) {
      console.log(`  Assembly: ${result.assembly.part_count} parts`);
      for (const [name, meta] of Object.entries(result.assembly.parts)) {
        console.log(`    ${name}: vol=${meta.volume} mm³, faces=${meta.faces}`);
      }
    }
    if (result.exports?.length > 0) {
      console.log('  Exports:');
      for (const exp of result.exports) {
        console.log(`    ${exp.format}: ${exp.path} (${exp.size_bytes} bytes)`);
      }
    }
    console.log(`  Create quality: ${createQuality.report.status}`);
    console.log(`  Create quality report: ${createQuality.path}`);
    if (createQuality.report.warnings.length > 0) {
      console.log('  Create quality warnings:');
      for (const warning of createQuality.report.warnings) {
        console.log(`    - ${warning}`);
      }
    }
    if (createQuality.report.blocking_issues.length > 0) {
      console.log('  Create quality blocking issues:');
      for (const issue of createQuality.report.blocking_issues) {
        console.log(`    - ${issue}`);
      }
    }
    console.log(`  Manifest: ${manifestPath}`);
    if (createQuality.strictFailure) {
      console.error('\nCreate completed, but --strict-quality found blocking quality issues.');
      process.exit(1);
    }
    return result;
  } catch (error) {
    await emitOutputManifestSafe({
      command: 'create',
      commandArgs: strictQuality ? [configPath, '--strict-quality'] : [configPath],
      repoContext,
      startedAt,
      inputPath: absPath,
      outputDir: config?.export?.directory || null,
      outputs: buildExpectedModelOutputs(config),
      warnings: configDocument?.summary?.warnings || [],
      errors: [error.message],
      status: 'fail',
    });
    console.error(`\nError: ${error.message}`);
    process.exit(1);
  }
}

async function cmdFem(rawArgs = []) {
  const repoContext = collectRepoContext(PROJECT_ROOT);
  const startedAt = nowIso();
  const { positional, options } = parseCliArgs(rawArgs);
  const configPath = positional[0];
  if (!configPath) {
    console.error('Error: config file path required');
    process.exit(1);
  }

  const absPath = resolveMaybe(configPath);
  const manifestPath = resolveManifestOutputPath(options);
  console.log(`Loading config: ${absPath}`);

  let configDocument = null;
  let config = null;
  try {
    configDocument = await loadConfigDocumentForCli(absPath);
    config = configDocument.config;
    const analysisType = config.fem?.analysis_type || 'static';
    console.log(`FEM Analysis: ${config.name || 'unnamed'} (${analysisType})`);
    console.log(`  Shapes: ${config.shapes?.length || 0}`);
    console.log(`  Constraints: ${config.fem?.constraints?.length || 0}`);

    const result = await runFemService({
      freecadRoot: PROJECT_ROOT,
      runScript: runWithCliStderr,
      loadConfig: loadConfigForCli,
      configPath: absPath,
      config,
      fem: config.fem || {},
    });

    if (!result.success) {
      throw new Error(result.error || 'FEM analysis failed');
    }

    const fem = result.fem;
    const mat = fem.material;
    console.log(`\nFEM Analysis: ${result.model.name} (${fem.analysis_type})`);
    console.log(`  Material: ${mat.name} (E=${mat.youngs_modulus} MPa)`);
    console.log(`  Mesh: ${fem.mesh.nodes.toLocaleString()} nodes, ${fem.mesh.elements.toLocaleString()} elements (${fem.mesh.element_type})`);
    console.log('');
    console.log('  Results:');
    console.log(`    Max displacement: ${fem.results.displacement.max.toFixed(4)} mm (Node ${fem.results.displacement.max_node})`);
    console.log(`    Max von Mises stress: ${fem.results.von_mises.max.toFixed(2)} MPa (Node ${fem.results.von_mises.max_node})`);
    console.log(`    Min von Mises stress: ${fem.results.von_mises.min.toFixed(2)} MPa`);
    console.log(`    Safety factor: ${fem.results.safety_factor} (yield=${mat.yield_strength} MPa)`);

    if (result.exports?.length > 0) {
      console.log('  Exports:');
      for (const exp of result.exports) {
        console.log(`    ${exp.format}: ${exp.path} (${exp.size_bytes} bytes)`);
      }
    }

    const emittedManifestPath = await writeStdoutCommandManifest({
      manifestPath,
      command: 'fem',
      configPath: absPath,
      configSummary: configDocument.summary,
      config,
      artifacts: createAnalysisExportEntries(result, 'analysis.fem'),
      details: {
        analysis_type: fem.analysis_type || null,
        export_count: result.exports?.length || 0,
        safety_factor: fem.results?.safety_factor ?? null,
      },
    });
    await emitOutputManifestSafe({
      command: 'fem',
      commandArgs: rawArgs,
      repoContext,
      startedAt,
      inputPath: absPath,
      primaryOutputPath: result.document_path || result.exports?.[0]?.path || null,
      outputDir: config.export?.directory || null,
      outputs: [
        ...(result.document_path ? [createOutputEntry('analysis.fem.fcstd', result.document_path)] : []),
        ...createOutputEntriesFromExports(result.exports, 'analysis.fem'),
      ],
      warnings: configDocument.summary?.warnings || [],
    });
    if (emittedManifestPath) {
      console.log(`  Manifest: ${emittedManifestPath}`);
    }
    return result;
  } catch (error) {
    await emitOutputManifestSafe({
      command: 'fem',
      commandArgs: rawArgs,
      repoContext,
      startedAt,
      inputPath: absPath,
      outputDir: config?.export?.directory || null,
      outputs: buildExpectedFemOutputs(config),
      warnings: configDocument?.summary?.warnings || [],
      errors: [error.message],
      status: 'fail',
    });
    console.error(`\nError: ${error.message}`);
    process.exit(1);
  }
}

async function cmdTolerance(rawArgs = []) {
  const repoContext = collectRepoContext(PROJECT_ROOT);
  const startedAt = nowIso();
  const { positional, options } = parseCliArgs(rawArgs);
  const configPath = positional[0];
  if (!configPath) {
    console.error('Error: config file path required');
    console.error('  fcad tolerance configs/examples/ptu_assembly_mates.toml');
    process.exit(1);
  }

  const absPath = resolveMaybe(configPath);
  const manifestPath = resolveManifestOutputPath(options);
  console.log(`Loading config: ${absPath}`);

  let configDocument = null;
  let config = null;
  try {
    configDocument = await loadConfigDocumentForCli(absPath);
    config = configDocument.config;

    config.tolerance = config.tolerance || {};
    if (options.recommend) config.tolerance.recommend = true;
    if (options.csv) config.tolerance.csv = true;
    if (options['monte-carlo']) config.tolerance.monte_carlo = true;

    const modelName = config.name || 'unnamed';
    console.log(`Tolerance Analysis: ${modelName}`);

    const result = await runToleranceService({
      freecadRoot: PROJECT_ROOT,
      runScript: runWithCliStderr,
      loadConfig: loadConfigForCli,
      config,
      standard: config.standard,
      monteCarlo: options['monte-carlo'] ? true : undefined,
    });

    if (!result.success) {
      throw new Error(result.error || 'Tolerance analysis failed');
    }

    const pairs = result.pairs || [];
    const stack = result.stack_up || {};

    if (pairs.length === 0) {
      console.log('\nNo tolerance pairs found. Add coaxial mates or [tolerance_pairs] to config.');
    } else {
      console.log(`\n=== Tolerance Analysis Report ===\n`);
      for (const pr of pairs) {
        console.log(`Pair: ${pr.shaft_part} (${pr.shaft_spec}) ↔ ${pr.bore_part} (${pr.hole_spec})`);
        console.log(`  Nominal Ø${pr.nominal_d} mm, Spec: ${pr.spec}`);
        console.log(`  Bore:  ${pr.bore_range}`);
        console.log(`  Shaft: ${pr.shaft_range}`);
        console.log(`  Fit: ${pr.fit_type}, Clearance: ${pr.clearance_min.toFixed(3)} ~ ${pr.clearance_max.toFixed(3)} mm`);
        console.log(`  Status: ${pr.status}`);
        console.log('');
      }

      if (stack.chain_length > 0) {
        console.log(`--- Stack-up Analysis (${stack.chain_length} pairs) ---`);
        console.log(`  Worst case: ±${(stack.worst_case_mm / 2).toFixed(4)} mm`);
        console.log(`  RSS (3σ):   ±${(stack.rss_3sigma_mm / 2).toFixed(4)} mm`);
        console.log(`  Mean gap:   ${stack.mean_gap_mm.toFixed(4)} mm`);
        console.log(`  Assembly success rate: ${stack.success_rate_pct}%`);
      }

      const mc = result.monte_carlo;
      if (mc) {
        console.log(`\n--- Monte Carlo Simulation (N=${mc.num_samples}, ${mc.distribution}) ---`);
        console.log(`  Mean gap:   ${mc.mean_mm.toFixed(4)} mm  (σ=${mc.std_mm.toFixed(4)})`);
        console.log(`  Cpk:        ${mc.cpk}`);
        console.log(`  Fail rate:  ${mc.fail_rate_pct}%`);
        const p = mc.percentiles;
        console.log(`  Percentiles: P0.1=${p.p0_1.toFixed(4)} | P1=${p.p1.toFixed(4)} | P50=${p.p50.toFixed(4)} | P99=${p.p99.toFixed(4)} | P99.9=${p.p99_9.toFixed(4)}`);
        const hist = mc.histogram;
        const maxCount = Math.max(...hist.counts);
        console.log(`  Histogram (gap mm):`);
        for (let i = 0; i < hist.counts.length; i++) {
          const lo = hist.edges[i].toFixed(3);
          const barLen = Math.round((hist.counts[i] / maxCount) * 30);
          const bar = '█'.repeat(barLen);
          console.log(`    ${lo.padStart(7)} |${bar} ${hist.counts[i]}`);
        }
      }
    }

    if (result.exports?.length > 0) {
      console.log('\nExports:');
      for (const exp of result.exports) {
        console.log(`  ${exp.format.toUpperCase()}: ${exp.path} (${exp.size_bytes} bytes)`);
      }
    }

    const emittedManifestPath = await writeStdoutCommandManifest({
      manifestPath,
      command: 'tolerance',
      configPath: absPath,
      configSummary: configDocument.summary,
      config,
      artifacts: createAnalysisExportEntries(result, 'analysis.tolerance'),
      details: {
        pair_count: result.pairs?.length || 0,
        stack_up_pairs: result.stack_up?.chain_length ?? 0,
        includes_monte_carlo: Boolean(result.monte_carlo),
        export_count: result.exports?.length || 0,
      },
    });
    await emitOutputManifestSafe({
      command: 'tolerance',
      commandArgs: rawArgs,
      repoContext,
      startedAt,
      inputPath: absPath,
      primaryOutputPath: result.exports?.[0]?.path || null,
      outputDir: config.export?.directory || null,
      outputs: createOutputEntriesFromExports(result.exports, 'analysis.tolerance'),
      warnings: configDocument.summary?.warnings || [],
    });
    if (emittedManifestPath) {
      console.log(`  Manifest: ${emittedManifestPath}`);
    }
    return result;
  } catch (error) {
    await emitOutputManifestSafe({
      command: 'tolerance',
      commandArgs: rawArgs,
      repoContext,
      startedAt,
      inputPath: absPath,
      outputDir: config?.export?.directory || null,
      outputs: buildExpectedToleranceOutputs(config),
      warnings: configDocument?.summary?.warnings || [],
      errors: [error.message],
      status: 'fail',
    });
    console.error(`\nError: ${error.message}`);
    process.exit(1);
  }
}

async function cmdDfm(rawArgs = []) {
  const repoContext = collectRepoContext(PROJECT_ROOT);
  const startedAt = nowIso();
  const { positional, options } = parseCliArgs(rawArgs);
  let processValue = options.process === true
    ? requireOptionValue('--process', options.process, 'Allowed: machining|casting|sheet_metal|3d_printing')
    : (options.process || null);
  const profileName = options.profile === true
    ? requireOptionValue('--profile', options.profile, 'Provide a shop profile name under configs/profiles')
    : (options.profile || null);
  const accessAxisRaw = options['access-axis'] === true
    ? requireOptionValue('--access-axis', options['access-axis'], 'Expected x,y,z vector such as 0,0,1')
    : (options['access-axis'] || null);
  const inputArg = positional[0];
  if (!inputArg) {
    console.error('Error: config or CAD model file path required');
    console.error('  fcad dfm configs/examples/ks_flange.toml');
    console.error('  fcad dfm model.step --process machining');
    process.exit(1);
  }

  let accessAxis = null;
  if (accessAxisRaw) {
    const parts = String(accessAxisRaw).split(',').map((part) => Number(part.trim()));
    if (parts.length !== 3 || parts.some((n) => !Number.isFinite(n)) || Math.hypot(...parts) <= 1e-9) {
      console.error(`Error: invalid --access-axis '${accessAxisRaw}' (expected non-zero x,y,z such as 0,0,1)`);
      process.exit(1);
    }
    accessAxis = parts;
  }

  if (processValue && !VALID_DFM_PROCESSES.has(processValue)) {
    console.error(`Error: invalid --process '${processValue}'`);
    console.error('  Allowed: machining|casting|sheet_metal|3d_printing');
    process.exit(1);
  }

  const absPath = resolveMaybe(inputArg);
  const manifestPath = resolveManifestOutputPath(options);
  const isCadModel = isBrepDfmModelPath(absPath);
  const strict = Boolean(options.strict);

  let configDocument = null;
  let config = null;
  try {
    let result;
    if (isCadModel) {
      const targetProcess = processValue || 'machining';
      if (!options.json) {
        console.log(`Loading model: ${absPath}`);
        console.log(`DFM Analysis: ${basename(absPath)} (process: ${targetProcess})\n`);
      }

      result = await runDfm({
        freecadRoot: PROJECT_ROOT,
        runScript: runWithCliStderr,
        modelPath: absPath,
        process: targetProcess,
        profileName,
        accessAxis,
      });
    } else {
      if (!options.json) {
        console.log(`Loading config: ${absPath}`);
      }
      configDocument = await loadConfigDocumentForCli(absPath);
      config = configDocument.config;

      config.manufacturing = config.manufacturing || {};
      if (processValue) {
        config.manufacturing.process = processValue;
      }

      const modelName = config.name || 'unnamed';
      if (!options.json) {
        console.log(`DFM Analysis: ${modelName} (process: ${config.manufacturing.process || 'machining'})\n`);
      }

      result = await runDfm({
        freecadRoot: PROJECT_ROOT,
        runScript: runWithCliStderr,
        loadConfig: loadConfigForCli,
        config,
        process: config.manufacturing.process || 'machining',
        profileName,
        standard: config.standard,
        accessAxis,
      });
    }

    if (!result.success) {
      const err = new Error(result.error || 'DFM analysis failed');
      if (result.code) err.code = result.code;
      throw err;
    }

    const { checks, summary, score } = result;
    const issues = Array.isArray(result.issues) ? result.issues : [];

    if (options.json) {
      console.log(JSON.stringify(result, null, 2));
    } else {
      console.log(`=== DFM Report (${result.process}) ===`);
      if (result.analysis_engine) {
        const sourceLabel = result.analysis_source || result.analysis_basis || 'default';
        console.log(`DFM Engine: ${result.analysis_engine} (source: ${sourceLabel}, confidence: ${result.overall_confidence || 'standard'})`);
      }
      console.log('');

      if (checks.length === 0) {
        console.log('  No DFM issues detected by the available checks.\n');
      } else if (issues.length > 0) {
        for (const issue of issues) {
          const icon = issue.status === 'fail' ? '\x1b[31mFAIL\x1b[0m'
            : issue.severity === 'info' ? '\x1b[36mINFO\x1b[0m'
            : '\x1b[33mWARN\x1b[0m';
          console.log(`  [${icon}] ${issue.rule_id} (${issue.severity}): ${issue.message}`);
          if (
            issue.actual_value !== null && issue.actual_value !== undefined
            && issue.required_value !== null && issue.required_value !== undefined
          ) {
            const actualUnit = issue.actual_unit ? ` ${issue.actual_unit}` : '';
            const requiredUnit = issue.required_unit ? ` ${issue.required_unit}` : '';
            const deltaUnit = issue.actual_unit || issue.required_unit ? ` ${issue.actual_unit || issue.required_unit}` : '';
            const deltaValue = typeof issue.delta === 'number'
              ? issue.delta.toFixed(3).replace(/\.?0+$/, '')
              : issue.delta;
            console.log(`         actual=${issue.actual_value}${actualUnit}, required=${issue.required_value}${requiredUnit}, delta=${deltaValue}${deltaUnit}`);
          }
          if (issue.suggested_fix) {
            console.log(`         fix: ${issue.suggested_fix}`);
          }
        }
        console.log('');
      } else {
        for (const c of checks) {
          const icon = c.severity === 'error' ? '\x1b[31mERROR\x1b[0m'
            : c.severity === 'warning' ? '\x1b[33mWARN \x1b[0m'
            : '\x1b[36mINFO \x1b[0m';
          console.log(`  [${icon}] ${c.code}: ${c.message}`);
          if (c.recommendation) {
            console.log(`         → ${c.recommendation}`);
          }
        }
        console.log('');
      }

      if (Array.isArray(result.unverified_geometry) && result.unverified_geometry.length > 0) {
        console.log('Unverified geometry:');
        for (const item of result.unverified_geometry) {
          console.log(`  - ${item.reason}: ${item.detail}`);
        }
      }

      console.log(`Summary: ${summary.errors} errors, ${summary.warnings} warnings, ${summary.info} info`);
      if (summary.severity_counts) {
        console.log(`Severity: ${summary.severity_counts.critical || 0} critical, ${summary.severity_counts.major || 0} major, ${summary.severity_counts.minor || 0} minor, ${summary.severity_counts.info || 0} info`);
      }
      if (Array.isArray(summary.top_fixes) && summary.top_fixes.length > 0) {
        console.log('Top fixes:');
        for (const fix of summary.top_fixes) {
          console.log(`  - ${fix.rule_id}: ${fix.suggested_fix}`);
        }
      }
      console.log(`DFM Score: ${score}/100`);
    }
    const slotCornerRelief = issues.find((issue) => issue.evidence?.measurement === 'slot_side_relief');

    const emittedManifestPath = await writeStdoutCommandManifest({
      manifestPath,
      command: 'dfm',
      status: strict && summary.warnings > 0
        ? 'failed'
        : summary.errors > 0
          ? 'failed'
          : 'succeeded',
      configPath: isCadModel ? null : absPath,
      configSummary: configDocument?.summary || null,
      config,
      inputPath: isCadModel ? absPath : null,
      inputType: isCadModel ? 'cad_model' : null,
      inputLabel: isCadModel ? basename(absPath) : null,
      details: {
        process: result.process,
        analysis_engine: result.analysis_engine || null,
        analysis_source: result.analysis_source || result.analysis_basis || null,
        score,
        summary,
        check_count: checks.length,
        strict_mode: strict,
        ...(Array.isArray(result.unverified_geometry) ? { unverified_geometry: result.unverified_geometry } : {}),
        ...(slotCornerRelief ? { slot_corner_relief: slotCornerRelief } : {}),
      },
    });
    const outputWarnings = [
      ...(configDocument?.summary?.warnings || []),
      ...(summary.warnings > 0 ? [`DFM produced ${summary.warnings} warning(s).`] : []),
    ];
    const outputErrors = [];
    let outputStatus = 'pass';
    if (strict && summary.warnings > 0) {
      outputStatus = 'fail';
      outputErrors.push('--strict: warnings treated as errors');
    } else if (summary.errors > 0) {
      outputStatus = 'fail';
      outputErrors.push(`DFM reported ${summary.errors} error(s).`);
    } else if (outputWarnings.length > 0) {
      outputStatus = 'warning';
    }
    await emitOutputManifestSafe({
      command: 'dfm',
      commandArgs: rawArgs,
      repoContext,
      startedAt,
      inputPath: absPath,
      outputs: [],
      warnings: outputWarnings,
      errors: outputErrors,
      status: outputStatus,
    });
    if (emittedManifestPath && !options.json) {
      console.log(`Manifest: ${emittedManifestPath}`);
    }

    if (strict && summary.warnings > 0) {
      console.error('\n--strict: warnings treated as errors');
      process.exit(1);
    }
    if (summary.errors > 0) {
      process.exit(1);
    }
    return result;
  } catch (error) {
    const formattedMessage = error?.code ? `[${error.code}] ${error.message}` : error.message;
    await emitOutputManifestSafe({
      command: 'dfm',
      commandArgs: rawArgs,
      repoContext,
      startedAt,
      inputPath: absPath,
      outputs: [],
      warnings: configDocument?.summary?.warnings || [],
      errors: [formattedMessage],
      status: 'fail',
    });
    console.error(`\nError: ${formattedMessage}`);
    process.exit(1);
  }
}

function parseReportArgs(rawArgs = []) {
  const positional = [];
  const options = {};
  const booleanOptions = new Set(['dfm', 'fem', 'monte-carlo', 'no-tolerance']);

  for (let i = 0; i < rawArgs.length; i += 1) {
    const arg = rawArgs[i];
    if (!arg.startsWith('--')) {
      positional.push(arg);
      continue;
    }

    const withoutPrefix = arg.slice(2);
    const [key, inlineValue] = withoutPrefix.split(/=(.*)/s, 2);
    if (booleanOptions.has(key)) {
      options[key] = true;
      continue;
    }
    if (key === 'out-dir') {
      if (inlineValue !== undefined) {
        options[key] = inlineValue;
        continue;
      }
      options[key] = requireOptionValue('--out-dir', rawArgs[i + 1], 'fcad report <config> --out-dir <dir>');
      i += 1;
      continue;
    }

    options[key] = inlineValue !== undefined ? inlineValue : true;
  }

  return { positional, options };
}

async function cmdReport(rawArgs = []) {
  const repoContext = collectRepoContext(PROJECT_ROOT);
  const startedAt = nowIso();
  const { positional, options } = parseReportArgs(rawArgs);
  const configPath = positional[0];
  if (!configPath) {
    console.error('Error: config file path required');
    console.error('  fcad report configs/examples/ptu_assembly_mates.toml');
    process.exit(1);
  }

  const absPath = resolveMaybe(configPath);
  const outputDir = options['out-dir'] === true
    ? requireOptionValue('--out-dir', options['out-dir'], 'fcad report <config> --out-dir <dir>')
    : buildDefaultOutputDir(options['out-dir']);
  console.log(`Loading config: ${absPath}`);
  let configDocument = null;
  let config = null;
  try {
    configDocument = await loadConfigDocumentForCli(absPath);
    config = configDocument.config;
    const includeTolerance = options['no-tolerance'] !== true;
    const includeFem = options.fem === true;
    const includeMC = options['monte-carlo'] === true;
    const includeDfm = options.dfm === true;
    const analysisResults = {};

    if (includeTolerance && config.assembly) {
      console.log('Running tolerance analysis...');
      const tolResult = await runToleranceService({
        freecadRoot: PROJECT_ROOT,
        runScript: runWithCliStderr,
        loadConfig: loadConfigForCli,
        config,
        standard: config.standard,
        monteCarlo: includeMC ? true : undefined,
      });
      if (tolResult.success) {
        analysisResults.tolerance = tolResult;
        console.log(`  ${tolResult.pairs?.length || 0} tolerance pair(s) analyzed`);
      }
    }

    if (includeDfm) {
      console.log('Running DFM analysis...');
      const dfmResult = await runDfm({
        freecadRoot: PROJECT_ROOT,
        runScript: runWithCliStderr,
        loadConfig: loadConfigForCli,
        config,
        process: config.manufacturing?.process || 'machining',
        standard: config.standard,
      });
      if (dfmResult.success) {
        analysisResults.dfm = dfmResult;
        console.log(`  DFM score: ${dfmResult.score}/100 (${dfmResult.summary?.errors || 0} errors, ${dfmResult.summary?.warnings || 0} warnings)`);
      }
    }

    if (includeFem) {
      console.log('Running FEM analysis...');
      const femResult = await runFemService({
        freecadRoot: PROJECT_ROOT,
        runScript: runWithCliStderr,
        loadConfig: loadConfigForCli,
        configPath: absPath,
        config,
        fem: config.fem || {},
      });
      if (femResult.success) {
        analysisResults.fem = femResult;
        console.log(`  FEM complete: safety factor = ${femResult.results?.safety_factor || '?'}`);
      }
    }

    console.log('Generating PDF report...');
    const result = await generateReport({
      freecadRoot: PROJECT_ROOT,
      runScript: runWithCliStderr,
      loadConfig: loadConfigForCli,
      configPath: absPath,
      config,
      outputDir,
      includeDrawing: false,
      includeDfm,
      includeTolerance,
      includeCost: false,
      analysisResults,
    });

    if (!result.success) {
      throw new Error(result.error || 'Engineering report generation failed');
    }

    const reportManifestInput = {
      command: 'report',
      configPath: absPath,
      configSummary: configDocument.summary,
      config,
      primaryOutputPath: result.path,
      artifacts: collectReportManifestArtifacts(result, { surface: 'cli' }),
      details: {
        include_tolerance: includeTolerance,
        include_fem: includeFem,
        include_dfm: includeDfm,
        include_monte_carlo: includeMC,
      },
    };
    let manifestPath = await writeCliManifest(reportManifestInput);
    await emitOutputManifestSafe({
      command: 'report',
      commandArgs: rawArgs,
      repoContext,
      startedAt,
      inputPath: absPath,
      primaryOutputPath: result.path,
      outputDir,
      outputs: [
        createOutputEntry('report.pdf', result.path),
        ...(result.summary_json ? [createOutputEntry('report.summary-json', result.summary_json)] : []),
        ...(result.feature_catalog_json ? [createOutputEntry('report.feature-catalog', result.feature_catalog_json)] : []),
        ...(result.extracted_drawing_semantics_json ? [createOutputEntry('report.drawing-extracted-semantics', result.extracted_drawing_semantics_json)] : []),
      ],
      linkedArtifacts: {
        report_pdf: result.path,
        ...(result.summary_json ? { report_summary_json: result.summary_json } : {}),
        ...(result.feature_catalog_json ? { feature_catalog_json: result.feature_catalog_json } : {}),
        ...(result.extracted_drawing_semantics_json ? { extracted_drawing_semantics_json: result.extracted_drawing_semantics_json } : {}),
      },
      warnings: uniqueStrings([
        ...(configDocument.summary?.warnings || []),
        ...(result.report_summary?.warnings || []),
        ...(result.report_summary?.overall_status && result.report_summary.overall_status !== 'pass'
          ? [
            `Report quality status: ${result.report_summary.overall_status}.`,
            ...(result.report_summary.blocking_issues || []),
          ]
          : []),
      ]),
    });
    if (result.summary_json && result.report_summary) {
      const reportManifestArtifact = (result.report_summary.artifacts_referenced || [])
        .find((artifact) => artifact?.key === 'report_manifest');
      const reportOutputManifest = reportManifestArtifact?.path
        ? await readJsonIfExists(reportManifestArtifact.path)
        : null;
      result.report_summary.artifacts_referenced = (result.report_summary.artifacts_referenced || []).map((artifact) => (
        artifact?.key === 'report_manifest'
          ? { ...artifact, status: reportOutputManifest ? 'available' : artifact.status }
          : artifact
      ));
      if (reportOutputManifest) {
        result.report_summary.run_id = reportOutputManifest.run_id || result.report_summary.run_id || null;
        result.report_summary.git_commit = reportOutputManifest.repo?.head_sha || result.report_summary.git_commit || null;
        result.report_summary.git_branch = reportOutputManifest.repo?.branch || result.report_summary.git_branch || null;
      }
      result.report_summary.missing_optional_artifacts = (result.report_summary.missing_optional_artifacts || [])
        .filter((artifactKey) => !(artifactKey === 'report_manifest' && reportOutputManifest));
      await writeJsonFile(result.summary_json, result.report_summary);
      manifestPath = await writeCliManifest(reportManifestInput);
    }
    console.log(`\n=== Engineering Report Generated ===`);
    console.log(`  PDF: ${result.path} (${result.size_bytes} bytes)`);
    if (result.summary_json) {
      console.log(`  Summary JSON: ${result.summary_json}`);
    }
    console.log(`  Manifest: ${manifestPath}`);
    return result;
  } catch (error) {
    const expectedOutputs = buildExpectedReportOutputs({
      ...(config || {}),
      ...(outputDir ? { _report_output_dir: outputDir } : {}),
    });
    await emitOutputManifestSafe({
      command: 'report',
      commandArgs: rawArgs,
      repoContext,
      startedAt,
      inputPath: absPath,
      outputDir,
      outputs: expectedOutputs,
      linkedArtifacts: {
        report_pdf: expectedOutputs[0]?.path || null,
        report_summary_json: expectedOutputs[1]?.path || null,
      },
      warnings: configDocument?.summary?.warnings || [],
      errors: [error.message],
      status: 'fail',
    });
    console.error(`\nError: ${error.message}`);
    process.exit(1);
  }
}

async function cmdRetrofitCheck(rawArgs = []) {
  const { positional, options } = parseCliArgs(rawArgs);
  rejectUnsupportedOptions('retrofit-check', options, ['out', 'export-adapter']);
  const usage = 'fcad retrofit-check <case.json> --out <report.json> [--export-adapter <candidate-id>]';
  if (positional.length !== 1) throw new Error(usage);

  const casePath = resolveMaybe(positional[0]);
  const reportPath = resolveMaybe(requireOptionValue('--out', options.out, usage));
  if (extname(casePath ?? '').toLowerCase() !== '.json' || extname(reportPath ?? '').toLowerCase() !== '.json') {
    throw new Error('retrofit-check requires .json input and output paths');
  }
  requireExistingInputFile('retrofit case', casePath);
  const candidateId = options['export-adapter'] === undefined
    ? undefined
    : requireOptionValue('--export-adapter', options['export-adapter'], usage);
  await writeRetrofitReport(casePath, reportPath, runWithCliStderr, candidateId);
  console.log(reportPath);
}

async function cmdInspect(rawArgs = []) {
  const repoContext = collectRepoContext(PROJECT_ROOT);
  const startedAt = nowIso();
  const { positional, options } = parseCliArgs(rawArgs);
  const filePath = positional[0];
  if (!filePath) {
    console.error('Error: model file path required');
    process.exit(1);
  }

  const absPath = resolveMaybe(filePath);
  const manifestPath = resolveManifestOutputPath(options);
  console.log(`Inspecting: ${absPath}`);

  try {
    const result = await inspectModel({
      runScript: (script, input, opts = {}) => runScript(script, input, {
        ...opts,
        onStderr: (text) => process.stderr.write(text),
      }),
      filePath: absPath,
    });

    if (!result.success) {
      throw new Error(result.error || 'Model inspection failed');
    }

    console.log('\nModel metadata:');
    const m = result.model;
    console.log(`  Format: ${result.format}`);
    if (m.volume !== undefined) console.log(`  Volume: ${m.volume} mm³`);
    if (m.area !== undefined) console.log(`  Area: ${m.area} mm²`);
    if (m.faces !== undefined) console.log(`  Faces: ${m.faces}, Edges: ${m.edges}, Vertices: ${m.vertices}`);
    if (m.bounding_box) {
      const bb = m.bounding_box;
      console.log(`  Bounding box: ${JSON.stringify(bb.min)} → ${JSON.stringify(bb.max)}`);
    }

    const emittedManifestPath = await writeStdoutCommandManifest({
      manifestPath,
      command: 'inspect',
      inputPath: absPath,
      inputType: 'model.input',
      inputLabel: 'Inspected model input',
      details: {
        format: result.format || null,
        model: {
          volume: m.volume ?? null,
          area: m.area ?? null,
          faces: m.faces ?? null,
          edges: m.edges ?? null,
          vertices: m.vertices ?? null,
          bounding_box: m.bounding_box ?? null,
        },
      },
    });
    await emitOutputManifestSafe({
      command: 'inspect',
      commandArgs: rawArgs,
      repoContext,
      startedAt,
      inputPath: absPath,
      outputs: [],
      warnings: [],
      status: 'pass',
    });
    if (emittedManifestPath) {
      console.log(`  Manifest: ${emittedManifestPath}`);
    }
    return result;
  } catch (error) {
    await emitOutputManifestSafe({
      command: 'inspect',
      commandArgs: rawArgs,
      repoContext,
      startedAt,
      inputPath: absPath,
      outputs: [],
      errors: [error.message],
      status: 'fail',
    });
    console.error(`\nError: ${error.message}`);
    process.exit(1);
  }
}

function isDirectCliEntrypoint() {
  if (!process.argv[1]) return false;
  const modulePath = fileURLToPath(import.meta.url);
  const argvPath = resolve(process.argv[1]);
  if (modulePath === argvPath) return true;
  try {
    return realpathSync(modulePath) === realpathSync(argvPath);
  } catch {
    return false;
  }
}

if (isDirectCliEntrypoint()) {
  main().catch((err) => {
    if (err instanceof ArtifactSchemaValidationError) {
      console.error(`Error: ${err.message}`);
      process.exit(1);
    }
    console.error(`Fatal: ${err.message}`);
    process.exit(1);
  });
}
