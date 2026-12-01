import type { AnalysisResult, HumanDisposition, Locale } from "../types";

export function AnalysisHistory({ analyses, dispositions, selectedId, locale, busy, onSelect }: {
  analyses: AnalysisResult[];
  dispositions: HumanDisposition[];
  selectedId?: string;
  locale: Locale;
  busy: boolean;
  onSelect: (id: string) => void;
}) {
  const ko = locale === "ko";
  return <section className="history-panel" aria-labelledby="history-title">
    <h2 id="history-title">{ko ? "분석·판정 이력" : "Analysis and review history"}</h2>
    {analyses.length ? <>
      <label className="field-label">
        <span>{ko ? "분석 기록" : "Analysis record"}</span>
        <select value={selectedId ?? ""} disabled={busy} onChange={(event) => onSelect(event.target.value)}>
          {analyses.map((item) => <option key={item.analysis_id} value={item.analysis_id}>
            {item.created_at} · {item.verdict} · {item.analysis_id}
          </option>)}
        </select>
      </label>
      <p>{ko ? "선택한 분석에 연결된 판정 기록입니다." : "Reviews bound to the selected analysis."}</p>
      {dispositions.length ? <ol>{dispositions.map((item, index) => <li key={item.disposition_id ?? index}>
        <span className="history-decision">{item.decision}</span> · {item.reviewer}
        <time dateTime={item.created_at}>{item.created_at} · R{item.case_revision ?? "—"}</time>
        <p>{item.note}</p>
      </li>)}</ol> : <p>{ko ? "아직 판정 기록이 없습니다." : "No reviews recorded yet."}</p>}
    </> : <p>{ko ? "선택한 이미지의 분석 기록이 없습니다." : "No analysis for the selected image yet."}</p>}
  </section>;
}
