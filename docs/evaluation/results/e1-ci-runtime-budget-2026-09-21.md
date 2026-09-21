# E1 CI completion budget follow-up — 2026-09-21

The full Python jobs keep their existing commands and complete test sets, with
a 180-minute job budget and timing-only pytest reporting. This is a hosted
completion attempt with a measured budget, not an execution-speed improvement.

## Scope and evidence

- Base: `7e35fc278e3da52c92e7aa33bccf41dfe85c035c`; isolated branch
  `codex/mvs-e1-ci-runtime-followup`.
- Only `.github/workflows/ci.yml` and this new report change. Runtime, tests,
  Makefile, frozen inputs, selection records and dependency locks are preserved.
- Python's previous 15-minute budget and Clean checkout's 30-minute budget
  are both 180 minutes. The two validation steps receive only
  `PYTEST_ADDOPTS=--durations=50 --durations-min=1`.
- Structural comparison confirms all other workflow behavior is identical,
  including checkout/history preflight, job names, `uv run pytest`,
  `make setup`, `make validate`, `--require-pass` and the E1 full condition.
- No test sharding, omission, parallelism, duplicate-check removal, cache of
  audit results, threshold change or study-phase execution is introduced.

The prior full local validation passed 1,919 Python and 15 Chromium tests,
plus Ruff, Mypy and web checks. Whole `make validate`: 5,549.894 seconds;
pytest console: 5,518.41 seconds; JUnit suite: 5,500.033 seconds.
The dependency-guard module accounts for 4,115.198 seconds of JUnit testcase
time, about 74.8% of the suite's recorded time.

A new cProfile probe of the existing
`test_dependency_scan_classifies_edges_by_responsibility` passed. Under
instrumentation, `scan_study_dependencies` took 9.834 cumulative seconds,
its source-flow `analyze` calls 8.939 seconds, and fixture repository preparation
0.178 seconds. This supports computation in the dependency analyzer as the
dominant cost of that sample; profiling overhead makes these unsuitable as
normal test-runtime estimates. It does not justify caching trust decisions.

The previous remote run `35501773073` reached 26% in Python before its timeout;
Clean checkout reached a completed 41% progress line before its 30-minute
timeout. The history-preflight follow-up run
[35602379111](https://github.com/dooosp/manufacturing-vision-studio/actions/runs/35602379111)
then passed both required-history steps, but its Python check again received
the explicit 15-minute timeout annotation. Missing history no longer explains
that job's inability to finish within its execution budget.

## Budget rationale and verification

180 minutes allows about 1.95 times the observed 92.5-minute local whole-gate
runtime, including setup and remaining validation stages. It is a provisional
allowance for the full hosted run, not a claim that Darwin timing predicts
Ubuntu completion. Retaining serial tests avoids introducing order, isolation
or aggregation assumptions into this follow-up. Hosted results must establish
whether this allowance suffices.

[GitHub's timeout contract](https://docs.github.com/en/actions/reference/workflows-and-actions/workflow-syntax#jobsjob_idtimeout-minutes)
defines the job setting as an automatic cancellation limit, not a performance
target. [Pytest's duration options](https://docs.pytest.org/en/stable/how-to/usage.html#profiling-test-execution-duration)
report slow tests without selecting or excluding tests.

Locked Python setup and the instrumented dependency test passed. The existing
current-selection/history tests passed: **34 tests in 4.97 seconds** with the new
timing environment.
YAML structure, unchanged commands/gates, repository hygiene, `git diff --check`
and protected source/record/archive hashes were checked. The prior full local
run remains applicable to unchanged product/test bytes; it was not repeated
solely for changing a CI timeout and reporting options.

Environment: macOS 26.6.2 / Darwin 25.6.0 arm64, Python 3.12.13, uv 0.10.12.
Exact commands, timestamps, exit codes and profiler output are retained under
ignored `output/e1-ci-runtime-followup-20260921/`; control files are under
`tmp/codex/e1-ci-runtime-followup/`.

This report is frozen before the ordinary push. Hosted validation of this change
is **PENDING**, and its final exact-head logs and status will be recorded
separately in the local evidence. A successful Python/Clean checkout result
must include all 1,919 Python tests, and Clean checkout must also complete web,
15 Chromium tests and the existing demo smoke check.

The two E1 mini quality failures remain separate from CI execution budgets.
Its `--require-pass` failure must remain a real failure. Current-selection
stays `HOLD`, selected candidate `null`, persisted status `UNVERIFIED`.
Physical testing is `not_tested`, manufacturing release is `false`, and load
rating/torque remain `null`. No PR, merge, force push, manual workflow dispatch
or cancelled-run rerun is part of this change.
