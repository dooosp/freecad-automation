# E1 CI tool lookup portability follow-up — 2026-09-23

## Observed failure

The push run [35604298669](https://github.com/dooosp/manufacturing-vision-studio/actions/runs/35604298669)
at `bb2e38734ad0aaf1f741125534db52889e27d2d7` completed with failure. Python
and Clean checkout each executed all 1,919 tests: 1,917 passed and two failed.
Both jobs passed the required Git history preflight. Their durations were
102.4 and 158.9 minutes; neither hit the 180-minute budget.

The failures were
`test_production_validation_resolution_ignores_ambient_path_and_home` and
`test_reviewed_production_lookup_finds_real_checkout_tools`. Both stopped at
`required executable is unavailable: uv`. The installation step had installed
uv successfully, but production lookup uses reviewed roots rather than the
setup action's ambient toolcache PATH. The second test also required the
maintainer's macOS-specific uv/npm/node paths, which are not the Linux contract.
Clean checkout stopped at pytest, so its web checks, Chromium journey and demo
smoke remained unverified in that run.

## Change

- Python explicitly sets up the same Node 22 action already used by Clean
  checkout. Both jobs prepare uv, npm and node in the OS account's reviewed
  `.local/bin` using links to the action-provided installations. Existing
  conflicting files, directories and dangling links cause failure; no overwrite
  is used. The preparation prints selected paths and runs version checks with
  the sealed PATH before the long test suite.
- The real-tool integration test checks reviewed roots and actually executes
  all three tools, including npm's node lookup, under the validation environment.
  Its HOME and temporary directory are isolated in the test fixture. It no
  longer requires a particular operating system's install paths.
- Production resolver code, reviewed roots, ambient PATH/HOME rejection,
  fail-closed tests, validation commands, action pins, dependency locks, full
  history preflight and 180-minute limits are preserved. No tests are skipped
  or removed; collection remains 1,919.

## Local evidence

Evidence is in ignored `output/e1-ci-toolchain-portability-20260923/` in the
owning worktree. Disposable controls are under
`tmp/codex/e1-ci-toolchain-portability/`.

- The original test failed against actual tools installed together in a
  disposable account-local bin, at its hardcoded Homebrew npm assertion.
  The same reproduction passes after the change.
- Final workflow harness: **15 passed**. It executes both exact workflow shell
  blocks with fresh and already-reviewed installations, conflicting files and
  directories, dangling links, missing uv and non-executable uv. It also runs
  the production ambient PATH/HOME rejection and real-tool integration checks
  in successful layouts. Only OS-account lookup is redirected into a fixture;
  real installed tools execute. These are macOS fixture results, not hosted
  Linux results. Earlier harness/debugging logs are retained separately.
- Validation/production runner regressions: **16 passed**. Retention executable
  path/environment boundary regressions: **26 passed**. Current selection
  preservation tests: **32 passed**.
- Ruff, mypy (47 source files), repository hygiene, Bash syntax and workflow
  structure checks passed. Comparing parsed workflows confirms that changes
  are confined to tool preparation and Python's explicit Node setup.
- The study protocol's 47 projected files, Makefile and dependency locks match
  the base bytes. Protected worktrees, dirty source diff, selections and ZIPs
  were checked against the preservation baseline.

The full local validation suite is not repeated for this CI/test portability
change. **New hosted full validation is pending**: success requires exact-head
logs proving both Python suites, clean-checkout web checks, all 15 Chromium
journeys and the original demo smoke. A successful local subset or the separate
Browser job cannot substitute for Clean checkout's remaining steps.

## Separate quality and release limits

E1 mini's prior `--require-pass` failure is independent of tool lookup. It held
because nuisance-only false positives were 1/6 (0.166667) against a maximum of
0.05 and affected-feature mapping was 11/12 (0.916667) against a minimum of
0.95. Those gates and observed records are unchanged.

Current selection remains HOLD, selected candidate null, and persisted status
UNVERIFIED. Frozen evidence and historical verdicts are preserved.
`physical_test=not_tested`, `manufacturing_release=false`, and load/torque stay
null. This work grants no physical-test or manufacturing approval.
