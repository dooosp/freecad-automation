# 도면에서 검사 기준을 만들고 결과를 도면에 표시하기

`fcad export-inspection-requirements`는 도면의 명시적 공차를 구매자 검사 기준으로 내보냅니다. 독립 Python 패키지 `incoming-inspection`으로 협력사 측정값을 검토한 다음 `fcad annotate-inspection-svg`로 같은 도면에서 표본별 판정을 확인할 수 있습니다. 두 명령은 베타입니다. 아래 측정 CSV는 시연용 합성 데이터입니다.

## PCB 마운트 플레이트

저장소 루트에서 실행합니다. 첫 명령에는 FreeCAD 런타임이 필요합니다. 기존 도면의 SVG와 JSON 산출물이 있으면 내보내기 단계부터 시작할 수 있습니다. TOML의 소수 자릿수를 보존하려면 Python 3.11 이상 또는 `tomli`가 설치된 Python을 사용하세요. 검사 기준과 검토 결과에는 새 출력 폴더를 사용하세요.

```sh
node bin/fcad.js draw configs/examples/pcb_mount_plate.toml \
  --override configs/overrides/pcb_mount_plate_verified.json

node bin/fcad.js export-inspection-requirements \
  --config configs/examples/pcb_mount_plate.toml \
  --drawing-intent output/pcb_mount_plate_drawing_intent.json \
  --feature-catalog output/pcb_mount_plate_feature_catalog.json \
  --traceability output/pcb_mount_plate_traceability.json \
  --samples S1,S2,S3 --out-dir output/pcb-inspection-spec

PYTHONPATH=packages/incoming-inspection/src python3 -m incoming_inspection review \
  --requirements output/pcb-inspection-spec/requirements.json \
  --mapping packages/incoming-inspection/tests/fixtures/supplier-b.json \
  --measurements tests/fixtures/inspection-bridge/pcb_mount_plate.synthetic.csv \
  --supplier DEMO --lot DEMO-1 --out output/pcb-inspection-review

node bin/fcad.js annotate-inspection-svg \
  --svg output/pcb_mount_plate_drawing.svg \
  --bridge output/pcb-inspection-spec/traceability_bridge.json \
  --review output/pcb-inspection-review/review.json \
  --out output/pcb-inspection-review/annotated.svg --highlight-pass
```

`requirements.json`은 표본별 절대 하한과 상한을 담습니다. 예제의 스탠드오프 높이 `cd-01`은 7.95~8.05 mm, 커넥터 슬롯 위치 `cd-02`는 41.90~42.10 mm입니다. 양쪽 경계를 포함합니다. 명시적인 공차를 확인할 수 없는 치수는 브리지 JSON의 `unresolved_dimensions`에서 이유를 확인할 수 있습니다. 도면 위치가 모호한 검사 항목은 허용 범위가 있어도 위치 바인딩을 비워 둡니다.

공칭값 `target_mm`와 단위가 생략된 수치 공차는 mm입니다. `±0.002 in`처럼 공차에 단위를 명시할 수 있습니다. 인치 도면에서도 한계를 인치 유한소수로 정확히 표시할 수 없는 항목은 mm로 저장합니다. 끼워맞춤은 지름 1~500 mm에서 대조한 구멍·축 공차 등급만 지원합니다. 예를 들어 지름 10 mm의 `K7` 구멍은 9.990~10.005 mm입니다. 지원 등급 밖이거나 구멍·축을 구분할 수 없는 표기는 `unresolved_dimensions`에 기록합니다. [지원 등급과 지름 구간](../src/services/inspection-bridge/verified-fit-scope.json) · [MISUMI 공차표](https://jp.meviy.misumi-ec.com/info/ja/howto/56182/)

`traceability_bridge.json`은 입력 SHA-256, 부품·개정, 특성별 도면 위치를 기록합니다. `binding_provenance`에서 설정과 도면 산출물을 같은 생성 실행에 연결할 수 있는지 확인할 수 있습니다. 이 연결을 증명할 매니페스트가 없는 예전 도면에서는 설정에 명시된 허용 범위만 내보내고 위치를 비웁니다. 주석 명령은 브리지 옆의 원본 `requirements.json`, 검토 파일에 기록된 기준 해시, 실제로 선택한 SVG의 바이트를 대조합니다. 다른 시트나 기준을 전달하면 출력 전에 오류를 반환합니다.

`annotated.svg`와 같은 폴더의 `report.html`에서 결과를 확인합니다. 빨간 표시는 공차 이탈 또는 공급사 판정 불일치, 주황색 점선은 누락 또는 판정 불가입니다. `--highlight-pass`는 정상 표본도 표시합니다. 위치를 찾지 못한 항목은 도면 옆 목록에 표시됩니다. 원래 측정값과 출처 행은 Python 패키지가 만든 `review.html`에서 열 수 있습니다. 현장 승인과 출하는 담당자가 별도로 결정합니다.
