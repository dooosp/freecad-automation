object cf7b9ac37d0533f656068199d3275410cf8cc2f8
type commit
tag v0.1.0
tagger Taeho Jang <106243899+dooosp@users.noreply.github.com> 1785498601 +0900

Manufacturing Vision Studio v0.1.0 — DEMO_READY

Decision: DEMO_READY for the bounded local synthetic portfolio scope.
Commit: cf7b9ac37d0533f656068199d3275410cf8cc2f8
Branch: main
Environment: Darwin 25.5.0 arm64; Python 3.12.13; Node 25.8.0; Playwright 1.62.1

Passing commands and exit codes at this exact commit:
- make setup — exit 0 (56 Python packages, 75 npm packages, npm audit 0 vulnerabilities, Chromium installed)
- make validate — exit 0 (Ruff pass; Mypy 14 files pass; Pytest 108 passed with one non-blocking third-party warning; TypeScript/Vite pass; Chromium E2E 4 passed)
- clean detached worktree: make setup — exit 0
- clean detached worktree: make validate — exit 0 (same 108 Python and 4 Chromium passes)
- checked-in bundle independent verify with exact part/revision — exit 0, valid=true, 15 payload artifacts

Acceptance map:
- AC-P01 -> web/e2e/core-flow.spec.ts; checked evidence bundle
- AC-P02 -> web/e2e/core-flow.spec.ts; schemas/v1; docs/screenshots/e2e-verified-evidence.png
- AC-P03 -> tests/test_dispositions.py; web/e2e/core-flow.spec.ts
- AC-P04 -> tests/test_dispositions.py; tests/test_evidence_bundles.py
- AC-P05 -> tests/test_registry_fail_closed.py; web/src/components/InspectionWorkspace.tsx
- AC-P06 -> web/e2e/core-flow.spec.ts
- AC-I01 -> tests/test_schema_contracts.py; tests/test_evidence_bundles.py; checked bundle
- AC-I02 -> tests/test_registry_fail_closed.py; tests/test_api_fail_closed.py; tests/test_evidence_bundles.py
- AC-D01 -> tests/test_synthetic_determinism.py
- AC-D02 -> tests/test_model_contract.py; tests/test_evidence_bundles.py
- AC-D03 -> tests/test_input_safety.py; tests/test_registry_fail_closed.py
- AC-D04 -> tests/test_input_safety.py; fixtures/adversarial; tests/test_adversarial_fixtures.py
- AC-D05 -> tests/test_model_contract.py; tests/test_registry_fail_closed.py
- AC-D06 -> tests/test_model_contract.py; tests/test_evidence_bundles.py
- AC-E01 -> tests/test_evidence_bundles.py; docs/releases/v0.1.0/bundle-manifest.json
- AC-E02 -> tests/test_evidence_bundles.py; byte-identical release export/re-import/re-export smoke
- AC-E03 -> tests/test_evidence_bundles.py; fixtures/adversarial
- AC-E04 -> tests/test_evidence_bundles.py
- AC-E05 -> tests/test_evidence_bundles.py
- AC-V01 -> src/manufacturing_vision_studio/synthetic.py; docs/evaluation/results/v0.1.0-synthetic.json
- AC-V02 -> docs/evaluation/results/v0.1.0-synthetic.json; tests/test_evidence_bundles.py
- AC-V03 -> tests/test_model_contract.py; tests/test_evidence_bundles.py; evaluation reproducibility hashes
- AC-V04 -> schemas/v1/evaluation-report.schema.json; docs/evaluation/results/v0.1.0-synthetic.json
- AC-V05 -> tests/test_evidence_bundles.py; null segmentation metrics plus explicit no-ground-truth limitation
- AC-V06 -> src/manufacturing_vision_studio/adapters.py; docs/data/data-and-licensing.md; clean offline validation
- AC-U01 -> web/e2e/core-flow.spec.ts; docs/reviews/SECURITY_ACCESSIBILITY_CHECKLIST.md
- AC-U02 -> web/e2e/core-flow.spec.ts; checked bundle LIMITATIONS.md
- AC-S01 -> repository and bundle secret/private-path scans; docs/reviews/SECURITY_ACCESSIBILITY_CHECKLIST.md
- AC-S02 -> tests/test_api_fail_closed.py; tests/test_registry_fail_closed.py; tests/test_evidence_bundles.py
- AC-R01 -> exact-commit integration and clean-worktree command results above
- AC-R02 -> docs/reviews/SECURITY_ACCESSIBILITY_CHECKLIST.md; docs/reviews/SKEPTICAL_REVIEW.md; independent security/UI/correctness review cycle
- AC-R03 -> docs/releases/v0.1.0/DEMO_READY.md plus this immutable annotated-tag attestation

Release artifacts:
- evidence bundle SHA-256: 1d492d942aa061e16399f715255760b0a37a8b91eba85cb7b729626ff9e435e7
- payload SHA-256: 35606fde93bf07e3e9814fb0ce1b0f87e19ec66e16345bde61502b4145061cd7
- evaluation report SHA-256: 38c79c5e571720610274076941f587625052c306ca0f52ec8b4efd3b4ab35a59
- Chromium evidence SHA-256: 6a57a5ee58e698285857c23472590de3550ddbdecc6547dff6f77bb980264e3c

Known limits: two synthetic golden cases only; no field accuracy, segmentation benchmark, safety, regulatory, shop-floor, or FIELD_READY claim. Optional MVTec data is not bundled and remains CC BY-NC-SA 4.0 non-commercial. Optional adapter coverage and non-macOS filesystem validation remain follow-up work.
