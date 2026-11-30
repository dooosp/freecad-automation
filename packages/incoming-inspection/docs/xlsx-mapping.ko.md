# XLSX 입력과 열 매핑

시제품 패키지 버전은 `0.2.0a1`입니다. 패키지 디렉터리에서 실행합니다. 검사에는 Python 3.9 이상과 표준 라이브러리만 필요합니다. 아래 두 워크북은 합성 예제입니다.

| 예제 | 시트와 헤더 | 확인할 원본 |
| --- | --- | --- |
| [다단 한글 양식](../tests/fixtures/supplier-grouped.synthetic.xlsx) | `측정 기록` 시트, 3행부터 두 줄. 그룹 헤더와 부품·개정·로트 셀이 병합되어 있습니다. | 실제 6·8·10행의 측정값, 8행의 공급사 판정 불일치. [열 매핑](../tests/fixtures/supplier-grouped.synthetic.mapping.json) |
| [영문 인치 양식](../tests/fixtures/supplier-inch.synthetic.xlsx) | `Readings` 시트, 6행에 한 줄. | 실제 7·11행의 인치 측정값과 누락 표본 S3. [열 매핑](../tests/fixtures/supplier-b.json) |

```sh
export PYTHONPATH=src
python3 -m incoming_inspection review \
  --requirements tests/fixtures/requirements.json \
  --mapping tests/fixtures/supplier-grouped.synthetic.mapping.json \
  --measurements tests/fixtures/supplier-grouped.synthetic.xlsx \
  --sheet '측정 기록' --header-row 3 --header-depth 2 \
  --supplier SYN --lot L42 --out grouped-review
```

시트가 여러 개면 이름을 지정합니다. `--header-row`와 `--header-depth`의 기본값은 각각 1입니다. 다단 헤더에서는 `측정 / 실측값`처럼 그룹과 열 이름을 조합합니다. 판정에는 셀에 저장된 수치를 사용합니다. 수식이나 Excel 오류 셀, 의미가 모호한 병합을 발견하면 해당 입력을 처리할 수 없다는 오류를 반환합니다. 샘플마다 하나의 행과 측정값이 있는 표를 사용하세요.

`review.html`에서 원본 시트와 행을 확인할 수 있습니다. `inputs/measurements.xlsx`에는 제출받은 원본 바이트가 보관됩니다. 수정본은 같은 선택 조건으로 새 폴더에서 검토한 뒤 `python3 -m incoming_inspection diff grouped-review/review.json revised-review/review.json --out changes`로 비교합니다.

## 로컬 AI로 새 열 매핑 제안받기

로컬 가중치를 실행하는 모델 서버가 필요합니다. 서버는 OpenAI 호환 `/v1/chat/completions`와 JSON Schema 형식의 구조화 응답을 지원해야 합니다. 서버를 이 컴퓨터의 루프백 주소에 바인딩하고 모델의 정확한 ID를 사용하세요. 아래 예시 주소와 ID는 실행 환경에 맞게 바꿉니다.

```sh
python3 -m incoming_inspection suggest-mapping \
  --measurements tests/fixtures/supplier-grouped.synthetic.xlsx \
  --sheet '측정 기록' --header-row 3 --header-depth 2 \
  --endpoint http://127.0.0.1:8080/v1 --model YOUR_LOCAL_MODEL_ID \
  --out draft.json
```

한 번 호출할 때 선택한 헤더를 포함해 최대 10행의 내용만 모델에 전달합니다. 초안에는 모델 ID, 시트·헤더, 제안 값과 확인이 필요한 항목이 기록됩니다. `draft.json`의 `mapping`을 열어 각 역할이 실제 헤더와 맞는지 확인하고 모호하거나 빠진 열을 직접 수정합니다. 확인을 마친 다음 새 매핑 파일을 저장합니다.

```sh
python3 -m incoming_inspection confirm-mapping \
  --draft draft.json --measurements tests/fixtures/supplier-grouped.synthetic.xlsx \
  --sheet '측정 기록' --header-row 3 --header-depth 2 \
  --confirm --out supplier-mapping.json
```

이후 같은 양식의 모든 로트에 `review --mapping supplier-mapping.json`을 사용합니다. 확인·검토·수정본 비교는 모델 서버를 종료한 상태에서도 실행됩니다. CSV에도 같은 초안·확인 절차를 사용하며 시트·헤더 옵션은 XLSX에만 적용합니다.
