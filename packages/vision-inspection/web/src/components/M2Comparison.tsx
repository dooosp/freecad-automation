import { useState } from "react";
import type { M2Result } from "../m2";
import type { ImageArtifact, Locale } from "../types";
import "./m2.css";

type Props = {
  image?: ImageArtifact;
  caseRevision?: number;
  locale: Locale;
  busy: boolean;
  onImport: (file: File) => Promise<void>;
  onCompare: (image: ImageArtifact) => Promise<M2Result | null>;
};

function ReviewNote({ result, ko }: { result: M2Result; ko: boolean }) {
  const [reviewer, setReviewer] = useState("");
  const [decision, setDecision] = useState("");
  const [reason, setReason] = useState("");
  const ready = decision && reviewer.trim() && reason.trim();

  function download() {
    if (!ready) return;
    const note = {
      comparison: result,
      review: { reviewer: reviewer.trim(), decision, reason: reason.trim(), recorded_at: new Date().toISOString() },
    };
    const link = document.createElement("a");
    const url = URL.createObjectURL(new Blob([JSON.stringify(note, null, 2)], { type: "application/json" }));
    link.href = url;
    link.download = `m2-review-${result.image_id}.json`;
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  return <details className="m2-note">
    <summary>{ko ? "검토 의견 기록" : "Record photo review"}</summary>
    <label className="field-label">{ko ? "M2 검토자" : "M2 reviewer"}
      <input value={reviewer} onChange={(e) => setReviewer(e.target.value)} maxLength={128} autoComplete="off" />
    </label>
    <label className="field-label">{ko ? "사진 판정" : "Photo assessment"}
      <select aria-label={ko ? "사진 판정" : "Photo assessment"} value={decision} onChange={(e) => setDecision(e.target.value)}>
        <option value="">{ko ? "판정 선택" : "Choose an assessment"}</option>
        <option value="suspected_defect">{ko ? "결함 의심" : "Suspected defect"}</option>
        <option value="no_visible_defect">{ko ? "육안상 결함 없음" : "No visible defect"}</option>
        <option value="needs_review">{ko ? "추가 검토" : "Needs review"}</option>
        <option value="model_error">{ko ? "모델 오류" : "Model error"}</option>
      </select>
    </label>
    <label className="field-label">{ko ? "사진 판정 근거" : "Photo review reason"}
      <textarea rows={2} maxLength={2000} value={reason} onChange={(e) => setReason(e.target.value)} />
    </label>
    <button className="button button-secondary" type="button" disabled={!ready} onClick={download}>
      {ko ? "검토 메모 JSON 다운로드" : "Download review note (JSON)"}
    </button>
  </details>;
}

function Comparison({ image, locale, busy, onCompare }: Omit<Props, "onImport">) {
  const ko = locale === "ko";
  const [result, setResult] = useState<M2Result | null>(null);
  if (!image || image.width !== 1024 || image.height !== 1280) return null;

  const labels = ko ? {
    alert: "이상 신호 · 검토 필요", second_look: "v2.6만 경고 · 재검토 권장",
    needs_review: "측정 불가 · 자동 판정 보류", no_alert: "경고 없음 · 육안 확인 필요",
  } : {
    alert: "Alert · review required", second_look: "Only v2.6 alerted · take a second look",
    needs_review: "Unmeasurable · decision withheld", no_alert: "No alert · inspect manually",
  };
  return <>
    <button className="button button-secondary" type="button" disabled={busy} onClick={async () => {
      setResult(null);
      setResult(await onCompare(image));
    }}>
      {ko ? "선택 사진으로 M2 비교" : "Compare selected M2 photo"}
    </button>
    {result && <div className="m2-result" role="status">
      <strong data-route={result.route}>{labels[result.route]}</strong>
      {result.fallback && <span>{ko ? "v2.7 측정 실패로 v2.6 결과를 유지했습니다." : "v2.7 unavailable. Retained the v2.6 decision."}</span>}
      {(["v26", "v27"] as const).map((version) => {
        const votes = result[`${version}_votes`], limit = result[`${version}_cutoff`];
        return <div key={version} className="m2-votes">
          <b>{version === "v26" ? "v2.6" : "v2.7"}</b>
          <div className="score-bar" aria-hidden="true">
            <span style={{ width: `${(votes ?? 0) / 160 * 100}%` }} />
            <i style={{ left: `${limit / 160 * 100}%` }} />
          </div>
          <span>{votes === null ? "—" : `${votes} / 160`} · {ko ? `${limit}표 초과 시 경고` : `alert above ${limit} votes`}</span>
        </div>;
      })}
      <details>
        <summary>{ko ? "비교 근거" : "Comparison details"}</summary>
        <p>{image.filename} · {result.protocol}</p>
        <p>{ko ? "모델 및 설정" : "Models and settings"} SHA-256 · {result.configuration_sha256}</p>
        <p>RGB SHA-256 · {result.pixel_sha256}</p>
      </details>
      <ReviewNote result={result} ko={ko} />
    </div>}
  </>;
}

export function M2Comparison(props: Props) {
  const ko = props.locale === "ko";
  return <details className="m2-panel">
    <summary>{ko ? "M2 나사 비교" : "M2 screw comparison"} · v2.6 / v2.7</summary>
    <p>{ko
      ? "M2 BODY 전용입니다. 원본 BMP를 PNG로 변환해 추가하거나 1024 × 1280 검사 사진을 선택하세요. 기준 사진 없이 비교할 수 있습니다."
      : "For the upright M2 BODY camera. Import a native BMP as PNG or select a 1024 × 1280 inspection photo. No reference needed."}</p>
    <div className="m2-controls">
      <label className={`button button-quiet upload-button ${props.busy ? "is-disabled" : ""}`}>
        {ko ? "M2 BMP 가져오기" : "Import M2 BMP"}
        <input type="file" accept=".bmp,image/bmp" disabled={props.busy} onChange={(event) => {
          const file = event.target.files?.[0];
          event.target.value = "";
          if (file) void props.onImport(file);
        }} />
      </label>
      <Comparison key={`${props.caseRevision}:${props.image?.id}:${props.image?.sha256}`} {...props} />
    </div>
    <p>{ko
      ? "사진 단위의 검토 참고용입니다. 결함 위치나 합격 여부를 확정하지 않으며 비교 결과는 판정 이력과 증거 ZIP에 저장되지 않습니다."
      : "Image-level guidance only. No defect location or part acceptance. This preview stays outside the decision history and evidence ZIP."}</p>
  </details>;
}
