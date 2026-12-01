import { useState } from "react";
import type { Copy } from "../copy";
import type { CaseSummary, Locale } from "../types";
import type { StudioDesign } from "../studio";
import { StatusPill } from "./StatusPill";

interface CaseRailProps {
  cases: CaseSummary[];
  design?: StudioDesign | null;
  locale: Locale;
  onCreateLinked: () => Promise<void>;
  selectedId: string | null;
  copy: Copy;
  busy: boolean;
  onSelect: (id: string) => void;
  onCreate: (partId: string, revision: string) => Promise<boolean>;
  onCreateDemo: () => Promise<void>;
}

export function CaseRail({
  cases,
  selectedId,
  copy,
  busy,
  onSelect,
  onCreate,
  onCreateDemo,
  design,
  locale,
  onCreateLinked,
}: CaseRailProps) {
  const [showForm, setShowForm] = useState(false);
  const [partId, setPartId] = useState("");
  const [revision, setRevision] = useState("");
  const ko = locale === "ko";

  async function submit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!partId.trim() || !revision.trim()) return;
    if (!await onCreate(partId.trim(), revision.trim())) return;
    setPartId("");
    setRevision("");
    setShowForm(false);
  }

  return (
    <aside className="case-rail" aria-label={copy.cases}>
      <div className="rail-heading">
        <div>
          <p className="section-kicker">{copy.caseRegistry}</p>
          <h2>{copy.cases}</h2>
        </div>
        <span className="case-count" aria-label={`${cases.length} ${copy.casesCount}`}>{cases.length}</span>
      </div>

      {design ? <div className="studio-case-actions">
        <p>{ko ? "같은 부품과 설계 개정의 검사 이력입니다." : "Inspection history for this part and CAD revision."}</p>
        {design.sourceHash ? <button type="button" className="button button-primary button-full"
          disabled={busy} onClick={() => void onCreateLinked()}>
          {ko ? "이 설계에서 검사 건 만들기" : "Create inspection from this design"}
        </button> : <p>{ko ? "이 작업에는 검증된 기준 렌더가 없습니다." : "This job has no qualified reference render."}</p>}
      </div> : <button
        className="button button-secondary button-full"
        type="button"
        onClick={() => setShowForm((value) => !value)}
        aria-expanded={showForm}
      >
        <span aria-hidden="true">＋</span>
        {copy.newCase}
      </button>}

      {showForm ? (
        <form className="new-case-form" onSubmit={submit}>
          <label>
            <span>{copy.partId}</span>
            <input
              value={partId}
              onChange={(event) => setPartId(event.target.value)}
              placeholder="BRACKET-A17"
              autoComplete="off"
              required
            />
          </label>
          <label>
            <span>{copy.revision}</span>
            <input
              value={revision}
              onChange={(event) => setRevision(event.target.value)}
              placeholder="REV-C"
              autoComplete="off"
              required
            />
          </label>
          <button className="button button-primary button-full" disabled={busy} type="submit">
            {busy ? copy.processing : copy.create}
          </button>
        </form>
      ) : null}

      <div className="case-list">
        {cases.map((item) => {
          const id = item.id;
          const selected = id === selectedId;
          return (
            <button
              className={`case-card ${selected ? "is-selected" : ""}`}
              type="button"
              aria-current={selected ? "true" : undefined}
              key={id}
              disabled={busy}
              onClick={() => onSelect(id)}
            >
              <span className="case-card-topline">
                <span className="case-part">{item.part_id}</span>
                {item.status ? <StatusPill status={item.status} copy={copy} /> : <span>R{item.case_revision}</span>}
              </span>
              <span className="case-meta">
                <span>{item.revision}</span>
                <span aria-hidden="true">·</span>
                <span>{id}</span>
              </span>
            </button>
          );
        })}
      </div>

      {cases.length === 0 ? (
        <div className="empty-cases">
          <div className="empty-glyph" aria-hidden="true">◇</div>
          <p>{copy.emptyCases}</p>
        </div>
      ) : null}

      {!design && <button
        className="demo-loader"
        type="button"
        disabled={busy}
        onClick={() => void onCreateDemo()}
      >
        <span aria-hidden="true">↻</span>
        {copy.loadDemo}
      </button>}
    </aside>
  );
}
