# FreeCAD Automation과 Manufacturing Vision Studio 통합 계획

**목표**　사용자가 한 Studio에서 부품과 설계 개정을 한 번 선택하고, 설계 검토에서 이미지 검사와 판정 이력까지 이어서 확인한다.

**제안**　`freecad-automation`을 통합 저장소로 삼는다. 기존 Studio가 사용자 진입점을 맡고, Vision은 `packages/vision-inspection/`에서 독립적으로 실행할 수 있는 Python 패키지와 React 검사 화면으로 편입한다. FreeCAD에는 이미 공급사 CSV·XLSX 검사성적서를 검토하는 독립 Python 패키지와 설계 검토 화면이 있다. 이미지 검사도 이 구조를 따른다. [공급사 검사 패키지](https://github.com/dooosp/freecad-automation/blob/ef8f4f568abb3e08cfc989626de785fc225ea558/packages/incoming-inspection/README.md) · [Vision 제품 요구사항](../../product/product-spec.md)

**첫 데모**　기준 렌더와 부위 좌표가 확인된 합성 부품 한 종을 사용한다. 설계 검토에서 **이미지 검사**를 열고 정상 이미지와 긁힘 이미지를 비교한다. 검토자가 판정과 사유를 입력하고, 설계 화면에서 같은 검사 건을 다시 연다. 다운로드한 검사 ZIP은 별도의 로컬 환경에서도 검증할 수 있어야 한다.

## 출발점

2026-12-01에 원격 기본 브랜치와 현재 작업본을 대조했다. 아래 커밋은 조사 시점의 기준이다. 구현을 시작할 때 원격이 이동했으면 차이를 읽고 새 기준 커밋을 기록한다.

| 저장소 | 원격 기본 브랜치 | 현재 로컬 작업본 | 이전 시 처리 |
| --- | --- | --- | --- |
| FreeCAD Automation | `master` · `ef8f4f568abb3e08cfc989626de785fc225ea558` | `feat/recent-jobs-quality-status` · `6c35154`, 미커밋 변경 있음 | 원격 기본 브랜치의 공급사 성적서 기능을 포함한다. 로컬 변경은 경로별로 원격과 대조한다. |
| Manufacturing Vision Studio | `main` · `9a1280b553673a08262295ab5e3480c4080c59ce` | `codex/e1-declared-source-dataflow-redesign` · `3ced81c`, 원격 기본 브랜치보다 91커밋 앞서고 미커밋 변경 있음 | 공개된 v0.1 검사 흐름부터 편입한다. E1, 검사 이력, 뷰어, ZIP 처리 등 후속 작업은 출처별로 추적한다. |

## 1. 원본과 이전 범위 고정

- [ ] 원격 커밋을 기준으로 FreeCAD 쪽에 새 통합 작업 트리를 만든다. 두 기존 작업본의 수정 파일, 새 파일, 진행 중인 브랜치와 PR을 목록화한다. 각 항목에 통합할 커밋·패치, 이미 반영된 근거, 또는 후속 작업 위치를 기록한다. 커밋 전 작업은 원래 작업본에 보존한다.
- [ ] 현재 CAD의 호스팅 환경 테스트와 FreeCAD 런타임 테스트, Vision의 `make validate`를 각각 기준 커밋에서 실행한다. 기존 실패가 있다면 재현 조건을 기록한다. 공개 Vision 태그 `v0.1.0`의 커밋은 `cf7b9ac37d0533f656068199d3275410cf8cc2f8`, 당시 검사 ZIP의 SHA-256은 `1d492d942aa061e16399f715255760b0a37a8b91eba85cb7b729626ff9e435e7`이다.
- [ ] **완료 조건**　각 저장소의 기준을 다시 체크아웃할 수 있고, 양쪽 작업본의 변경 사항마다 추적 가능한 처리 내역이 있다. 실제 사용자 데이터는 기준 코드와 별도로 취급한다.

## 2. Vision 패키지와 이력 편입

- [ ] 고정한 Vision 커밋을 `packages/vision-inspection/` 아래에 Git subtree로 편입한다. 원본 커밋 이력을 유지하고 기존 릴리스 태그와 SHA의 대응을 기록한다. Python 모듈명, `mvs-*` 명령, `uv.lock`, 웹 잠금 파일, 스키마, 테스트, 릴리스 증거를 함께 옮긴다.
- [ ] 루트 CI에서 Vision 작업을 호출한다. 패키지 하위의 GitHub Actions 파일은 자동 실행되지 않으므로 Python·웹·브라우저·저장소 위생 검사에 새 작업 경로를 지정한다. 패키지의 `AGENTS.md`도 새 위치와 소유 범위를 반영한다. SQLite·이미지 저장소는 `MVS_DATA_DIR`로 명시한다. 기존 CAD 작업 디렉터리와 Vision 사례 DB는 각 엔진이 소유한다.
- [ ] **완료 조건**　깨끗한 체크아웃에서 `npm run test:ci:hosted`, `make -C packages/vision-inspection validate`가 통과한다. FreeCAD 런타임이 없는 환경에서 Vision 단독 데모가 열리고, 이전 v0.1 ZIP의 파일 해시와 독립 검증 결과가 일치한다.

## 3. 설계 개정과 검사 건을 정확히 연결

| 값 | 통합에서의 의미 |
| --- | --- |
| `part_id`와 `cad_revision` | 첫 데모는 해당 CAD 작업에 저장한 입력 스냅샷의 `config.name`과 `config.product.revision`을 사용한다. 도면번호·파일명·작업 ID는 각각 별도로 다룬다. |
| `case_id`와 `case_revision` | Vision의 검사 건 식별자와 동시 수정 방지 번호다. 같은 설계 개정에 여러 검사 건을 만들 수 있다. |
| 출처와 무결성 | CAD 작업 ID, 원본 CAD manifest 해시, 어댑터 manifest 해시, 뷰에 대응하는 기준 PNG와 부위 좌표를 묶는다. 저장된 파일의 실제 바이트로 해시를 검사한다. |

- [ ] CAD의 `lib/output-manifest.js`와 기존 작업 산출물 조회를 활용해, 지정한 작업에서 Vision의 `freecad-export-adapter-manifest` 규격을 만드는 생산자를 추가한다. 첫 데모에는 같은 형상·시점에서 만든 기준 렌더 1장과 좌표가 확인된 영역을 제공한다. 다른 도면번호를 쓴 공급사 성적서는 명시적 대응이 확인될 때만 같은 부품에 연결한다. [기존 도면 식별 방식](https://github.com/dooosp/freecad-automation/blob/ef8f4f568abb3e08cfc989626de785fc225ea558/src/services/inspection-bridge/export-requirements-service.js#L31-L36) · [Vision 어댑터 규격](../../../schemas/v1/freecad-export-adapter-manifest.schema.json)
- [ ] Vision의 `adapters.py`, `registry.py`, `model.py`, `evidence.py`에서 검증한 렌더와 부위 좌표를 해당 검사 건에 보관한다. 현재 가져오기 경로는 기준 이미지를 등록하고 분석은 기본 데모 좌표를 사용한다. 통합 경로는 새 파이프라인 버전으로 검증된 좌표를 분석·재검증 양쪽에 전달한다. 원본 manifest와 좌표를 포함하는 새 버전의 CAD 연계 증거 패키지를 정의하고, 기존 v1 ZIP은 기존 검증기로 읽는다. [현재 가져오기](../../../src/manufacturing_vision_studio/adapters.py) · [현재 분석 경로](../../../src/manufacturing_vision_studio/registry.py)
- [ ] 생성·연결은 사용자 동작으로만 수행한다. 새 검사 요청에는 재시도용 ID를 부여해 더블클릭이나 응답 유실 후 재시도가 같은 검사 건을 반환하게 한다. Vision SQLite에 CAD 작업 ID·원본 manifest 해시·검사 건 ID를 묶어 기준 이미지 등록과 함께 확정하고, Studio의 이력은 이 연결을 조회한다. 출처·개정·해시가 충돌하면 작업을 중단하고, 부위를 특정할 근거가 부족하면 '부위 미확인'으로 표시한다.
- [ ] **완료 조건**　같은 부품의 A·B 개정을 준비해 A의 결과가 A에서만 열리는지 확인한다. 별도 검사 건 두 개, 같은 요청 재전송, 중간 실패, 바뀐 PNG, 같은 이름에 다른 좌표, 이전 v1 ZIP을 각각 검사한다. 통합 ZIP을 새 데이터 디렉터리에서 검증해 최초 분석과 같은 근거를 복원한다.

## 4. 기존 Studio에서 검사와 이력 열기

- [ ] FreeCAD의 `public/js/studio/studio-surfaces.js`, `studio-shell-routing.js`, `review-workspace.js`에 **이미지 검사** 진입점과 같은 부품·개정의 판정 이력을 추가한다. 기존 React 검사 컴포넌트는 Studio의 작업 영역에 마운트한다. 다른 화면으로 나갈 때 구독과 상태를 정리한다. 직접 열린 검사 건도 서버에서 식별 정보를 재확인한다.
- [ ] 사용자는 기존 `npm run serve` 한 번으로 시작한다. Node 서버는 필요한 시점에 로컬 Vision API를 실행하고 종료 시 함께 정리한다. 같은 주소의 `/api/vision/` 아래에서 허용된 요청을 전달한다. `src/server/local-api-server.js`의 Host·Origin 검사 뒤, 공통 JSON 파서 앞에 등록해 파일 업로드와 다운로드를 스트리밍한다. `If-Match`, 크기 제한, 상태 코드, 이미지·마스크·ZIP URL을 끝까지 보존한다. CAD 내보내기 원본은 서버가 작업 ID로 찾는다. [기존 Studio 서버](https://github.com/dooosp/freecad-automation/blob/ef8f4f568abb3e08cfc989626de785fc225ea558/src/server/local-api-server.js)
- [ ] **완료 조건**　브라우저에서 부품 선택 → 설계 검토 → 이미지 두 장 검사 → 수동 판정 → ZIP 검증 → 이력 다시 열기를 완료한다. 새 데모 건은 판정 대기 상태에서 시작한다. 저장된 판정에서 해당 이미지·마스크·파이프라인 버전·설정 해시를 확인한다. 새로고침·뒤로 가기·다른 부품 전환에서 올바른 건이 열린다. 개정 충돌은 재조회로 복구한다. Vision 서비스가 중지돼도 CAD 도면과 기존 성적서 검토는 열리고, 저장한 검사 이력은 서비스 재시작 후 복원된다.

## 5. 작업 중 기능과 사용자 데이터 이전

- [ ] 1단계 목록에 따라 E1 평가, 개선된 이미지 뷰어·이력·ZIP 기능을 각각 검토 가능한 변경으로 편입한다. E1의 고정 소스 경로와 Git 커밋 검증은 원본 커밋을 기준으로 재현하고, 통합 경로에서 새로 측정한 결과에는 새 실행 정보를 붙인다. 현재 Vision 작업 브랜치에 기록된 E1-full의 판정은 `CALIBRATION_HOLD`이며 최종 시험 실행 건수는 0이다. [E1 평가 기록](../../releases/v0.2.0/E1_HOLD.md)
- [ ] 기존 설치의 데이터 이전은 쓰기를 잠시 멈추고 SQLite 일관성 백업과 `blobs/`, `exports/`를 새 데이터 위치로 복사해 수행한다. 사례·이미지·판정 개수, 참조된 파일 해시, 과거 ZIP 검증 결과를 대조한 뒤 새 위치를 선택한다. 원본은 복구에 쓸 수 있게 보존한다.
- [ ] **완료 조건**　신규 설치와 기존 데이터 복사본에서 같은 사용자 여정을 통과한다. 두 검사 건이 같은 부품·개정에 있어도 사용자가 고른 건의 분석과 판정만 표시된다. 미이관 작업은 원본 위치와 사유를 명시하고, 사용자에게 필요한 기능이 빠져 있으면 전환을 보류한다.

## 6. 기본 진입점 전환과 복구 연습

- [ ] 루트 CI에 통합 브라우저 테스트 `npm run test:studio-vision`을 추가한다. CAD의 `test:ci:hosted`, `test:studio-browser-smoke`, 실제 FreeCAD 환경의 `test:runtime-smoke`, Vision의 `make validate`와 함께 실행한다. 깨끗한 체크아웃에서는 부품 한 종의 보관된 렌더로, FreeCAD 런타임 환경에서는 같은 부품의 렌더 생성부터 확인한다.
- [ ] 통합 테스트에서 공급사 성적서 검토와 이미지 검사 결과를 각각 열어 본다. Vision의 합성 이미지나 검토자 `accept`가 CAD의 실측 증거 개수·제조 준비 판정을 바꾸면 실패다. 반대로 공급사 성적서에 합격이 기록돼 있어도 이미지 검사 건은 검토자의 판정을 별도로 요구한다. [FreeCAD 실측 증거 계약](https://github.com/dooosp/freecad-automation/blob/ef8f4f568abb3e08cfc989626de785fc225ea558/docs/inspection-evidence-contract.md)
- [ ] 통합판에서 판정을 하나 새로 저장한 뒤 이전 CAD 진입점과 기존 Vision 데이터 복사본으로 되돌리는 연습을 한다. 전환 이후 작성한 검사는 통합판 데이터와 해당 버전 검증기로 다시 열 수 있어야 한다. 복구 시 구버전 DB 위로 새 데이터를 덮어쓰지 않는다.
- [ ] **완료 조건**　한 진입점에서 첫 데모와 과거 검사 열람이 가능하고, 장애 시 복구와 양쪽 단독 테스트를 확인했다. 그때 통합판을 기본 데모로 안내한다. 기존 원격 저장소의 보관 처리·이름 변경은 별도 결정으로 남긴다.

**시연 가능한 시점은 4단계, 기존 사용자를 전환할 시점은 6단계다.** 통합이 먼저 해결할 문제는 한 번 선택한 설계 개정을 검사 판정까지 정확하게 따라가는 것이다.
