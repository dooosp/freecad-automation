# E1 post-CAD v1 current selection

The active selection is
`configs/evaluation/e1-v2-candidate-selection.post-cad-v1.json`.
The historical `e1-v2-candidate-selection.json` remains byte-for-byte unchanged.
The feasibility study keeps its existing source hashes and historical input.

`post-cad/v1` identifies the current audit's repository dependency profile.
The selection still uses the existing `2.0.0` JSON Schema and record format.
A new filename separates current implementation evidence from the frozen record;
there is no stale-record fallback or second selection loader.

## Current and historical bindings

`implementation_projection_paths()` retains the original 47 declared inputs
and adds these ten:

- `pyproject.toml` and `uv.lock`;
- both package `__init__.py` files;
- `adapters.py` and `cad_binding.py`;
- `schemas/v1/freecad-export-adapter-manifest.schema.json`;
- the analysis, evaluation and evidence-manifest schemas in `schemas/v1.1/`.

The current 57-path projection binds exact file bytes. A changed or unreadable
declared dependency fails the checksum guard. A missing file prevents capturing
a valid current projection. Tests also check local imports, package initializers
and their declared lazy exports against the list. This is a fixed repository
input profile, not a general Python sandbox or the feasibility study's source
flow scanner.

The original execution audit keeps its 47-path interpretation through
`_preserved_execution_audit_paths()`. Its original
`INCOMPLETE_DEPENDENCY_CLOSURE` result is retained verbatim. It must not be
rewritten to describe the new current scope.

The new record preserves candidate A/B bytes, scores, ranks, recorded transforms,
comparison inputs, original provenance and the historical execution audit.
Only current implementation bindings and their derived hashes change. Existing
baseline, trust and history audits are rerun; their evidence must remain equal
to the preserved evidence before the record is accepted.

## Loading and explicit verification

The normal policy uses `DEFAULT_SELECTION_PATH`. Loading remains a bounded,
pure validation step: it checks the schema, self-hash, exact current projection,
configuration, embedded evidence and selection semantics. It does not run
subprocesses, render inputs, infer candidates or perform procedural audits.

Explicit verification is separate:

```sh
uv run python - <<'PY'
from manufacturing_vision_studio.e1.diagnostics_v2 import (
    load_candidate_selection,
    verify_candidate_selection_audit,
)
from manufacturing_vision_studio.e1.policy_v2 import DEFAULT_SELECTION_PATH

record = load_candidate_selection(DEFAULT_SELECTION_PATH)
print(record.outcome, record.selected_candidate_id, record.audit_evidence_status)
verify_candidate_selection_audit(DEFAULT_SELECTION_PATH)
PY
```

The verifier needs the preserved Git history and tags, including snapshot
`8d636717a1b04267933b214a3121acfb93182e46`. An unavailable snapshot fails closed;
a shallow checkout is not a substitute for the recorded source evidence.

The expected candidate decision remains `HOLD` with no selected candidate.
`E1V2InferencePolicy()` therefore still refuses inference with
`candidate selection is HOLD`. The persisted audit status remains `UNVERIFIED`
even after a successful explicit audit; verification does not mutate the file
or grant a durable approval capability.

## Regeneration and tests

A legitimate change to any projected file invalidates the active record.
Use `repair_candidate_selection_from_preserved_run()` against the hash-verified
original one-run input, write a separate temporary selection, then use both
`load_candidate_selection()` and `verify_candidate_selection_audit()`.
Verify historical evidence preservation before replacing the active current
record. Never hand-edit hashes or recompute candidate rankings to make a test
pass.

The repair evidence for this profile is retained under the ignored
`output/e1-current-audit-repair/run-001/` directory, with command logs and the
generation script under `tmp/codex/e1-current-audit-repair/`.

Replay tests decode Candidate A from the validated current record's bounded,
hash-checked embedded envelope. They do not require or create
`data/e1-v2-development/candidate-a.json`.

Run the focused regression suite and then the repository gate:

```sh
uv run pytest tests/test_e1_current_selection.py tests/test_e1_v2_diagnostics.py tests/test_e1_v2_policy.py
make validate
```

Passing repository checks does not change the historical candidate HOLD,
authorize a study phase, or approve manufacturing use.
