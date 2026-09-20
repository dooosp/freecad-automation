# E1 현재 감사 버전 보강 결과 — 2026-09-20

현재 수정 커밋 `425191b2327aafe045d81f7e10e61786cc2d5591`에서 로컬 `make validate`가 통과했다.
기존 후보 선택 판정 `HOLD`, 저장된 감사 상태 `UNVERIFIED`, 제조 승인 보류는 유지한다.

## 변경

- 현재 감사 대상은 47개에서 57개로 확장했다. CAD 모듈·어댑터, 4개 CAD 스키마, 패키지 초기화 파일 2개, Python 패키지 정의와 잠금 파일을 추가했다.
- 현재 기록은 `configs/evaluation/e1-v2-candidate-selection.post-cad-v1.json`으로 분리했다. JSON Schema와 레코드 형식은 기존 2.0.0이다.
- 과거 실행의 47개 파일 판정과 `INCOMPLETE_DEPENDENCY_CLOSURE`를 그대로 보존했다.
- 파일 누락·변경은 차단한다. 기존 동결 선택 파일로의 자동 대체는 없다.
- replay 검사는 검증된 현재 기록의 내장 Candidate A를 읽는다. ignored 원시 후보 파일이 없는 상태에서 검증했다.

## 실제 검증

| 검사 | 결과 |
| --- | --- |
| 기존 미보호 의존성·이전 선택 기록 RED | 최초 29건 실패 재현 |
| 초기화 경유 어댑터 추가 RED | 3건 실패 재현 |
| 원시 Candidate A 없는 replay RED | 2건 실패 재현 |
| 의존성·실제 로드·replay 핵심 회귀 | 35 passed |
| 보존된 실행의 실제 재감사와 명시적 검증 | PASS; 후보 비교·탐색·벤치마크 재실행 없음 |
| 전체 Python 검사 | 1919 passed, 1 warning |
| Ruff / Mypy | PASS / PASS |
| 웹 타입 검사·빌드 | PASS |
| 브라우저 E2E | 15 passed |
| 전체 make validate | exit 0, 5553.233초 |

전체 검증 시작은 2026-09-20T07:40:36.444404+00:00, 종료는 2026-09-20T09:13:11.792645+00:00다.
9월 19일의 첫 전체 실행은 1,002개 통과 후 사용자 요청으로 중단됐다. 이 표는 9월 20일에 처음부터 재실행한 별도 완료 결과이며, 두 실행의 통과 수를 합산하지 않는다.
이는 이 커밋의 로컬 검증 결과이며, 원격 CI의 결과나 병합 승인을 대신하지 않는다.

## 증거 보존

동결 설정·연구 결과·기존 v0.1 묶음과 후보 A/B 지표·순위·원본 바이트·기록된 변환은 보존했다.
새 기록은 원본 실행을 재감사한 결과이며, 현재 의존성 바인딩과 그 파생 해시만 갱신했다.
57개 파일 해시가 검증 커밋의 실제 Git blob과 일치한다.

- 동결 선택 SHA-256: `92d3a2f86645a4d0fc33cfc39b769c6d2c4234383c7f132e803c449c7a66f2f3`
- 현재 선택 SHA-256: `1c2650118f16c02ae1085029aae5404f8dc0aa5b2ea46c38c254ee8c6e279d87`
- 현재 기록 SHA-256: `3593d862a23bbbc523af1c0c8c55acc102947150437a424b23ace9c6c41a9176`
- 현재 의존성 목록 SHA-256: `b7ff68fb370fa67db05e27faa22af4828b757cefa4e01b700d8c409a788151e8`

생성 시점의 감사 JSON에는 전체 검증이 pending으로 기록되어 있다.
후속 전체 검증의 최종 상태는 증거 묶음의 `validation-summary.json`과 `execution/make-validate-resume-20260920.json`에 기록한다.

## 적용 범위

`post-cad/v1`은 명시적으로 정한 저장소 입력 검증 범위다. 범용 Python 샌드박스나 별도 feasibility-study 소스 흐름 스캐너를 대체하지 않는다.
후보 성능 개선, 새 후보 선정, 연구 단계 실행, 실물 시험 또는 제조 승인을 수행한 결과가 아니다.
`physical_test=not_tested`, `manufacturing_release=false`, 하중 정격·토크 `null`을 유지한다.

[현재 선택 기록 계약](../e1-current-selection.md)과
[수정 전 감사 결과](e1-post-cad-current-identity-2026-09-19.md)를 함께 참고한다.
실행 로그와 재감사 원본은 로컬 `output/e1-current-audit-repair-evidence-20260920/`에 보존한다.
