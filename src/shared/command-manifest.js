const HELP_SECTION_ORDER = Object.freeze([
  Object.freeze({ key: 'diagnostics', title: 'Diagnostics' }),
  Object.freeze({ key: 'freecad-backed', title: 'FreeCAD-backed commands' }),
  Object.freeze({ key: 'plain-python-node', title: 'Plain-Python / non-FreeCAD commands' }),
  Object.freeze({ key: 'mixed-conditional', title: 'Mixed / conditional commands' }),
]);

const RAW_COMMAND_MANIFEST = Object.freeze([
  Object.freeze({
    name: 'check-runtime',
    helpSection: 'diagnostics',
    helpEntries: Object.freeze([
      Object.freeze({
        usage: 'fcad check-runtime [--json] [--redact-paths] [--fingerprint-out <runtime_fingerprint.json>]',
        summary: 'Show searched paths, selected runtime, detected versions, command coverage, remediation, and optional reproducibility context',
      }),
    ]),
    runtime: Object.freeze({
      classification: 'diagnostics',
      requiresFreecadRuntime: false,
      note: 'Reports runtime discovery, selected executables, and command coverage without launching FreeCAD workflows. The optional runtime fingerprint records local reproducibility context only, not inspection evidence or production readiness proof.',
    }),
  }),
  Object.freeze({
    name: 'create',
    helpSection: 'freecad-backed',
    helpEntries: Object.freeze([
      Object.freeze({
        usage: 'fcad create <config.toml|json> [--strict-quality]',
        summary: 'Generate parametric model output plus additive create-quality JSON',
      }),
    ]),
    runtime: Object.freeze({
      classification: 'freecad-backed',
      requiresFreecadRuntime: true,
      note: null,
    }),
    surfaces: Object.freeze({
      jobExecutor: true,
      localApi: true,
      studio: true,
      studioSubmission: 'config',
    }),
  }),
  Object.freeze({
    name: 'draw',
    helpSection: 'freecad-backed',
    helpEntries: Object.freeze([
      Object.freeze({
        usage: 'fcad draw <config.toml|json> [--bom] [--strict-quality] [--fail-under <number>]',
        summary: 'Generate TechDraw SVG output plus additive drawing QA sidecars',
      }),
    ]),
    runtime: Object.freeze({
      classification: 'freecad-backed',
      requiresFreecadRuntime: true,
      note: null,
    }),
    surfaces: Object.freeze({
      jobExecutor: true,
      localApi: true,
      studio: true,
      studioSubmission: 'config',
    }),
  }),
  Object.freeze({
    name: 'inspect',
    helpSection: 'freecad-backed',
    helpEntries: Object.freeze([
      Object.freeze({
        usage: 'fcad inspect <model.step|fcstd> [--manifest-out <path>]',
        summary: 'Inspect model metadata',
      }),
    ]),
    runtime: Object.freeze({
      classification: 'freecad-backed',
      requiresFreecadRuntime: true,
      note: null,
    }),
    surfaces: Object.freeze({
      jobExecutor: true,
      localApi: true,
      studio: true,
      studioSubmission: 'artifact',
    }),
  }),
  Object.freeze({
    name: 'retrofit-check',
    helpSection: 'freecad-backed',
    helpEntries: Object.freeze([
      Object.freeze({
        usage: 'fcad retrofit-check <case.json> --out <report.json> [--export-adapter <candidate-id>]',
        summary: 'Experimental STEP retrofit fit check for specified mounting placements',
      }),
    ]),
    runtime: Object.freeze({
      classification: 'freecad-backed',
      requiresFreecadRuntime: true,
      note: 'Local geometric review for single-solid STEP files and a specified flat adapter.',
    }),
  }),
  Object.freeze({
    name: 'fem',
    helpSection: 'freecad-backed',
    helpEntries: Object.freeze([
      Object.freeze({
        usage: 'fcad fem <config.toml|json> [--manifest-out <path>]',
        summary: 'Run FEM structural analysis',
      }),
    ]),
    runtime: Object.freeze({
      classification: 'freecad-backed',
      requiresFreecadRuntime: true,
      note: null,
    }),
  }),
  Object.freeze({
    name: 'tolerance',
    helpSection: 'freecad-backed',
    helpEntries: Object.freeze([
      Object.freeze({
        usage: 'fcad tolerance <config.toml> [--manifest-out <path>]',
        summary: 'Tolerance analysis for assembly configs',
      }),
    ]),
    runtime: Object.freeze({
      classification: 'freecad-backed',
      requiresFreecadRuntime: true,
      note: null,
    }),
  }),
  Object.freeze({
    name: 'report',
    helpSection: 'freecad-backed',
    helpEntries: Object.freeze([
      Object.freeze({
        usage: 'fcad report <config.toml>',
        summary: 'Generate engineering PDF report',
      }),
    ]),
    runtime: Object.freeze({
      classification: 'freecad-backed',
      requiresFreecadRuntime: true,
      note: null,
    }),
    surfaces: Object.freeze({
      jobExecutor: true,
      localApi: true,
      studio: true,
      studioSubmission: 'config-or-artifact',
    }),
  }),
  Object.freeze({
    name: 'dfm',
    helpSection: 'plain-python-node',
    helpEntries: Object.freeze([
      Object.freeze({
        usage: 'fcad dfm <config.toml|json> [--manifest-out <path>]',
        summary: 'Run DFM manufacturability analysis from config',
      }),
      Object.freeze({
        usage: 'fcad dfm <model.step|stp|fcstd> [--process <name>] [--access-axis <x,y,z>] [--manifest-out <path>]',
        summary: 'Run standalone 3D B-Rep DFM analysis directly on a STEP or FCStd solid',
      }),
    ]),
    runtime: Object.freeze({
      classification: 'plain-python-node',
      requiresFreecadRuntime: false,
      note: 'Config-only mode runs in plain Python; STEP/FCStd inputs run 3D B-Rep DFM via FreeCAD when available and fail closed if the runtime or geometry is invalid.',
    }),
  }),
  Object.freeze({
    name: 'review',
    helpSection: 'plain-python-node',
    helpEntries: Object.freeze([
      Object.freeze({ usage: 'fcad review <config.toml|json>', summary: null }),
    ]),
    runtime: Object.freeze({
      classification: 'plain-python-node',
      requiresFreecadRuntime: false,
      note: null,
    }),
  }),
  Object.freeze({
    name: 'process-plan',
    helpSection: 'plain-python-node',
    helpEntries: Object.freeze([
      Object.freeze({
        usage: 'fcad process-plan <config.toml|json> [--review-pack <review_pack.json>]',
        summary: null,
      }),
    ]),
    runtime: Object.freeze({
      classification: 'plain-python-node',
      requiresFreecadRuntime: false,
      note: null,
    }),
  }),
  Object.freeze({
    name: 'line-plan',
    helpSection: 'plain-python-node',
    helpEntries: Object.freeze([
      Object.freeze({ usage: 'fcad line-plan <config.toml|json>', summary: null }),
    ]),
    runtime: Object.freeze({
      classification: 'plain-python-node',
      requiresFreecadRuntime: false,
      note: null,
    }),
  }),
  Object.freeze({
    name: 'quality-risk',
    helpSection: 'plain-python-node',
    helpEntries: Object.freeze([
      Object.freeze({
        usage: 'fcad quality-risk <config.toml|json> [--review-pack <review_pack.json>]',
        summary: null,
      }),
    ]),
    runtime: Object.freeze({
      classification: 'plain-python-node',
      requiresFreecadRuntime: false,
      note: null,
    }),
  }),
  Object.freeze({
    name: 'investment-review',
    helpSection: 'plain-python-node',
    helpEntries: Object.freeze([
      Object.freeze({ usage: 'fcad investment-review <config.toml|json>', summary: null }),
    ]),
    runtime: Object.freeze({
      classification: 'plain-python-node',
      requiresFreecadRuntime: false,
      note: null,
    }),
  }),
  Object.freeze({
    name: 'readiness-pack',
    helpSection: 'plain-python-node',
    helpEntries: Object.freeze([
      Object.freeze({
        usage: 'fcad readiness-pack --review-pack <review_pack.json> [--out <readiness_report.json>] [--process-plan <process_plan.json>] [--quality-risk <quality_risk.json>]',
        summary: null,
      }),
      Object.freeze({
        usage: 'fcad readiness-pack --review-pack <review_pack.json> --proof-lineage [--out <readiness_report.json>]',
        summary: 'Opt-in proof mode preserves the exact review-pack parent digest and authoritative config identity',
      }),
    ]),
    runtime: Object.freeze({
      classification: 'plain-python-node',
      requiresFreecadRuntime: false,
      note: null,
    }),
    surfaces: Object.freeze({
      jobExecutor: true,
      localApi: true,
      studio: true,
      studioSubmission: 'artifact',
    }),
  }),
  Object.freeze({
    name: 'readiness-report',
    helpSection: 'plain-python-node',
    helpEntries: Object.freeze([
      Object.freeze({
        usage: 'fcad readiness-report --review-pack <review_pack.json> [--out <readiness_report.json>] [--process-plan <process_plan.json>] [--quality-risk <quality_risk.json>]',
        summary: null,
      }),
      Object.freeze({
        usage: 'fcad readiness-report <config.toml|json> [--out <readiness_report.json>]',
        summary: 'legacy compatibility / non-canonical',
      }),
      Object.freeze({
        usage: 'fcad readiness-report --review-pack <review_pack.json> --proof-lineage [--out <readiness_report.json>]',
        summary: 'Proof mode is available only for canonical review-pack-backed readiness',
      }),
    ]),
    runtime: Object.freeze({
      classification: 'plain-python-node',
      requiresFreecadRuntime: false,
      note: null,
    }),
  }),
  Object.freeze({
    name: 'pack',
    helpSection: 'plain-python-node',
    helpEntries: Object.freeze([
      Object.freeze({
        usage: 'fcad pack --readiness <readiness_report.json> [--docs-manifest <standard_docs_manifest.json>] --out <release_bundle.zip> [--generated-at <iso8601>]',
        summary: null,
      }),
      Object.freeze({
        usage: 'fcad pack --readiness <readiness_report.json> [--docs-manifest <standard_docs_manifest.json>] --proof-lineage --out <release_bundle.zip> [--generated-at <iso8601>]',
        summary: 'Opt-in proof mode requires proof readiness lineage and publishes the release outputs atomically',
      }),
    ]),
    runtime: Object.freeze({
      classification: 'plain-python-node',
      requiresFreecadRuntime: false,
      note: null,
    }),
    surfaces: Object.freeze({
      jobExecutor: true,
      localApi: true,
      studio: true,
      studioSubmission: 'artifact',
    }),
  }),
  Object.freeze({
    name: 'closeout-package',
    helpSection: 'plain-python-node',
    helpEntries: Object.freeze([
      Object.freeze({
        usage: 'fcad closeout-package <canonical-package-slug> --mode software-demo [--out-dir <dir>] [--strict-boundary]',
        summary: 'Generate local software/demo closeout, portfolio, and interview packs from checked-in canonical package artifacts',
      }),
    ]),
    runtime: Object.freeze({
      classification: 'plain-python-node',
      requiresFreecadRuntime: false,
      note: 'Reads checked-in docs/examples canonical package artifacts and writes ignored local output packs only.',
    }),
  }),
  Object.freeze({
    name: 'evidence-graph',
    helpSection: 'plain-python-node',
    helpEntries: Object.freeze([
      Object.freeze({
        usage: 'fcad evidence-graph --package <slug> --review-pack <review_pack.json> --readiness <readiness_report.json> --out <evidence_graph.json>',
        summary: 'Build a non-mutating evidence graph artifact from existing review and readiness JSON',
      }),
    ]),
    runtime: Object.freeze({
      classification: 'plain-python-node',
      requiresFreecadRuntime: false,
      note: 'Reads existing review-pack and readiness-report JSON, writes only the explicit graph output, and never attaches evidence, regenerates readiness, or mutates canonical package files.',
    }),
    surfaces: Object.freeze({
      jobExecutor: true,
      localApi: true,
      studio: true,
      studioSubmission: 'direct-path',
    }),
  }),
  Object.freeze({
    name: 'evidence-readiness-audit',
    helpSection: 'plain-python-node',
    helpEntries: Object.freeze([
      Object.freeze({
        usage: 'fcad evidence-readiness-audit [--out-dir <dir>] [--package <canonical-package-slug>] [--generated-at <iso8601>] [--clean]',
        summary: 'Summarize canonical package readiness, evidence boundaries, runtime context, release overclaim risk, and next safe commands',
      }),
    ]),
    runtime: Object.freeze({
      classification: 'plain-python-node',
      requiresFreecadRuntime: false,
      note: 'Reads checked-in canonical package artifacts and writes ignored local audit outputs only; it does not attach evidence, regenerate readiness, or publish releases.',
    }),
    surfaces: Object.freeze({
      jobExecutor: true,
      localApi: true,
      studio: true,
      studioSubmission: 'local-only',
    }),
  }),
  Object.freeze({
    name: 'evidence-artifacts-materialize',
    helpSection: 'plain-python-node',
    helpEntries: Object.freeze([
      Object.freeze({
        usage: 'fcad evidence-artifacts-materialize [--package <canonical-package-slug>] [--generated-at <iso8601>] [--dry-run] [--force]',
        summary: 'Materialize generated/control evidence graph, runtime fingerprint, and QIF-lite package artifacts',
      }),
    ]),
    runtime: Object.freeze({
      classification: 'plain-python-node',
      requiresFreecadRuntime: false,
      note: 'Writes generated/control PR #170 evidence artifacts into checked-in canonical package directories; it does not attach inspection evidence or regenerate readiness.',
    }),
  }),
  Object.freeze({
    name: 'maintainer-decision-journal',
    helpSection: 'plain-python-node',
    helpEntries: Object.freeze([
      Object.freeze({
        usage: 'fcad maintainer-decision-journal [--audit <evidence_readiness_audit.json>] [--decision hold|proceed|exception_requested|exception_approved] [--out-dir <dir>] [--reason <text>] [--clean]',
        summary: 'Record a local maintainer decision journal entry and fail closed on release-overclaiming proceed decisions',
      }),
    ]),
    runtime: Object.freeze({
      classification: 'plain-python-node',
      requiresFreecadRuntime: false,
      note: 'Writes ignored local decision journal outputs only; it does not attach evidence, regenerate readiness, approve a release by itself, or publish artifacts.',
    }),
  }),
  Object.freeze({
    name: 'inspection-evidence-intake',
    helpSection: 'plain-python-node',
    helpEntries: Object.freeze([
      Object.freeze({
        usage: 'fcad inspection-evidence-intake [--package <canonical-package-slug>] [--out <report.json>] [--include-github]',
        summary: 'Discover and classify genuine inspection evidence candidates without requesting human-entered measurements',
      }),
    ]),
    runtime: Object.freeze({
      classification: 'plain-python-node',
      requiresFreecadRuntime: false,
      note: 'Emits a machine-readable discovery/intake report; generated artifacts, fixtures, templates, and guides are rejected as final inspection evidence.',
    }),
    surfaces: Object.freeze({
      jobExecutor: true,
      localApi: true,
      studio: true,
      studioSubmission: 'local-only',
    }),
  }),
  Object.freeze({
    name: 'inspection-evidence-quarantine',
    helpSection: 'plain-python-node',
    helpEntries: Object.freeze([
      Object.freeze({
        usage: 'fcad inspection-evidence-quarantine --candidate <source> --envelope <envelope.json> --package <slug> --revision <revision> --actor <identity-ref>',
        summary: 'Receive a candidate into content-addressed local quarantine without creating canonical evidence',
      }),
    ]),
    runtime: Object.freeze({
      classification: 'plain-python-node',
      requiresFreecadRuntime: false,
      note: 'Writes only under ignored local/inspection-evidence-quarantine; generated, synthetic, and unsupported candidates are rejected without attachment.',
    }),
  }),
  Object.freeze({
    name: 'inspection-evidence-validate',
    helpSection: 'plain-python-node',
    helpEntries: Object.freeze([
      Object.freeze({
        usage: 'fcad inspection-evidence-validate --record <onboarding-record.json> --actor <identity-ref>',
        summary: 'Run structural and semantic validation on an unchanged quarantined candidate',
      }),
    ]),
    runtime: Object.freeze({
      classification: 'plain-python-node',
      requiresFreecadRuntime: false,
      note: 'Advances a valid local record only to awaiting_authorization; it never authorizes, attaches, or regenerates readiness.',
    }),
  }),
  Object.freeze({
    name: 'inspection-evidence-authorize',
    helpSection: 'plain-python-node',
    helpEntries: Object.freeze([
      Object.freeze({
        usage: 'fcad inspection-evidence-authorize --record <onboarding-record.json> --authorization <authorization.json> --actor <identity-ref>',
        summary: 'Verify explicit human authorization bound to exact package, revision, envelope, candidate, and ledger hashes',
      }),
    ]),
    runtime: Object.freeze({
      classification: 'plain-python-node',
      requiresFreecadRuntime: false,
      note: 'Authorization is a separate control operation and does not attach evidence or regenerate readiness.',
    }),
  }),
  Object.freeze({
    name: 'inspection-evidence-attach',
    helpSection: 'plain-python-node',
    helpEntries: Object.freeze([
      Object.freeze({
        usage: 'fcad inspection-evidence-attach --record <onboarding-record.json> --actor <identity-ref>',
        summary: 'Create an idempotent canonical envelope, authorization copy, and immutable attachment record',
      }),
    ]),
    runtime: Object.freeze({
      classification: 'plain-python-node',
      requiresFreecadRuntime: false,
      note: 'Mutates only the selected package inspection attachment files after all gates pass; canonical readiness is intentionally unchanged.',
    }),
  }),
  Object.freeze({
    name: 'inspection-evidence-regenerate-readiness',
    helpSection: 'plain-python-node',
    helpEntries: Object.freeze([
      Object.freeze({
        usage: 'fcad inspection-evidence-regenerate-readiness --attachment-record <record.json> --authorization <readiness-authorization.json> --review-pack <review_pack.json> --out <readiness_report.json>',
        summary: 'Regenerate readiness only after separate authorization verifies an immutable attachment and attachment-bound review pack',
      }),
    ]),
    runtime: Object.freeze({
      classification: 'plain-python-node',
      requiresFreecadRuntime: false,
      note: 'This is the only public readiness path allowed to consume an inspection-evidence claim; it requires a separate checksum-bound authorization.',
    }),
  }),
  Object.freeze({
    name: 'inspection-evidence-promotion-dry-run',
    helpSection: 'plain-python-node',
    helpEntries: Object.freeze([
      Object.freeze({
        usage: 'fcad inspection-evidence-promotion-dry-run --intake-report <report.json> [--out <promotion_dry_run_manifest.json>]',
        summary: 'Plan the future evidence promotion command chain without mutating canonical package artifacts',
      }),
    ]),
    runtime: Object.freeze({
      classification: 'plain-python-node',
      requiresFreecadRuntime: false,
      note: 'Consumes an intake report and writes a deterministic dry-run manifest with commands, expected outputs, blockers, mutation boundaries, and rollback guidance.',
    }),
    surfaces: Object.freeze({
      jobExecutor: true,
      localApi: true,
      studio: true,
      studioSubmission: 'artifact',
    }),
  }),
  Object.freeze({
    name: 'stage5b-evidence-audit',
    helpSection: 'plain-python-node',
    helpEntries: Object.freeze([
      Object.freeze({
        usage: 'fcad stage5b-evidence-audit --out-dir <dir> [--include-github]',
        summary: 'Run Stage 5B intake plus promotion dry-run and write a consolidated non-mutating audit bundle',
      }),
    ]),
    runtime: Object.freeze({
      classification: 'plain-python-node',
      requiresFreecadRuntime: false,
      note: 'Writes intake_report.json, promotion_dry_run_manifest.json, stage5b_audit_manifest.json, and a markdown summary without mutating canonical package artifacts.',
    }),
    surfaces: Object.freeze({
      jobExecutor: true,
      localApi: true,
      studio: true,
      studioSubmission: 'local-only',
    }),
  }),
  Object.freeze({
    name: 'stage5b-evidence-source-kit',
    helpSection: 'plain-python-node',
    helpEntries: Object.freeze([
      Object.freeze({
        usage: 'fcad stage5b-evidence-source-kit [--package <canonical-package-slug>] [--out <report.json>]',
        summary: 'Create ignored package-scoped local inbox checklists and JSON/CSV source templates for real evidence acquisition',
      }),
    ]),
    runtime: Object.freeze({
      classification: 'plain-python-node',
      requiresFreecadRuntime: false,
      note: 'Writes ignored local acquisition/preflight materials only; it never attaches evidence, regenerates readiness, or marks packages ready.',
    }),
  }),
  Object.freeze({
    name: 'stage5b-evidence-source-preflight',
    helpSection: 'plain-python-node',
    helpEntries: Object.freeze([
      Object.freeze({
        usage: 'fcad stage5b-evidence-source-preflight [--package <canonical-package-slug>] [--source <raw-source.json|csv|tsv>] [--out <report.json>]',
        summary: 'Validate a local raw source candidate before later Stage 5B review without attaching evidence',
      }),
    ]),
    runtime: Object.freeze({
      classification: 'plain-python-node',
      requiresFreecadRuntime: false,
      note: 'Classifies local source acquisition state as ready_for_stage5b_review, needs_more_source_detail, or unsafe_or_not_evidence while keeping canonical readiness held.',
    }),
  }),
  Object.freeze({
    name: 'stage5b-evidence-review-dry-run',
    helpSection: 'plain-python-node',
    helpEntries: Object.freeze([
      Object.freeze({
        usage: 'fcad stage5b-evidence-review-dry-run --package <canonical-package-slug> [--source <raw-source.json|csv|tsv>] --out-dir <ignored-dir> [--fixture]',
        summary: 'Orchestrate source preflight, review-scoped candidate preparation, gate, audit planning, and readiness-held reporting without attaching evidence',
      }),
    ]),
    runtime: Object.freeze({
      classification: 'plain-python-node',
      requiresFreecadRuntime: false,
      note: 'Writes ignored local review/control artifacts only; it never attaches evidence, promotes evidence, regenerates readiness, or marks packages ready.',
    }),
  }),
  Object.freeze({
    name: 'stage5b-evidence-attachment-controller',
    helpSection: 'plain-python-node',
    helpEntries: Object.freeze([
      Object.freeze({
        usage: 'fcad stage5b-evidence-attachment-controller --review-manifest <manifest.json> --authorization-record <path-or-url> --out-dir <ignored-dir> [--dry-run]',
        summary: 'Verify Stage 5B review and authorization prerequisites for a later explicit attachment without attaching evidence',
      }),
    ]),
    runtime: Object.freeze({
      classification: 'plain-python-node',
      requiresFreecadRuntime: false,
      note: 'Writes one ignored control manifest with pass/hold gates, blockers, evidence boundaries, and readiness-held truth; it never attaches evidence or regenerates readiness.',
    }),
  }),
  Object.freeze({
    name: 'stage5b-evidence-pipeline-doctor',
    helpSection: 'plain-python-node',
    helpEntries: Object.freeze([
      Object.freeze({
        usage: 'fcad stage5b-evidence-pipeline-doctor [--package <canonical-package-slug>] [--out-dir <ignored-dir>] [--inbox-subdir <name>]',
        summary: 'Run the fixture-only Stage 5B evidence pipeline doctor and write one readiness-held manifest',
      }),
    ]),
    runtime: Object.freeze({
      classification: 'plain-python-node',
      requiresFreecadRuntime: false,
      note: 'Runs source-kit, source-preflight, surrogate validation, review dry-run fixture mode, attachment-controller fail-closed dry-run mode, and drift/readiness guards without attaching evidence or regenerating readiness.',
    }),
  }),
  Object.freeze({
    name: 'stage5b-surrogate-inspection-validation',
    helpSection: 'plain-python-node',
    helpEntries: Object.freeze([
      Object.freeze({
        usage: 'fcad stage5b-surrogate-inspection-validation --out-dir <dir> [--package <canonical-package-slug>]',
        summary: 'Write a synthetic surrogate non-evidence validation bundle for Stage 5B automation readiness',
      }),
    ]),
    runtime: Object.freeze({
      classification: 'plain-python-node',
      requiresFreecadRuntime: false,
      note: 'Generates labeled surrogate/non-evidence records from repo-local specs only, validates parser/redaction/mapping/gate/audit behavior, and keeps canonical readiness held.',
    }),
  }),
  Object.freeze({
    name: 'stabilization-review',
    helpSection: 'plain-python-node',
    helpEntries: Object.freeze([
      Object.freeze({
        usage: 'fcad stabilization-review <config.toml|json> --runtime <runtime.json>',
        summary: null,
      }),
      Object.freeze({
        usage: 'fcad stabilization-review <baseline_readiness_report.json> <candidate_readiness_report.json>',
        summary: null,
      }),
    ]),
    runtime: Object.freeze({
      classification: 'plain-python-node',
      requiresFreecadRuntime: false,
      note: null,
    }),
    surfaces: Object.freeze({
      jobExecutor: true,
      localApi: true,
      studio: true,
      studioSubmission: 'artifact-pair',
    }),
  }),
  Object.freeze({
    name: 'inspection-plan',
    helpSection: 'plain-python-node',
    helpEntries: Object.freeze([
      Object.freeze({
        usage: 'fcad inspection-plan --review-pack <review_pack.json> [--revision-impact <revision_impact_report.json>] [--readiness <readiness_report.json>] [--config <config.toml|json>] [--requirements <inspection_requirements.json>] --scope <full|delta> --out <inspection_plan.json> [--checksheet-out <inspection_checksheet.csv>] [--request-out <supplier_inspection_request.md>] [--result-template-out <inspection_result_template.csv>] [--generated-at <iso8601>]',
        summary: 'Build one canonical inspection plan and optional blank supplier/lab documents without creating inspection evidence',
      }),
      Object.freeze({
        usage: 'fcad inspection-plan --review-pack <review_pack.json> --config <config.toml|json> --scope <full|delta> --proof-lineage --out <inspection_plan.json>',
        summary: 'Opt-in proof mode requires explicit authoritative lineage across every supplied parent',
      }),
    ]),
    runtime: Object.freeze({
      classification: 'plain-python-node',
      requiresFreecadRuntime: false,
      note: 'Generated control material only; human release and quarantine-first onboarding remain required.',
    }),
    surfaces: Object.freeze({
      jobExecutor: true,
      localApi: true,
      studio: true,
      studioSubmission: 'artifact',
    }),
  }),
  Object.freeze({
    name: 'export-inspection-requirements',
    helpSection: 'plain-python-node',
    helpEntries: Object.freeze([
      Object.freeze({
        usage: 'fcad export-inspection-requirements --config <config.toml|json> --drawing-intent <intent.json> --feature-catalog <features.json> --traceability <traceability.json> --samples <S1,S2,...> --out-dir <dir> [--svg <drawing.svg>] [--manifest <drawing_manifest.json>]',
        summary: 'Export purchaser limits and their drawing references for supplier inspection',
      }),
    ]),
    runtime: Object.freeze({ classification: 'plain-python-node', requiresFreecadRuntime: false, note: 'Consumes artifacts from an existing drawing run.' }),
  }),
  Object.freeze({
    name: 'annotate-inspection-svg',
    helpSection: 'plain-python-node',
    helpEntries: Object.freeze([
      Object.freeze({
        usage: 'fcad annotate-inspection-svg --svg <drawing.svg> --bridge <traceability_bridge.json> --review <review.json> --out <annotated.svg> [--highlight-pass]',
        summary: 'Display per-sample inspection results on a copy of their verified drawing sheet',
      }),
    ]),
    runtime: Object.freeze({ classification: 'plain-python-node', requiresFreecadRuntime: false, note: 'Consumes the saved drawing and a completed offline inspection review.' }),
  }),
  Object.freeze({
    name: 'manufacturing-action-dataset',
    helpSection: 'plain-python-node',
    helpEntries: Object.freeze([
      Object.freeze({
        usage: 'fcad manufacturing-action-dataset --config <authoritative-config> --review-pack <proof-review-pack> --inspection-plan <proof-inspection-plan> --robot-config <robot-config> --task-plan <task-plan.json> --proof-lineage --generated-at <iso8601> --out-dir <directory>',
        summary: 'Build a proof-lineage-bound offline synthetic manufacturing robotics dataset for human review',
      }),
    ]),
    runtime: Object.freeze({
      classification: 'plain-python-node',
      requiresFreecadRuntime: false,
      note: 'Artifact-driven synthetic data generation only; it does not run FreeCAD, control a robot, attach evidence, regenerate readiness, or authorize release.',
    }),
  }),
  Object.freeze({
    name: 'inspection-plan-release-record',
    helpSection: 'plain-python-node',
    helpEntries: Object.freeze([
      Object.freeze({
        usage: 'fcad inspection-plan-release-record --inspection-plan <inspection_plan.json> --authorization <human_release_authorization.json> --out <inspection_plan_release_record.json>',
        summary: 'Validate a human release-for-execution decision and bind the exact inspection plan and distributed files',
      }),
    ]),
    runtime: Object.freeze({
      classification: 'plain-python-node',
      requiresFreecadRuntime: false,
      note: 'Creates a checksum-bound inspection-execution control record only; it is not product release, evidence, attachment, or readiness approval.',
    }),
  }),
  Object.freeze({
    name: 'inspection-result-normalize',
    helpSection: 'plain-python-node',
    helpEntries: Object.freeze([
      Object.freeze({
        usage: 'fcad inspection-result-normalize --inspection-plan <inspection_plan.json> --plan-release-record <inspection_plan_release_record.json> --source <completed_result.csv> --submission-metadata <metadata.json> --adapter plan-result-csv-v1 --out <inspection_result_normalization.json> [--summary-out <inspection_result_normalization.md>] [--generated-at <iso8601>]',
        summary: 'Normalize a completed native CSV against its exact released plan as an untrusted quarantine-review candidate',
      }),
    ]),
    runtime: Object.freeze({
      classification: 'plain-python-node',
      requiresFreecadRuntime: false,
      note: 'CLI-only v1. It does not create, authorize, quarantine, attach, or supersede inspection evidence and does not regenerate readiness.',
    }),
  }),
  Object.freeze({
    name: 'generate-standard-docs',
    helpSection: 'plain-python-node',
    helpEntries: Object.freeze([
      Object.freeze({
        usage: 'fcad generate-standard-docs <config.toml|json> --readiness-report <readiness_report.json> [--out-dir <dir>]',
        summary: null,
      }),
      Object.freeze({
        usage: 'fcad generate-standard-docs <config.toml|json> --readiness-report <readiness_report.json> --proof-lineage [--generated-at <iso8601>] [--out-dir <dir>]',
        summary: 'Opt-in proof mode binds deterministic standard docs to the exact config and readiness snapshots',
      }),
    ]),
    runtime: Object.freeze({
      classification: 'plain-python-node',
      requiresFreecadRuntime: false,
      note: null,
    }),
    surfaces: Object.freeze({
      jobExecutor: true,
      localApi: true,
      studio: true,
      studioSubmission: 'artifact',
    }),
  }),
  Object.freeze({
    name: 'ingest',
    helpSection: 'plain-python-node',
    helpEntries: Object.freeze([
      Object.freeze({
        usage: 'fcad ingest --model <file> [--bom bom.csv] [--inspection insp.csv] [--quality ncr.csv] --out <context.json>',
        summary: null,
      }),
    ]),
    runtime: Object.freeze({
      classification: 'plain-python-node',
      requiresFreecadRuntime: false,
      note: null,
    }),
  }),
  Object.freeze({
    name: 'quality-link',
    helpSection: 'plain-python-node',
    helpEntries: Object.freeze([
      Object.freeze({ usage: 'fcad quality-link --context <context.json> --geometry <geometry.json>', summary: null }),
    ]),
    runtime: Object.freeze({
      classification: 'plain-python-node',
      requiresFreecadRuntime: false,
      note: null,
    }),
  }),
  Object.freeze({
    name: 'review-pack',
    helpSection: 'plain-python-node',
    helpEntries: Object.freeze([
      Object.freeze({ usage: 'fcad review-pack --context <context.json> --geometry <geometry.json>', summary: null }),
    ]),
    runtime: Object.freeze({
      classification: 'plain-python-node',
      requiresFreecadRuntime: false,
      note: null,
    }),
  }),
  Object.freeze({
    name: 'review-context',
    helpSection: 'plain-python-node',
    helpEntries: Object.freeze([
      Object.freeze({
        usage: 'fcad review-context --model <file> [--bom bom.csv] [--inspection insp.csv] [--quality ncr.csv] [--create-quality create_quality.json] [--drawing-quality drawing_quality.json] [--drawing-qa drawing_qa.json] [--drawing-intent drawing_intent.json] [--feature-catalog feature_catalog.json] [--dfm-report dfm_report.json] [--inspection-evidence inspection_evidence.json --attachment-authorization authorization_record.json --evidence-attachment-record attachment_record.json] --out <review_pack.json> [--compare-to baseline_review_pack.json]',
        summary: null,
      }),
      Object.freeze({
        usage: 'fcad review-context (--model <file> | --context <context.json>) --config <config.toml|json> --proof-lineage --out <review_pack.json>',
        summary: 'Opt-in proof mode binds the review pack to the approved authoritative config identity and exact SHA-256',
      }),
    ]),
    runtime: Object.freeze({
      classification: 'plain-python-node',
      requiresFreecadRuntime: false,
      note: null,
    }),
    surfaces: Object.freeze({
      jobExecutor: true,
      localApi: true,
      studio: false,
      studioSubmission: 'context-or-model',
    }),
  }),
  Object.freeze({
    name: 'compare-rev',
    helpSection: 'plain-python-node',
    helpEntries: Object.freeze([
      Object.freeze({
        usage: 'fcad compare-rev <baseline.json> <candidate.json> [--impact-out <revision_impact_report.json>] [--impact-md-out <revision_impact_report.md>] [--baseline-readiness <readiness_report.json>] [--candidate-readiness <readiness_report.json>] [--baseline-config <config.toml|json>] [--candidate-config <config.toml|json>] [--baseline-evidence-envelope <inspection_evidence.json>] [--candidate-evidence-envelope <inspection_evidence.json>] [--baseline-evidence-receipt <attachment_receipt.json>] [--candidate-evidence-receipt <attachment_receipt.json>] [--generated-at <iso8601>]',
        summary: null,
      }),
      Object.freeze({
        usage: 'fcad compare-rev --baseline-step <baseline.step> --candidate-step <candidate.step> [--out <step_diff.json>] [--impact-out <revision_impact_report.json>] [--impact-md-out <revision_impact_report.md>] [--inspection-plan-out <inspection_plan.json>] [--checksheet-out <checksheet.csv>] [--generated-at <iso8601>]',
        summary: 'Compare two 3D STEP models directly via B-Rep geometry and link reinspection candidates while blocking approval without identity/tolerance authority',
      }),
    ]),
    runtime: Object.freeze({
      classification: 'plain-python-node',
      requiresFreecadRuntime: false,
      note: 'Review-pack JSON mode runs in plain Python/Node; --baseline-step/--candidate-step mode runs 3D B-Rep comparison via FreeCAD and keeps inspection approval blocked when part/revision/tolerance authority is absent.',
    }),
    surfaces: Object.freeze({
      jobExecutor: true,
      localApi: true,
      studio: true,
      studioSubmission: 'artifact-pair',
    }),
  }),
  Object.freeze({
    name: 'validate',
    helpSection: 'plain-python-node',
    helpEntries: Object.freeze([
      Object.freeze({ usage: 'fcad validate <plan.toml|json>', summary: 'Validate drawing_plan artifacts' }),
    ]),
    runtime: Object.freeze({
      classification: 'plain-python-node',
      requiresFreecadRuntime: false,
      note: null,
    }),
  }),
  Object.freeze({
    name: 'validate-config',
    helpSection: 'plain-python-node',
    helpEntries: Object.freeze([
      Object.freeze({ usage: 'fcad validate-config <config.toml|json>', summary: null }),
    ]),
    runtime: Object.freeze({
      classification: 'plain-python-node',
      requiresFreecadRuntime: false,
      note: null,
    }),
  }),
  Object.freeze({
    name: 'migrate-config',
    helpSection: 'plain-python-node',
    helpEntries: Object.freeze([
      Object.freeze({ usage: 'fcad migrate-config <config.toml|json> [--out <file>]', summary: null }),
    ]),
    runtime: Object.freeze({
      classification: 'plain-python-node',
      requiresFreecadRuntime: false,
      note: null,
    }),
  }),
  Object.freeze({
    name: 'serve',
    helpSection: 'plain-python-node',
    helpEntries: Object.freeze([
      Object.freeze({ usage: 'fcad serve [port] [--jobs-dir <dir>] [--legacy-viewer]', summary: null }),
    ]),
    runtime: Object.freeze({
      classification: 'plain-python-node',
      requiresFreecadRuntime: false,
      note: null,
    }),
    serve: Object.freeze({
      preferredCli: 'fcad serve',
      preferredPackageScript: 'npm run serve',
      preferredScriptCommand: 'node bin/fcad.js serve',
      legacyCli: 'fcad serve --legacy-viewer',
      legacyPackageScript: 'npm run serve:legacy',
      legacyScriptCommand: 'node bin/serve-legacy.js',
    }),
  }),
  Object.freeze({
    name: 'analyze-part',
    helpSection: 'mixed-conditional',
    helpEntries: Object.freeze([
      Object.freeze({ usage: 'fcad analyze-part <context.json|model.step>', summary: null }),
    ]),
    runtime: Object.freeze({
      classification: 'mixed-conditional',
      requiresFreecadRuntime: null,
      note: 'Runs in plain Python mode when the input context already includes model metadata, uses FreeCAD for live model inspection or STEP feature detection when available, and falls back to bounded metadata-only geometry artifacts when shape inspection is weak or unavailable.',
    }),
  }),
  Object.freeze({
    name: 'design',
    helpSection: 'mixed-conditional',
    helpEntries: Object.freeze([
      Object.freeze({ usage: 'fcad design "description"', summary: null }),
    ]),
    runtime: Object.freeze({
      classification: 'mixed-conditional',
      requiresFreecadRuntime: null,
      note: 'Generates config content first, then calls `create`, so the overall flow still needs FreeCAD for model creation.',
    }),
  }),
  Object.freeze({
    name: 'sweep',
    helpSection: 'mixed-conditional',
    helpEntries: Object.freeze([
      Object.freeze({ usage: 'fcad sweep <config.toml|json> --matrix <file> [--out-dir <dir>]', summary: null }),
    ]),
    runtime: Object.freeze({
      classification: 'mixed-conditional',
      requiresFreecadRuntime: null,
      note: 'Follows the matrix-selected service wrappers; cost-only variants can stay plain Python, while create/fem/report variants require FreeCAD.',
    }),
  }),
  Object.freeze({
    name: 'help',
    helpSection: 'mixed-conditional',
    helpEntries: Object.freeze([
      Object.freeze({ usage: 'fcad help', summary: null }),
    ]),
    runtime: null,
  }),
]);

const lifecycle = (value, {
  defaultHelpVisible = false,
  defaultHelpOrder = null,
  audience = 'user',
  workflow = null,
  replacement = null,
  safetyBoundary = 'Does not change trust, evidence, readiness, or release state unless the command contract explicitly says so.',
  deprecatedRoutes = [],
} = {}) => Object.freeze({
  lifecycle: value,
  defaultHelpVisible,
  defaultHelpOrder,
  audience,
  workflow,
  replacement,
  removalVersion: null,
  safetyBoundary,
  deprecatedRoutes: Object.freeze(deprecatedRoutes.map((route) => Object.freeze({ ...route }))),
});

const stable = (workflow = null, options = {}) => lifecycle('stable', { workflow, ...options });
const beta = (workflow = 'engineering', options = {}) => lifecycle('beta', { workflow, audience: 'engineer', ...options });
const experimental = (workflow = 'engineering', options = {}) => lifecycle('experimental', { workflow, audience: 'engineer', ...options });
const maintainer = (options = {}) => lifecycle('maintainer', { workflow: 'maintenance', audience: 'maintainer', ...options });
const compatibility = (options = {}) => lifecycle('compatibility', { audience: 'compatibility', ...options });
const internal = (options = {}) => lifecycle('internal', { audience: 'internal', ...options });

const COMMAND_LIFECYCLE_METADATA = Object.freeze({
  'check-runtime': stable('review', { defaultHelpVisible: true, defaultHelpOrder: 10, safetyBoundary: 'Diagnostics only; it does not run a CAD workflow or create inspection evidence.' }),
  create: stable('review', { defaultHelpVisible: true, defaultHelpOrder: 20, safetyBoundary: 'Generates model artifacts; quality output is software analysis, not inspection evidence.' }),
  draw: stable('review', { defaultHelpVisible: true, defaultHelpOrder: 30, safetyBoundary: 'Generates drawing artifacts; drawing QA is not physical inspection evidence.' }),
  inspect: stable('review', { defaultHelpVisible: true, defaultHelpOrder: 40, safetyBoundary: 'Inspects supplied CAD and writes optional manifests without changing canonical readiness.' }),
  'export-inspection-requirements': beta('compare-plan', { safetyBoundary: 'Exports inspection specifications from explicitly toleranced dimensions. Inspection evidence requires measurements.' }),
  'annotate-inspection-svg': beta('receive-results', { safetyBoundary: 'Color marks summarize the buyer’s review. Human approval governs disposition and release.' }),
  'retrofit-check': experimental('engineering', {
    safetyBoundary: 'Checks supplied STEP placements for geometric fit. Physical inspection and installation approval require separate evidence.',
  }),
  fem: beta(),
  tolerance: beta(),
  report: beta(),
  dfm: beta(),
  review: beta('review'),
  'process-plan': beta(),
  'line-plan': experimental(),
  'quality-risk': beta(),
  'investment-review': experimental(),
  'readiness-pack': stable('review', { defaultHelpVisible: true, defaultHelpOrder: 60, safetyBoundary: 'Packages readiness from explicit review artifacts; it does not invent or attach inspection evidence.' }),
  'readiness-report': compatibility({
    workflow: 'review',
    replacement: 'readiness-pack --review-pack <review_pack.json>',
    safetyBoundary: 'The --review-pack route remains compatible; the config-positional route is non-canonical and emits migration guidance.',
    deprecatedRoutes: [{
      usage: 'fcad readiness-report <config.toml|json>',
      replacement: 'fcad readiness-pack --review-pack <review_pack.json>',
      behaviorAvailable: true,
      message: 'The config-positional route remains available but is non-canonical; use readiness-pack --review-pack for canonical C output.',
    }],
  }),
  pack: stable('review', { defaultHelpVisible: true, defaultHelpOrder: 70, safetyBoundary: 'Packages an existing readiness report; it does not regenerate readiness or publish a release.' }),
  'closeout-package': maintainer(),
  'evidence-graph': beta('review'),
  'evidence-readiness-audit': maintainer(),
  'evidence-artifacts-materialize': maintainer(),
  'maintainer-decision-journal': maintainer(),
  'inspection-evidence-intake': maintainer(),
  'inspection-evidence-quarantine': maintainer(),
  'inspection-evidence-validate': maintainer(),
  'inspection-evidence-authorize': maintainer(),
  'inspection-evidence-attach': maintainer(),
  'inspection-evidence-regenerate-readiness': maintainer(),
  'inspection-evidence-promotion-dry-run': maintainer(),
  'stage5b-evidence-audit': maintainer(),
  'stage5b-evidence-source-kit': maintainer(),
  'stage5b-evidence-source-preflight': maintainer(),
  'stage5b-evidence-review-dry-run': maintainer(),
  'stage5b-evidence-attachment-controller': maintainer(),
  'stage5b-evidence-pipeline-doctor': maintainer(),
  'stage5b-surrogate-inspection-validation': maintainer(),
  'stabilization-review': beta(),
  'inspection-plan': stable('compare-plan', { defaultHelpVisible: true, defaultHelpOrder: 20, safetyBoundary: 'Generates control material only; a human release is required before execution.' }),
  'manufacturing-action-dataset': experimental('engineering', { safetyBoundary: 'Offline synthetic dataset generation only; no robot execution, real shop-floor data, computer vision, training readiness, inspection evidence, readiness mutation, or product release.' }),
  'inspection-plan-release-record': stable('receive-results', { defaultHelpVisible: true, defaultHelpOrder: 10, safetyBoundary: 'Binds an explicit human release for inspection execution only; it is not product release or evidence authorization.' }),
  'inspection-result-normalize': stable('receive-results', { defaultHelpVisible: true, defaultHelpOrder: 20, safetyBoundary: 'CLI-only raw-file handling; output is untrusted and no higher than ready_for_quarantine_review.' }),
  'generate-standard-docs': beta('review'),
  ingest: internal(),
  'quality-link': internal(),
  'review-pack': internal(),
  'review-context': stable('review', { defaultHelpVisible: true, defaultHelpOrder: 50, safetyBoundary: 'Builds a traceable review pack; raw candidate files cannot be attached as evidence.' }),
  'compare-rev': stable('compare-plan', { defaultHelpVisible: true, defaultHelpOrder: 10, safetyBoundary: 'Assesses revision impact without mutating evidence or canonical readiness.' }),
  validate: beta(),
  'validate-config': stable('review'),
  'migrate-config': stable('review'),
  serve: stable('review', { defaultHelpVisible: true, defaultHelpOrder: 80, safetyBoundary: 'Starts the local product surface; legacy viewer mode is compatibility-only.' }),
  'analyze-part': beta(),
  design: experimental(),
  sweep: experimental(),
  help: stable(null),
});

const COMMAND_MANIFEST = Object.freeze(RAW_COMMAND_MANIFEST.map((entry) => {
  const metadata = COMMAND_LIFECYCLE_METADATA[entry.name];
  if (!metadata) throw new Error(`Missing lifecycle metadata for command: ${entry.name}`);
  return Object.freeze({ ...entry, ...metadata });
}));

const WORKFLOW_HELP_ORDER = Object.freeze([
  Object.freeze({ key: 'review', title: '1. Create or import and review', start: 'Start with a config, STEP, FCStd, or existing review artifact.' }),
  Object.freeze({ key: 'compare-plan', title: '2. Compare revisions and plan inspection', start: 'Start with baseline and candidate review packs.' }),
  Object.freeze({ key: 'receive-results', title: '3. Receive and normalize completed inspection results', start: 'Start with a human-released plan and an externally completed native CSV.' }),
]);

const LIFECYCLE_HELP_ORDER = Object.freeze([
  Object.freeze({ key: 'stable', title: 'Stable' }),
  Object.freeze({ key: 'beta', title: 'Beta engineering tools' }),
  Object.freeze({ key: 'experimental', title: 'Experimental tools' }),
  Object.freeze({ key: 'maintainer', title: 'Maintainer controls' }),
  Object.freeze({ key: 'compatibility', title: 'Compatibility commands' }),
  Object.freeze({ key: 'deprecated', title: 'Deprecated routes' }),
  Object.freeze({ key: 'internal', title: 'Internal implementation commands' }),
]);

const SHARED_WORKFLOW_OPTIONS = Object.freeze([
  Object.freeze({ flag: '--profile <name>', description: 'Shop profile under configs/profiles' }),
  Object.freeze({ flag: '--runtime <path>', description: 'Runtime JSON for line stabilization / launch review' }),
  Object.freeze({ flag: '--batch <n>', description: 'Batch size assumption for cost/readiness workflow' }),
  Object.freeze({ flag: '--site <name>', description: 'Site label override for summaries' }),
  Object.freeze({ flag: '--process <name>', description: 'Override manufacturing process when supported, including dfm' }),
  Object.freeze({ flag: '--material <name>', description: 'Override material for cost/readiness workflow' }),
  Object.freeze({ flag: '--context <path>', description: 'Engineering context JSON' }),
  Object.freeze({ flag: '--geometry <path>', description: 'Geometry intelligence JSON' }),
  Object.freeze({ flag: '--hotspots <path>', description: 'Manufacturing hotspot JSON' }),
  Object.freeze({ flag: '--out <path>', description: 'Primary output JSON path; sibling artifacts share its stem' }),
  Object.freeze({ flag: '--out-dir <dir>', description: 'Output directory when using default artifact names' }),
  Object.freeze({ flag: '--compare-to <path>', description: 'Baseline review-pack JSON for optional revision comparison with review-context' }),
  Object.freeze({ flag: '--create-quality <path>', description: 'Package create-quality JSON side input for review-context quality evidence' }),
  Object.freeze({ flag: '--drawing-quality <path>', description: 'Package drawing-quality JSON side input for review-context quality/drawing evidence' }),
  Object.freeze({ flag: '--drawing-qa <path>', description: 'Package drawing QA JSON side input for review-context quality/drawing evidence' }),
  Object.freeze({ flag: '--drawing-intent <path>', description: 'Drawing intent JSON side input for review-context design traceability context' }),
  Object.freeze({ flag: '--feature-catalog <path>', description: 'Feature catalog JSON side input for review-context design traceability context' }),
  Object.freeze({ flag: '--dfm-report <path>', description: 'DFM report JSON side input for review-context quality evidence' }),
  Object.freeze({ flag: '--inspection-evidence <path>', description: 'Canonical attached inspection evidence envelope; requires its checksum-bound onboarding authorization and immutable receipt' }),
  Object.freeze({ flag: '--attachment-authorization <path>', description: 'Canonical inspection_evidence_attachment_authorization produced by onboarding; legacy stage5b_attachment_authorization is rejected' }),
  Object.freeze({ flag: '--evidence-attachment-record <path>', description: 'Immutable inspection_evidence_attachment_record required with --inspection-evidence' }),
  Object.freeze({ flag: '--config <config.toml|json>', description: 'Authoritative config for proof-enabled review-context, inspection-plan, or manufacturing-action-dataset ingress' }),
]);

const WORKFLOW_SPECIFIC_OPTIONS = Object.freeze([
  Object.freeze({ flag: '--matrix <path>', description: 'Sweep definition TOML/JSON for fcad sweep' }),
  Object.freeze({ flag: '--mode <name>', description: 'Mode selector for commands with explicit non-production modes, including closeout-package software-demo' }),
  Object.freeze({ flag: '--override <path>', description: 'Merge override TOML/JSON on top of base config (with draw)' }),
  Object.freeze({ flag: '--bom', description: 'Export BOM as separate CSV file (with draw)' }),
  Object.freeze({ flag: '--raw', description: 'Skip SVG post-processing (with draw)' }),
  Object.freeze({ flag: '--no-score', description: 'Skip QA scoring (with draw)' }),
  Object.freeze({ flag: '--fail-under N', description: 'Fail if QA score < N (with draw)' }),
  Object.freeze({ flag: '--weights-preset P', description: 'QA weight profile: default|auto|flange|shaft|...' }),
  Object.freeze({ flag: '--strict', description: 'Treat warnings as errors (with validate/dfm)' }),
  Object.freeze({ flag: '--strict-boundary', description: 'Fail closeout-package if the source package or generated text crosses the evidence boundary' }),
  Object.freeze({ flag: '--strict-quality', description: 'Fail create or draw when blocking quality checks are found' }),
  Object.freeze({ flag: '--proof-lineage', description: 'Valueless opt-in for authoritative revision lineage on supported review, readiness, standard-docs, inspection-plan, manufacturing-action-dataset, and pack ingress' }),
  Object.freeze({ flag: '--generated-at <iso8601>', description: 'Use a fixed timestamp on supported standard-docs, inspection-plan, manufacturing-action-dataset, and pack outputs for deterministic metadata' }),
  Object.freeze({ flag: '--inspection-plan <path>', description: 'Proof inspection-plan JSON input for manufacturing-action-dataset' }),
  Object.freeze({ flag: '--robot-config <path>', description: 'Repo-local robot configuration input for manufacturing-action-dataset' }),
  Object.freeze({ flag: '--task-plan <path>', description: 'Curated manufacturing task-plan JSON input for manufacturing-action-dataset' }),
  Object.freeze({ flag: '--fingerprint-out <runtime_fingerprint.json>', description: 'Write reproducibility context only; not inspection evidence or production readiness proof' }),
  Object.freeze({ flag: '--manifest-out <path>', description: 'Write a provenance manifest for stdout-oriented commands such as inspect/fem/tolerance/dfm' }),
  Object.freeze({ flag: '--source <path>', description: 'Raw local Stage 5B source path for acquisition/preflight only; it is never attached by source preflight' }),
  Object.freeze({ flag: '--review-manifest <path>', description: 'Stage 5B review dry-run manifest consumed by the attachment controller' }),
  Object.freeze({ flag: '--authorization-record <path-or-url>', description: 'Stage 5B authorization control record consumed by the attachment controller' }),
  Object.freeze({ flag: '--inbox-subdir <name>', description: 'Optional local inbox subdirectory for stage5b-evidence-source-kit/preflight' }),
  Object.freeze({ flag: '--require-command <name>', description: 'Additional Stage 5B pipeline-doctor command drift check, primarily for diagnostics' }),
  Object.freeze({ flag: '--dry-run', description: 'Write dry-run-only Stage 5B controller output without authorizing immediate attachment' }),
  Object.freeze({ flag: '--fixture', description: 'Create/use a synthetic ignored Stage 5B review dry-run source for test-only orchestration validation' }),
  Object.freeze({ flag: '--recommend', description: 'Auto-recommend fit specs (with tolerance)' }),
  Object.freeze({ flag: '--csv', description: 'Export tolerance report as CSV (with tolerance)' }),
  Object.freeze({ flag: '--monte-carlo', description: 'Include Monte Carlo simulation (with tolerance/report)' }),
  Object.freeze({ flag: '--dfm', description: 'Include DFM analysis in report' }),
  Object.freeze({ flag: '--fem', description: 'Include FEM analysis in report' }),
  Object.freeze({ flag: '--no-tolerance', description: 'Skip tolerance analysis in report' }),
  Object.freeze({ flag: '--tolerance', description: 'Include tolerance analysis in report (default)' }),
]);

const CLI_HELP_EXAMPLES = Object.freeze([
  'fcad check-runtime',
  'fcad check-runtime --json',
  'fcad check-runtime --fingerprint-out output/runtime_fingerprint.json',
  'fcad create configs/examples/ks_bracket.toml',
  'fcad draw configs/examples/ks_bracket.toml --bom',
  'fcad inspect output/ks_bracket.step --manifest-out output/ks_bracket_inspect_manifest.json',
  'fcad review configs/examples/infotainment_display_bracket.toml',
  'fcad readiness-pack --review-pack tests/fixtures/d-artifacts/sample_review_pack.canonical.json --out output/sample_readiness_report.json',
  'fcad readiness-report --review-pack tests/fixtures/d-artifacts/sample_review_pack.canonical.json --out output/sample_readiness_report.json',
  'fcad readiness-report configs/examples/pcb_mount_plate.toml --out output/pcb_mount_plate_readiness_report.json',
  'fcad pack --readiness output/sample_readiness_report.json --out output/release_bundle.zip',
  'fcad closeout-package quality-pass-bracket --mode software-demo --out-dir output',
  'fcad stage5b-evidence-source-kit --package quality-pass-bracket',
  'fcad stage5b-evidence-source-preflight --package quality-pass-bracket --source local/stage5b-candidate-evidence-inbox/quality-pass-bracket/received-inspection-evidence.json --out local/stage5b-candidate-evidence-inbox/quality-pass-bracket/source-preflight-report.json',
  'fcad stage5b-evidence-review-dry-run --package quality-pass-bracket --source local/stage5b-candidate-evidence-inbox/quality-pass-bracket/received-inspection-evidence.json --out-dir output/stage5b-review',
  'fcad stage5b-evidence-attachment-controller --review-manifest output/stage5b-review/stage5b_evidence_review_dry_run_manifest.json --authorization-record output/stage5b-review/attachment-authorization.json --out-dir output/stage5b-attachment-controller --dry-run',
  'fcad stage5b-evidence-pipeline-doctor --package quality-pass-bracket --out-dir output/stage5b-evidence-pipeline-doctor',
  'fcad stabilization-review output/rev_a_readiness_report.json output/rev_b_readiness_report.json --out output/readiness_delta.json',
  'fcad generate-standard-docs configs/examples/controller_housing_eol.toml --readiness-report output/controller_housing_readiness_report.json --out-dir output/controller_housing_standard_docs',
  'fcad review-context --model tests/fixtures/sample_part.step --bom tests/fixtures/sample_bom.csv --inspection tests/fixtures/sample_inspection.csv --quality tests/fixtures/sample_quality.csv --out output/sample_review_pack.json',
  'fcad sweep configs/examples/ks_bracket.toml --matrix configs/examples/sweeps/ks_bracket_geometry_sweep.toml',
]);

const CLI_HELP_NOTES = Object.freeze([
  'check-runtime is the central installation and troubleshooting entrypoint for runtime-backed commands.',
  'The runtime fingerprint records local reproducibility context only; it is not inspection evidence or production readiness proof.',
  'analyze-part can run without FreeCAD when the supplied context already includes model metadata, and it now falls back to bounded metadata-only geometry when live shape inspection is weak or unavailable.',
  'readiness-pack is the flagship canonical C entrypoint when review_pack.json already exists.',
  'readiness-report <config> remains a legacy compatibility route; it is not the canonical D-backed readiness path.',
  'generate-standard-docs requires canonical readiness input via --readiness-report and will not synthesize or rebuild readiness downstream.',
  'closeout-package is local software/demo packaging only; it does not regenerate canonical artifacts or create inspection evidence.',
  'stage5b-evidence-source-kit, source-preflight, evidence-review-dry-run, evidence-attachment-controller, and evidence-pipeline-doctor are acquisition/review/control helpers only; they never attach evidence or change canonical readiness.',
  'sweep stays within the existing create/cost/fem/report service wrappers; it does not perform optimization.',
  'report remains FreeCAD-backed today, even when macOS falls back from freecadcmd to the bundled FreeCAD Python.',
  'Windows native, WSL -> Windows FreeCAD, and Linux runtime execution are compatibility paths, not equal-maturity claims.',
]);

const SERVE_USAGE_DETAILS = Object.freeze({
  title: 'fcad serve - local API, studio shell, and legacy compatibility viewer',
  usage: Object.freeze([
    'fcad serve [port] [--jobs-dir <dir>]',
    'fcad serve [port] --legacy-viewer',
    'fcad serve --help',
  ]),
  modes: Object.freeze([
    Object.freeze({
      flag: 'default',
      description: 'Starts the local HTTP API for /health and /jobs and serves the studio shell at / and /studio',
    }),
    Object.freeze({
      flag: '--legacy-viewer',
      description: 'Starts the compatibility-only browser shell from server.js',
    }),
  ]),
  notes: Object.freeze([
    'Browser requests to http://127.0.0.1:<port>/ land in the future-facing studio shell.',
    'Open http://127.0.0.1:<port>/api for the local API info page.',
    'Open http://127.0.0.1:<port>/studio for the direct studio route.',
    'Open http://127.0.0.1:<port>/health to verify the API.',
    'Use fcad serve --legacy-viewer or npm run serve:legacy only when you specifically need the legacy websocket shell.',
    'New browser work should target the default Studio/API path instead of server.js.',
  ]),
});

export const LEGACY_READINESS_REPORT_MESSAGE = 'readiness-report <config> is a legacy compatibility route and does not emit canonical D-backed readiness provenance. Use readiness-pack --review-pack or readiness-report --review-pack for canonical C output.';
export const GENERATE_STANDARD_DOCS_INPUT_MESSAGE = 'generate-standard-docs requires --readiness-report <readiness_report.json>; it will not synthesize canonical readiness from config-only inputs or rebuild readiness from review_pack.json.';

function deepClone(value) {
  return JSON.parse(JSON.stringify(value));
}

function listCommandEntries() {
  return COMMAND_MANIFEST.map((entry) => deepClone(entry));
}

function listHelpEntriesBySection(sectionKey) {
  return COMMAND_MANIFEST
    .filter((entry) => entry.helpSection === sectionKey)
    .flatMap((entry) => entry.helpEntries.map((helpEntry) => ({
      command: entry.name,
      usage: helpEntry.usage,
      summary: helpEntry.summary || null,
    })));
}

function renderAlignedHelpLines(entries = []) {
  return entries.map((entry) => (
    entry.summary
      ? `    ${entry.usage}  ${entry.summary}`
      : `    ${entry.usage}`
  ));
}

function renderOptionLines(entries = []) {
  const flagWidth = entries.reduce((width, entry) => Math.max(width, entry.flag.length), 0);
  return entries.map((entry) => `    ${entry.flag.padEnd(flagWidth + 2)}${entry.description}`);
}

function escapeForSentence(value) {
  return String(value || '').trim();
}

export function formatCommandNameList(names = [], { conjunction = 'and', quote = 'none' } = {}) {
  const values = [...new Set(names.map(escapeForSentence).filter(Boolean))];
  const format = (value) => {
    if (quote === 'double') return `"${value}"`;
    if (quote === 'backtick') return `\`${value}\``;
    return value;
  };
  const items = values.map(format);
  if (items.length === 0) return '';
  if (items.length === 1) return items[0];
  if (items.length === 2) return `${items[0]} ${conjunction} ${items[1]}`;
  return `${items.slice(0, -1).join(', ')}, ${conjunction} ${items[items.length - 1]}`;
}

export function getCommandManifest() {
  return listCommandEntries();
}

export function getCommandEntry(commandName) {
  const entry = COMMAND_MANIFEST.find((command) => command.name === commandName);
  return entry ? deepClone(entry) : null;
}

export function renderCommandUsage(commandName) {
  const entry = getCommandEntry(commandName);
  if (!entry) return null;
  if (entry.name === 'serve') {
    return [
      renderServeUsage(),
      '',
      'Lifecycle:',
      `  ${entry.lifecycle}`,
      `  Audience: ${entry.audience}`,
      `  Workflow: ${entry.workflow || 'none'}`,
      '',
      'Safety boundary:',
      `  ${entry.safetyBoundary}`,
      '',
      'Use `fcad --help` for the guided start or `fcad help --all` for every lifecycle.',
    ].join('\n').trim();
  }

  const lines = [
    `fcad ${entry.name}`,
    '',
    'Lifecycle:',
    `  ${entry.lifecycle}`,
    `  Audience: ${entry.audience}`,
    `  Workflow: ${entry.workflow || 'none'}`,
    ...(entry.replacement ? [`  Replacement: ${entry.replacement}`] : []),
    '',
    'Usage:',
    ...renderAlignedHelpLines(entry.helpEntries),
    '',
    'Runtime:',
    `  ${entry.runtime?.classification || 'unknown'}${entry.runtime?.requiresFreecadRuntime ? ' (FreeCAD runtime required)' : ''}`,
  ];

  if (entry.runtime?.note) {
    lines.push(`  ${entry.runtime.note}`);
  }

  lines.push('', 'Safety boundary:', `  ${entry.safetyBoundary}`);
  for (const route of entry.deprecatedRoutes || []) {
    lines.push('', 'Deprecated route:', `  ${route.usage}`, `  Replacement: ${route.replacement}`, `  Behavior remains available: ${route.behaviorAvailable ? 'yes' : 'no'}`, `  ${route.message}`);
  }
  lines.push('', 'Use `fcad --help` for the guided start or `fcad help --all` for every lifecycle.');
  return lines.join('\n').trim();
}

export function getServeEntrypointMetadata() {
  return deepClone(COMMAND_MANIFEST.find((entry) => entry.name === 'serve')?.serve || {});
}

function listRuntimeEntries(classification) {
  return COMMAND_MANIFEST.filter((entry) => entry.runtime?.classification === classification);
}

export const DIAGNOSTIC_COMMANDS = Object.freeze(
  listRuntimeEntries('diagnostics').map((entry) => entry.name)
);

export const FREECAD_BACKED_COMMANDS = Object.freeze(
  listRuntimeEntries('freecad-backed').map((entry) => entry.name)
);

export const PLAIN_PYTHON_COMMANDS = Object.freeze(
  listRuntimeEntries('plain-python-node').map((entry) => entry.name)
);

export const CONDITIONAL_COMMANDS = Object.freeze(
  listRuntimeEntries('mixed-conditional').map((entry) => Object.freeze({
    name: entry.name,
    note: entry.runtime.note,
  }))
);

const COMMAND_INDEX = new Map(COMMAND_MANIFEST.map((entry) => [entry.name, entry]));
const JOB_EXECUTOR_COMMAND_ORDER = Object.freeze([
  'create',
  'draw',
  'inspect',
  'report',
  'review-context',
  'compare-rev',
  'readiness-pack',
  'evidence-graph',
  'stabilization-review',
  'generate-standard-docs',
  'inspection-plan',
  'pack',
  'evidence-readiness-audit',
  'inspection-evidence-intake',
  'inspection-evidence-promotion-dry-run',
  'stage5b-evidence-audit',
]);
const STUDIO_JOB_COMMAND_ORDER = Object.freeze([
  'create',
  'draw',
  'inspect',
  'report',
  'compare-rev',
  'readiness-pack',
  'evidence-graph',
  'stabilization-review',
  'generate-standard-docs',
  'inspection-plan',
  'pack',
  'evidence-readiness-audit',
  'inspection-evidence-intake',
  'inspection-evidence-promotion-dry-run',
  'stage5b-evidence-audit',
]);
const STUDIO_ARTIFACT_JOB_ORDER = Object.freeze([
  'readiness-pack',
  'generate-standard-docs',
  'inspection-plan',
  'pack',
]);
const STUDIO_ARTIFACT_COMPATIBLE_JOB_ORDER = Object.freeze([
  'inspect',
  'report',
  'readiness-pack',
  'generate-standard-docs',
  'inspection-plan',
  'pack',
  'inspection-evidence-promotion-dry-run',
]);
const STUDIO_PAIRED_JOB_ORDER = Object.freeze([
  'compare-rev',
  'stabilization-review',
]);
const LOCAL_API_CONFIG_JOB_ORDER = Object.freeze([
  'create',
  'draw',
  'report',
]);
const LOCAL_API_OTHER_PUBLIC_JOB_ORDER = Object.freeze([
  'review-context',
  'compare-rev',
  'readiness-pack',
  'evidence-graph',
  'stabilization-review',
  'generate-standard-docs',
  'inspection-plan',
  'pack',
  'evidence-readiness-audit',
  'inspection-evidence-intake',
  'inspection-evidence-promotion-dry-run',
  'stage5b-evidence-audit',
]);

function orderedCommandNames(order = [], predicate = null) {
  return Object.freeze(
    order.filter((name) => {
      const entry = COMMAND_INDEX.get(name);
      return entry && (typeof predicate === 'function' ? predicate(entry) : true);
    })
  );
}

export const JOB_EXECUTOR_COMMANDS = orderedCommandNames(
  JOB_EXECUTOR_COMMAND_ORDER,
  (entry) => entry.surfaces?.jobExecutor === true
);
export const LOCAL_API_JOB_COMMANDS = JOB_EXECUTOR_COMMANDS;
export const STUDIO_JOB_COMMANDS = orderedCommandNames(
  STUDIO_JOB_COMMAND_ORDER,
  (entry) => entry.surfaces?.studio === true
);
export const STUDIO_ARTIFACT_JOB_COMMANDS = orderedCommandNames(
  STUDIO_ARTIFACT_JOB_ORDER,
  (entry) => entry.surfaces?.studioSubmission === 'artifact'
);
export const STUDIO_ARTIFACT_COMPATIBLE_JOB_COMMANDS = orderedCommandNames(
  STUDIO_ARTIFACT_COMPATIBLE_JOB_ORDER,
  (entry) => entry.surfaces?.studioSubmission === 'artifact' || entry.surfaces?.studioSubmission === 'config-or-artifact'
);
export const STUDIO_PAIRED_ARTIFACT_JOB_COMMANDS = orderedCommandNames(
  STUDIO_PAIRED_JOB_ORDER,
  (entry) => entry.surfaces?.studioSubmission === 'artifact-pair'
);
export const LOCAL_API_CONFIG_JOB_COMMANDS = orderedCommandNames(
  LOCAL_API_CONFIG_JOB_ORDER,
  (entry) => entry.surfaces?.localApi === true
);
export const LOCAL_API_OTHER_PUBLIC_JOB_COMMANDS = orderedCommandNames(
  LOCAL_API_OTHER_PUBLIC_JOB_ORDER,
  (entry) => entry.surfaces?.localApi === true
);

function renderDeprecatedRouteLines() {
  return COMMAND_MANIFEST.flatMap((entry) => (entry.deprecatedRoutes || []).map((route) => ({
    usage: route.usage,
    summary: `${route.message} Replacement: ${route.replacement}`,
  })));
}

export function renderCliUsage({ all = false } = {}) {
  if (all) return renderCliAllUsage();
  const lines = [
    'fcad | mfg-agent - Local-first FreeCAD manufacturing workflow',
    '',
    'FreeCAD Automation turns FreeCAD configs and existing CAD files into traceable',
    'manufacturing review, revision-impact, inspection-planning, and evidence-onboarding artifacts.',
    '',
    'Choose a workflow:',
  ];

  for (const workflow of WORKFLOW_HELP_ORDER) {
    lines.push('', `  ${workflow.title}`);
    lines.push(`    ${workflow.start}`);
    const entries = COMMAND_MANIFEST
      .filter((entry) => entry.defaultHelpVisible && entry.workflow === workflow.key)
      .sort((a, b) => a.defaultHelpOrder - b.defaultHelpOrder)
      .map((entry) => entry.helpEntries[0])
      .filter(Boolean);
    lines.push(...renderAlignedHelpLines(entries));
  }

  lines.push(
    '',
    'Inspection safety boundary:',
    '  Plans, release records, normalization reports, generated QA, and synthetic fixtures are not inspection evidence.',
    '  Result normalization is CLI-only for raw source bytes and stops at ready_for_quarantine_review.',
    '',
    'Discovery:',
    '  fcad help <command>   Complete usage, lifecycle, runtime, and safety boundary',
    '  fcad help --all       Stable, beta, experimental, maintainer, compatibility, deprecated, and internal surfaces',
  );

  return lines.join('\n').trim();
}

export function renderCliAllUsage() {
  const lines = [
    'fcad | mfg-agent - complete command lifecycle inventory',
    '',
    'Direct invocation remains available for every listed command.',
    '',
  ];

  for (const section of LIFECYCLE_HELP_ORDER) {
    lines.push(`${section.title}:`);
    const entries = section.key === 'deprecated'
      ? renderDeprecatedRouteLines()
      : COMMAND_MANIFEST
        .filter((entry) => entry.lifecycle === section.key)
        .flatMap((entry) => entry.helpEntries);
    lines.push(...(entries.length ? renderAlignedHelpLines(entries) : ['    (none)']));
    lines.push('');
  }

  lines.push('Options:');
  lines.push('  Shared workflow options:');
  lines.push(...renderOptionLines(SHARED_WORKFLOW_OPTIONS));
  lines.push('');
  lines.push('  Workflow-specific options:');
  lines.push(...renderOptionLines(WORKFLOW_SPECIFIC_OPTIONS));
  lines.push('');
  lines.push('Examples:');
  CLI_HELP_EXAMPLES.forEach((example) => {
    lines.push(`  ${example}`);
  });
  lines.push('');
  lines.push('  Notes:');
  CLI_HELP_NOTES.forEach((note) => {
    lines.push(`  ${note}`);
  });

  return lines.join('\n').trim();
}

export function renderServeUsage() {
  const modeWidth = SERVE_USAGE_DETAILS.modes.reduce((width, entry) => Math.max(width, entry.flag.length), 0);
  const lines = [
    SERVE_USAGE_DETAILS.title,
    '',
    'Usage:',
    ...SERVE_USAGE_DETAILS.usage.map((entry) => `  ${entry}`),
    '',
    'Modes:',
    ...SERVE_USAGE_DETAILS.modes.map((entry) => `  ${entry.flag.padEnd(modeWidth + 2)}${entry.description}`),
    '',
    'Notes:',
    ...SERVE_USAGE_DETAILS.notes.map((note) => `  ${note}`),
  ];
  return lines.join('\n').trim();
}
