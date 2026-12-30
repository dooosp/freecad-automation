# 한 저장소에서 CAD와 이미지 검사 사용하기

FreeCAD Automation의 Studio에서 설계 작업과 이미지 검사를 함께 연다. CAD 실행과 파일 생성은 Node CLI와 FreeCAD 런타임이 맡고, 이미지 분석·검토 이력·검사 ZIP은 `packages/vision-inspection/`이 관리한다.

## 시작

루트에서 다음 두 명령을 실행한다. 첫 명령은 잠금 파일로 양쪽 의존성을 설치하고 검사 화면을 빌드한다. 두 번째 명령이 출력한 로컬 주소에서 Studio를 연다.

```sh
npm run setup:studio
npm run serve
```

- 기존 검사 건은 **이미지 검사**에서 연다. 이 흐름은 CAD 실행 파일 없이도 동작한다.
- 실제 CAD부터 시연하려면 FreeCAD 런타임을 설치한 환경에서 `node bin/fcad.js check-runtime`을 실행한다. Studio에서 검사 예제 브래킷을 선택하고 모델 생성 작업을 완료한 뒤 같은 작업의 이미지 검사를 연다. 예제의 부품 ID는 `quality_pass_bracket`, 설계 개정은 `A`다. [예제 설정](../configs/examples/vision_inspection_bracket.toml)
- 지원되는 상단 뷰는 검증된 브래킷 형상과 대응하는 STEP 기준 투영 및 두 구멍의 좌표를 사용한다. 합성 정상·긁힘 이미지를 살펴보고 검토자가 판정과 사유를 기록한 뒤 ZIP을 내려받아 다시 검증한다. 다른 형상에서도 선언된 부품·개정으로 이력을 조회할 수 있다. 형상 대응이 확인된 뷰에만 CAD 부위 좌표를 적용한다.
- 검사 모듈만 개발할 때는 `make -C packages/vision-inspection demo`로 독립 실행할 수 있다. [검사 패키지](../packages/vision-inspection/README.md)

이 통합의 실제 FreeCAD 실행은 macOS에서 검증했다. CAD 기준 파일의 출처를 확인하는 기능은 심볼릭 링크를 따르지 않고 파일을 여는 OS 기능을 사용한다. Windows에서는 이 기능과 과거 E1 연구 재현을 WSL의 Linux 파일시스템에서 실행한다.

## M2 BODY

세로로 촬영한 M2 나사 사진에서 v2.6과 v2.7의 투표수와 경고 여부를 비교한다. v2.6은 외곽선과 중앙부의 명암 변화를 측정한다. v2.7은 고정구를 기준으로 기울기를 보정하고 나사산의 반복 간격, 홈, 머리와 몸통의 경계, 끝부분을 함께 측정한다. 각 모델의 결정 트리 160개 중 결함에 투표한 수를 표시한다. 투표 비율을 불량 확률로 해석하면 안 된다.

### 준비와 사용

[공개 M2 V2 데이터](https://doi.org/10.17632/2y6mcsyrpy.2)를 저장소 밖에 풀고 `BODY`를 `Train`과 `Test`가 있는 폴더로 지정한다. 저장소 루트에서 실행한다.

```sh
npm run setup:studio
export BODY="/absolute/path/to/BODY"
npm run vision:m2:prepare -- "$BODY" --workers 4
npm run vision:m2:verify -- "$BODY"
npm run serve
```

1. **이미지 검사 → 새 케이스**에서 부품 ID와 설계 개정을 입력한다. M2 카메라는 독립 검사 건에서 사용한다. 브래킷 CAD 기준 뷰에는 적용하지 않는다.
2. **M2 나사 비교 → M2 BMP 가져오기**로 원본 사진 한 장을 선택한다. 브라우저에서 1024 × 1280, 24비트 BMP를 무손실 PNG로 바꾼다. 등록된 검사 사진을 선택해도 된다. 원본과 같은 카메라 및 배치인지 직접 확인한다.
3. **선택 사진으로 M2 비교**를 누른다. v2.6은 96표, v2.7은 89표를 **초과**할 때 경고한다. v2.6에서 측정할 수 없으면 보류하고, v2.7만 측정에 실패하면 v2.6 결과와 대체 사용 여부를 보여 준다. v2.6만 경고하면 재검토를 권한다.
4. **검토 의견 기록**에서 검토자, 사진 판정과 근거를 입력한 뒤 JSON을 내려받는다. 파일은 부품·개정·검사 건·이미지와 모델 해시를 담은 개인 검토 메모다. 사진이나 검사 건을 바꾸기 전에 저장한다. 비교와 메모는 기존 분석 이력, 증거 ZIP, 실측 증거와 제조 준비도에 반영되지 않는다.

`prepare`는 Train의 RGB 해시와 분류를 확인하고 1,600장으로 학습한 뒤 400장으로 기준을 정한다. `verify`는 저장된 모델을 새로 읽어 Test 1,000장의 원본 픽셀·분류와 두 모델의 집계 결과를 확인한다. 모델은 `packages/vision-inspection/data/m2-v27.model`에 로컬로 생성된다. `MVS_DATA_DIR`를 쓰는 경우 준비·검증·서버에 같은 절대경로를 사용한다. 모델이 없거나 손상됐다면 로컬에서 다시 준비한다. 원본 데이터, 학습된 모델, 개인 메모는 Git에 올리지 않는다.

### 재현 결과와 한계

[Vision 원본 커밋](https://github.com/dooosp/manufacturing-vision-studio/commit/212fb28571e372ce5595ce7dfbb4132c1d99dd46)에서 [v2.6 기준](../packages/vision-inspection/docs/evaluation/results/vision-m2-v26.json)과 [v2.7 집계](../packages/vision-inspection/docs/evaluation/results/vision-m2.json)를 가져와 재현 결과와 대조했다.

| 원본 사진 1,000장 | v2.6 | v2.7 |
| --- | ---: | ---: |
| 결함 500장 중 경고 | 295 | 357 |
| 결함 사진 중 경고 없이 통과 | 204 | 142 |
| 결함 사진 중 측정 보류 | 1 | 1 |
| 정상 500장 중 오탐 | 24 | 8 |

v2.7은 기존 미탐 76장을 새로 검출했고 기존 검출 14장을 놓쳤다. v2.6만 경고한 33장과 측정 보류 1장을 사람이 다시 본다고 가정하면 결함 128장에는 여전히 경고가 없다. [검토량 모의 계산](../packages/vision-inspection/docs/evaluation/results/review-risk.json)은 실제 검토자의 성공률이나 처리 시간을 측정하지 않는다.

```sh
mkdir -p tmp/codex
npm run --silent vision:m2:study -- "$BODY" --workers 4 --extended > tmp/codex/m2-run.json
shasum -a 256 tmp/codex/m2-run.json
node packages/vision-inspection/docs/evaluation/results/review-risk.mjs
```

OpenCV 4.14.0과 NumPy 2.4.6에서 확장 실행 JSON의 SHA-256은 `da2db8272b992b79faa229c87ae3e98c28a4af26c21b2adec5ec376b816a54d1`이다. 원본과 18종 변형은 같은 사진을 재사용하며 기존 시험 오류가 모델 개선에 쓰였다. 데이터에는 사진별 정답만 있다. 결함 위치, 다른 촬영 환경의 성능, 현장 합격 판정은 검증하지 않았다.

## 기존 사례와 평가 결과

새 Studio의 기본 저장 위치는 `packages/vision-inspection/data/`다. 다른 로컬 저장소를 사용하려면 Studio를 시작하기 전에 `MVS_DATA_DIR`를 그 디렉터리의 절대경로로 지정한다. SQLite, 원본 이미지와 ZIP은 로컬 데이터로 관리한다. 다른 컴퓨터로 옮길 때는 코드와 함께 데이터 복사본도 가져온다. [레지스트리 이전과 검증](../packages/vision-inspection/docs/local-registry-migration.md)

공개 v0.1 검사 ZIP과 E1 평가 기록은 패키지에 포함되어 있다. E1의 과거 검증에 필요한 원본 Git 커밋도 FreeCAD 이력에 보존했다. 커밋 이력이 모두 있는 체크아웃에서 아래 명령을 실행하면 FreeCAD 저장소의 객체로 원래의 검증 환경을 구성한다. E1-full의 기록은 보정 단계의 오탐 기준 초과에 따른 `CALIBRATION_HOLD`이며, 최종 시험 실행 건수는 0이다. [E1 평가 결정](../packages/vision-inspection/docs/releases/v0.2.0/E1_HOLD.md)

```sh
make -C packages/vision-inspection verify-e1-history
```

원본 상태에서 연구 단계를 이어가려면 `prepare-e1-study`로 이 저장소 안에 해당 버전의 작업 디렉터리를 만든다. [E1 연구 실행 안내](../packages/vision-inspection/docs/evaluation/e1-feasibility-study.md)

## 개발 검증

- `npm run test:studio-vision`은 CAD와 Vision의 인계 및 브라우저 흐름을 검사한다. 처음 브라우저를 준비할 때는 `npm --prefix packages/vision-inspection/web exec -- playwright install chromium`을 실행한다.
- `npm run test:ci:hosted`와 `make -C packages/vision-inspection validate`는 각 엔진의 검증을 실행한다.
- `npm run test:runtime-smoke`는 실제 FreeCAD 런타임에서 CAD 기능을 확인한다. 합성 이미지 판정은 CAD의 실측 증거와 제조 준비도 판정에 독립적으로 기록된다.

## 통합 시 보존한 이력

| 원본 기록 | FreeCAD 저장소에 보존된 커밋 |
| --- | --- |
| 공개 Vision `main`과 v0.1 릴리스 | `9a1280b553673a08262295ab5e3480c4080c59ce`, `cf7b9ac37d0533f656068199d3275410cf8cc2f8` |
| E1 개발 기준과 통합 당시 작업본 변경 | `3ced81cd94edf1f15f80ce140eab59a267867b17`, 통합 커밋 `8f8d15b` |
| E1 출처 검증 및 후속 공개 실험의 원래 트리 | `932fd7c283514cc3a11415281a9357c665a686c6`, `cac834e6c0b693238d84f79db09fd9a23c8eedbe`, `f973f99d727766e43726f004a7c1be85a35b311f` |

과거 트리는 `git show <커밋>:<원래 경로>`로 열 수 있다. 통합 시의 로컬 전용 브랜치, 작업본 패치와 미추적 파일은 해당 컴퓨터의 `local/repository-recovery/`에 별도로 보관했다. 그 폴더의 복구 안내와 해시 목록은 개인 데이터를 다른 컴퓨터로 옮길 때 사용한다.
