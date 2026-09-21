# E1 CI required Git history preflight — 2026-09-21

The Python and Clean checkout jobs now fetch complete history and verify the
required E1 Git identities immediately after checkout, before setup or dependency
installation. Missing history or changed identities fail with an explicit error.
This change does not resolve or claim to resolve the CI timeouts.

## Scope and baseline

- Repository: `dooosp/manufacturing-vision-studio`.
- Base: `4c42b4fe95e59fddff7380bb19a75c8c1af1bf2c`, verified against the remote
  `codex/freecad-mvs-e1-current-audit` branch. The diff from implementation
  `425191b2327aafe045d81f7e10e61786cc2d5591` adds only its results document.
- Branch: `codex/mvs-e1-ci-history-preflight`, in a newly attached isolated
  worktree; the original dirty worktree was preserved.
- Tracked scope: `.github/workflows/ci.yml` and this document only. Both jobs add
  `fetch-depth: 0`; the existing checkout action SHA and
  `persist-credentials: false` remain unchanged.
- Structural comparison against the base confirms every other workflow setting,
  job name, timeout, test command, `--require-pass` and E1 full condition remains
  identical. Bash syntax and both extracted step bodies were checked.
- The unchanged 57-file current projection contains neither changed path.
  No selection regeneration, runtime change, threshold change or study run occurred.

The pinned [checkout action definition](https://github.com/actions/checkout/blob/d23441a48e516b6c34aea4fa41551a30e30af803/action.yml)
has default fetch depth 1. The preserved official definition was checked against
Git blob `5b0524f730db83f9513c18ab31a6c086c7239076`.

## Required evidence identities

| Revision checked | Expected object |
| --- | --- |
| `8d636717a1b04267933b214a3121acfb93182e46^{commit}` | `8d636717a1b04267933b214a3121acfb93182e46` |
| `refs/tags/v0.1.0^{tag}` | `67bd8af8d6bfdbcb5ff2654fd37b797dc7c75f3d` |
| `refs/tags/v0.1.0^{commit}` | `cf7b9ac37d0533f656068199d3275410cf8cc2f8` |
| `2f87b885b29c12468effea927279d27424eaa340^{commit}` | `2f87b885b29c12468effea927279d27424eaa340` |

These pins come from `diagnostics_v2.py` (`_PRESERVED_SNAPSHOT`),
`protocol_v2.py` (`verify_e1_v1_history`), the frozen
`configs/evaluation/e1-v1-history-integrity.json` and
`study_retention_v2.py` (`_V1_HISTORY_REVISIONS`). The original annotated tag object
and its peeled commit are both required; listing tags or supplying a replacement
tag is insufficient. The frozen parent-head field is documentary metadata, not
an additional Git lookup in these existing history verifiers.

## Verification

Both actual workflow step bodies passed all seven disposable-checkout scenarios
(14 executions): depth-1 rejection; non-shallow missing-snapshot rejection;
missing-tag rejection; lightweight-tag rejection even at the correct commit;
reannotated-tag rejection at the correct commit; wrong-release-commit rejection;
and success with complete history normally cloned from origin. All negative
cases exited 1 and the prepared-history cases exited 0. Source objects and tags
were never deleted or rewritten. The pre-change contract check failed because
the required step was absent.

Local environment: macOS 26.6.2 (25G83), Darwin 25.6.0, arm64.
python: Python 3.12.13; uv: uv 0.10.12 (00d72dac7 2026-03-19 aarch64-apple-darwin); node: v25.8.0; npm: 11.11.0; git: git version 2.54.0 (Apple Git-157); ruff: ruff 0.16.1; bash: GNU bash, version 3.2.57(1)-release (arm64-apple-darwin25); make: GNU Make 3.81; mypy: mypy 1.20.2 (compiled: yes); pytest: pytest 9.1.1; playwright: Version 1.62.1.
`UV_PYTHON=3.12` selected Python 3.12.13. The CI runner remains Ubuntu 24.04 with
Node 22; local timing is not an Ubuntu completion guarantee.

Validation used base HEAD plus the workflow patch with SHA-256
`91a118be6c3148d226139a882b0a30dcc39944df23a09232affe0703fcbff458`.
The exact workflow bytes have SHA-256
`4ee7b9def3902dbafa27dab1089b3f42bb78d0fc332039942c570ac4ba761de9`.

| Recorded command label | Start (UTC) | End (UTC) | Elapsed seconds | Exit |
| --- | --- | --- | ---: | ---: |
| `locked-install` | 2026-09-21T11:14:30.589128+00:00 | 2026-09-21T11:14:31.441211+00:00 | 0.852 | 0 |
| `make-setup` | 2026-09-21T11:15:10.788895+00:00 | 2026-09-21T11:15:13.559527+00:00 | 2.770 | 0 |
| `history-preflight` | 2026-09-21T11:15:35.012500+00:00 | 2026-09-21T11:15:35.612457+00:00 | 0.600 | 0 |
| `focused-tests` | 2026-09-21T11:15:35.688981+00:00 | 2026-09-21T11:20:35.099347+00:00 | 299.423 | 0 |
| `make-validate` | 2026-09-21T11:20:51.209739+00:00 | 2026-09-21T12:53:21.303796+00:00 | 5549.894 | 0 |
| `hygiene-final` | 2026-09-21T12:53:43.302063+00:00 | 2026-09-21T12:53:43.553917+00:00 | 0.251 | 0 |

Commands, in order:

```sh
UV_PYTHON=3.12 uv sync --all-groups --locked
UV_PYTHON=3.12 make setup
git diff --exit-code -- pyproject.toml uv.lock web/package-lock.json
test ! -e data/e1-v2-development/candidate-a.json
uv run python tmp/codex/e1-ci-history-preflight/history-cases.py verify
uv run pytest tests/test_e1_current_selection.py tests/test_e1_v2_diagnostics.py tests/test_e1_v2_policy.py --durations=50 --junitxml=output/e1-ci-history-preflight-20260921/pytest-focused.xml
PYTEST_ADDOPTS="--durations=50 --durations-min=1 --junitxml=$EVIDENCE_DIR/pytest-full.xml" make validate
uv run python scripts/check_repository_hygiene.py
git diff --check
```

`EVIDENCE_DIR` was the absolute path of this worktree's ignored
`output/e1-ci-history-preflight-20260921/`. The recorded runner retained
`UV_PYTHON=3.12`, cwd, HEAD, exact arguments, timestamps, exit code and workflow hash.
The existing `make setup` path completed without changing either lockfile or
`pyproject.toml`.

Focused validation: **85 passed**, 298.49 seconds. Full validation ran **once**:
**1,919 Python tests passed**, with no failures, errors, skips or deselections;
**15 Chromium tests passed**. Ruff, Mypy (47 source files), web typecheck and
production build also passed. No test selection/exclusion or parallelism options
were added. Full pytest elapsed: **5518.410 seconds**;
whole `make validate`: **5549.894 seconds**.
The JUnit suite reports **5500.033 seconds** separately
from pytest's console elapsed time. The Python run emitted one existing
Starlette test-client deprecation warning.

The log retains `--durations=50`; JUnit preserves per-test elapsed times. The five
largest JUnit testcase times, including setup/call/teardown, are:

| Test | Seconds |
| --- | ---: |
| `tests.test_e1_v2_diagnostics::test_explicit_verification_preserves_selection_bytes_and_marks_runtime_verified` | 114.001 |
| `tests.test_e1_study_truth_v2::test_development_provider_requests_only_literal_development_scope` | 108.005 |
| `tests.test_e1_study_truth_v2::test_provider_revalidations_and_emissions_stay_development_only` | 106.180 |
| `tests.test_e1_v2_diagnostics::test_explicit_verifier_rejects_rehashed_replay_tampering[compensating_components]` | 71.039 |
| `tests.test_e1_v2_diagnostics::test_explicit_verifier_rejects_rehashed_replay_tampering[foreground_iou]` | 70.372 |

These observations do not establish a before/after performance regression or an
Ubuntu bottleneck. No timeout tuning, test splitting or duplicate-check removal
was attempted.

## Preservation and remaining decisions

Before/after preservation checks passed for the original dirty diff
(`d1395bf9d4036547fd5a2ae26788a8fc27fa74eb81b4803868e457a7183d50c8`),
preserved source worktrees, raw candidate evidence, protected files and archives.
Current and frozen selection bytes are unchanged:

| File | SHA-256 |
| --- | --- |
| `configs/evaluation/e1-v2-candidate-selection.json` | `92d3a2f86645a4d0fc33cfc39b769c6d2c4234383c7f132e803c449c7a66f2f3` |
| `configs/evaluation/e1-v2-candidate-selection.post-cad-v1.json` | `1c2650118f16c02ae1085029aae5404f8dc0aa5b2ea46c38c254ee8c6e279d87` |

Protected ZIP SHA-256 values remain:

- Prior portfolio: `25ff4acee27fc01d3b65a155daf7a64ba6bca100e8ac048ea0e372388055d815`.
- Prior audit: `d45e3c4b4423e568da51b221ca763e3dcea7a98e3fac1e2d4b6bedf720c41ec3`.
- Delivered repair: `5406588300d23867542e707073873d8101a6ffe8c7f9257b50886ee892059149`.
- Published v0.1.0 evidence: `1d492d942aa061e16399f715255760b0a37a8b91eba85cb7b729626ff9e435e7`.

The previously delivered [CI run 35501773073](https://github.com/dooosp/manufacturing-vision-studio/actions/runs/35501773073)
was re-read as **completed / cancelled**. Annotations confirm Python exceeded
15 minutes and Clean checkout exceeded 30 minutes. Frontend, Chromium, Evidence
roundtrip, Determinism and Repository hygiene succeeded. E1 mini generation and
integrity verification succeeded, but its real `--require-pass` check failed on
`nuisance_only_false_positive_rate` and `affected_feature_mapping_accuracy`.
E1 full was skipped by the unchanged dispatch condition. Old archive snapshots
that recorded an earlier `in_progress` state were preserved verbatim.

This document is frozen before the ordinary branch push: new-branch remote CI
is **NOT_RUN / not yet observed** here. Any CI triggered by the push is captured
separately in the local evidence and delivery report; local PASS is not remote
CI completion. No PR, merge, force push, manual dispatch or CI rerun is authorized
or performed by this change.

Current-selection remains **HOLD**, selected candidate **null**, persisted audit
status **UNVERIFIED**. E1 mini's separate evaluation remains **HOLD**. Physical
testing remains **not_tested**, manufacturing release **false**, load rating and
torque **null**. Passing software checks grants no manufacturing approval.

Raw command logs, JUnit XML, environment metadata, disposable-case results,
before/after preservation records, patch snapshots and read-only review evidence
are retained locally under ignored `output/e1-ci-history-preflight-20260921/`;
control scripts are under `tmp/codex/e1-ci-history-preflight/`.
