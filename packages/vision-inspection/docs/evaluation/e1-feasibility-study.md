# E1 feasibility-separability study operator guide

### Replay in FreeCAD Automation

From `packages/vision-inspection/` in a full clone, run `uv sync --all-groups --locked`,
then `make verify-e1-history`. The command reconstructs Vision commit
`932fd7c283514cc3a11415281a9357c665a686c6` from the local FreeCAD Git history in a
temporary repository. It authenticates the original annotated `v0.1.0` object
`67bd8af8d6bfdbcb5ff2654fd37b797dc7c75f3d`, checks the imported protocols and
evidence bytes, verifies all nine v1 artifacts, and replays the embedded v2
candidate audit with the original implementation. The full v1 result is
`CALIBRATION_HOLD` with zero held-out inferences. The v2 result is `HOLD` with
no selected candidate. New CAD runs record their own commit and worktree state.

`make prepare-e1-study` retains a standalone copy in `tmp/e1-study-932fd7c/`.
Use `E1_STUDY_DIR` to choose a new directory. It includes the complete original
history and restores both Phase 0 candidate inputs from the authenticated
selection payloads. Existing destinations are refused. After Python dependencies
are installed, preparation and verification use local files and Git objects.
This also works for a single-branch clone without tags. Shallow clones require
the history of the FreeCAD integration branch before historical replay.

The frozen protocol measures its own source and dependencies, including the
original registry and evidence service. Its live candidate loader rejects the
modified CAD implementation. For study-phase commands, enter the prepared
directory and use its Makefile and reviewed toolchain. The historical study
enforces the original executable lookup paths, validation timeouts and linear
evidence-commit rules. A new implementation requires a separately evaluated
candidate before it can receive release credit.

`make evaluate-e1-mini` and `make evaluate-e1-full` in the integrated package
run the current implementation. Use `make verify-e1-results` to verify the
generated artifacts. The manual CI release-candidate run requires `--require-pass`
for both profiles. The regular CI historical replay checks the preserved HOLD.

The feasibility study writes to `docs/evaluation/results/e1-feasibility-study`
inside its standalone repository. Its phase commands accept no path, mode, seed,
or phase overrides.

## Declared source dependency closure

The pre-execution dependency check hashes and parses the same bounded bytes and
verifies declared production-source edges plus prohibited source capabilities.
It is not a Python sandbox or proof of every possible runtime behavior. Tests
and fixed validation subprocesses are a separate audited boundary.

Within a process, the scanner can reuse an immutable completed module analysis
only when the exact source bytes, relative filename, module identity, repository
module set, and projected module set match. Every scan still rereads and hashes
the bounded inputs, verifies Git tracking and projection completeness, and
rebuilds and authorizes the dependency graph. No AST, mutable analyzer, or whole
repository authorization is cached. The cache retains at most 64 entries and
bypasses sources larger than 512 KiB or module sets with more than 256 members;
these bounds do not claim an exact total
memory limit for the retained results and module sets. Nothing is persisted to
disk, and the fixed validation commands and timeouts remain unchanged.

`verify` always prints its JSON report. Its process status is nonzero when the
report says `study_valid: false`; a valid read-only `PENDING` report exits zero.

## Command order

Run the mutating commands in this order. After every successful mutating
command, inspect and commit its evidence before invoking the next mutating
command.

1. `make validate-e1-study-implementation`
2. Commit `implementation-validation.json`.
3. `make e1-study-phase0`
4. Commit `retention-audit.json` and the four files under `retained-inputs/`.
5. `make e1-study-phase1`
6. Commit `phase-1-execution-claim.json` and
   `known-transform-diagnostic-108.json`.
7. `make e1-study-feature-oracle`
8. Commit `scope-audit.json` and `feature-ownership-oracle.json`.
9. `make e1-study-status`
10. Run `make e1-study-phase2` only when status reports
    `phase2_authorized: true`. If Phase 2 runs, commit
    `phase-2-execution-claim.json` and
    `known-transform-development-120.json`, then run status again.
11. `make finalize-e1-study`
12. Commit `decision.json` and `report.md`.
13. `make verify-e1-study`

If status does not authorize Phase 2, skip it and proceed directly to
finalization. Never infer authorization from the mere presence of earlier
files; the semantic status result is authoritative.

`status` and `verify` are read-only. They can be run at any time and do not
create the result directory when it is absent. `finalize` publishes and
verifies `decision.json` before it publishes `report.md`; an existing valid
decision/report pair is idempotent.

## Claims and interrupted runs

The Phase 1 and Phase 2 execution claims are permanent on-disk evidence that a
phase started. Phase 1 publishes and reopens its claim before the first render,
normalization, or inference callback. Before the Phase 2 claim, the runner may
materialize the deterministic development corpus once only to compare all
seven bindings with the verified scope, then it rereads the six prerequisite
artifacts and repeats the repository/store preflight. This authorization step
does not normalize images, run inference or metrics, or invoke a result
callback. A scope/corpus authorization failure publishes nothing and can be
retried. Once Phase 2 publishes and reopens its claim, normalization,
inference, metrics, and result callbacks begin; any later failure leaves the
claim as permanent orphan evidence and the phase must not be rerun.

Any partial or orphaned packet is invalid. Examples include a phase claim
without its result, a result without its claim, only one of the scope/oracle
pair, only some retained inputs, or a report without its verified decision.
Stop and preserve the packet for diagnosis; do not delete files to make the
state appear pending.

There is one unavoidable filesystem-only limitation: manual deletion of an
uncommitted claim cannot be detected when no external append-only ledger or
committed Git object records that claim. Commit evidence immediately after each
mutating command. If an uncommitted claim is deleted, treat the study as
procedurally compromised rather than rerunning the phase.
