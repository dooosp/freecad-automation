import { useEffect, useRef, useState } from "react";
import { ApiError, api } from "./api";
import { m2Png } from "./m2";
import { getCopy } from "./copy";
import { AppHeader } from "./components/AppHeader";
import { CaseRail } from "./components/CaseRail";
import { DispositionPanel } from "./components/DispositionPanel";
import { EvidencePanel } from "./components/EvidencePanel";
import { BundlePanel, type VerifiedBundle } from "./components/BundlePanel";
import { AnalysisHistory } from "./components/AnalysisHistory";
import {
  EvaluationWorkspace,
  type EvaluationLoadState,
} from "./components/EvaluationWorkspace";
import { InspectionWorkspace } from "./components/InspectionWorkspace";
import { completeCreate, pendingCreateId, rememberedCase, routeId, selectStudioCase, studioReturnHref, type StudioSession } from "./studio";
import type {
  AppSurface,
  CaseSummary,
  Decision,
  E1EvaluationSnapshot,
  EvaluationProfile,
  InspectionCase,
  Locale,
} from "./types";

type Operation = "loading" | "create" | "upload" | "analyze" | "disposition" | "export" | "verify" | null;

function caseIdentity(item: InspectionCase): string {
  return item.id || item.case_id || "";
}

export function App({ studio }: { studio?: StudioSession }) {
  const design = studio?.design;
  const [locale, setLocale] = useState<Locale>(studio?.initialLocale ?? "en");
  const [activeSurface, setActiveSurface] = useState<AppSurface>("inspection");
  const [cases, setCases] = useState<CaseSummary[]>([]);
  const [selectedCase, setSelectedCase] = useState<InspectionCase | null>(null);
  const selectedId = selectedCase?.id ?? null;
  const [operation, setOperation] = useState<Operation>("loading");
  const [connected, setConnected] = useState(false);
  const [selectedImageId, setSelectedImageId] = useState<string | null>(null);
  const [selectedAnalysisId, setSelectedAnalysisId] = useState<string | null>(null);
  const [conflictCaseId, setConflictCaseId] = useState<string | null>(null);
  const [exportedBundle, setExportedBundle] = useState<VerifiedBundle | null>(null);
  const [showOverlay, setShowOverlay] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [evaluation, setEvaluation] = useState<E1EvaluationSnapshot | null>(null);
  const [evaluationProfile, setEvaluationProfile] = useState<EvaluationProfile>("mini");
  const [evaluationState, setEvaluationState] = useState<EvaluationLoadState>("idle");
  const [evaluationError, setEvaluationError] = useState<string | null>(null);
  const started = useRef(false);
  const working = useRef(false);
  const evaluationRequestId = useRef(0);
  const copy = getCopy(locale);

  const imageId = selectedCase?.inspection_images.find((item) => item.id === selectedImageId)?.id
    ?? selectedCase?.analysis?.inspection_image_id ?? selectedCase?.inspection_images[0]?.id;
  const imageAnalyses = (selectedCase?.analyses ?? (selectedCase?.analysis ? [selectedCase.analysis] : []))
    .filter((item) => item.inspection_image_id === imageId);
  const activeAnalysis = imageAnalyses.find((item) => item.analysis_id === selectedAnalysisId)
    ?? imageAnalyses.at(-1) ?? null;
  const analysisDispositions = (selectedCase?.dispositions ?? (selectedCase?.disposition ? [selectedCase.disposition] : []))
    .filter((item) => item.analysis_id === activeAnalysis?.analysis_id);
  const viewedCase = selectedCase ? {
    ...selectedCase, analysis: activeAnalysis, disposition: analysisDispositions.at(-1) ?? null,
  } : null;
  const conflict = Boolean(selectedCase && conflictCaseId === caseIdentity(selectedCase));
  const ko = locale === "ko";

  function showCase(item: InspectionCase, replaceLocation = false) {
    replaceCase(item);
    if (studio) selectStudioCase(item.id, design ?? null, replaceLocation);
    setSelectedImageId(null);
    setSelectedAnalysisId(null);
    setError(null);
    setNotice(null);
  }

  async function selectCase(id: string) {
    if (working.current) return;
    setSelectedCase(null);
    const item = await perform("loading", () => api.getCase(id, design));
    if (item) showCase(item);
  }

  function selectImage(id: string) {
    setSelectedImageId(id);
    setSelectedAnalysisId(null);
  }

  useEffect(() => {
    document.documentElement.lang = locale;
  }, [locale]);

  useEffect(() => {
    if (started.current) return;
    started.current = true;
    void reconnect();
  }, []);

  async function reconnect() {
    await perform("loading", async () => {
      const [health, existingCases] = await Promise.all([api.health(), design ? api.listDesignCases(design) : api.listCases()]);
      if (health.status !== "ok" && health.status !== "healthy") throw new Error("Local API is not ready");
      setConnected(true);
      setCases(existingCases);
      const explicit = studio ? routeId("case") : null;
      const previous = design ? rememberedCase(design) : null;
      const remembered = existingCases.some((item) => item.id === previous) ? previous : null;
      const id = explicit ?? selectedId ?? remembered ?? ((!design || existingCases.length === 1) ? existingCases[0]?.id : null);
      setSelectedCase(null);
      if (id) showCase(await api.getCase(id, design), true);
    });
  }

  async function refreshCase() {
    if (!selectedCase) return;
    const updated = await perform("loading", () => api.getCase(caseIdentity(selectedCase), design));
    if (updated) {
      replaceCase(updated);
      setConflictCaseId(null);
      setNotice(ko ? "최신 상태를 불러왔습니다. 내용을 검토한 뒤 다시 제출하세요." : "Latest case loaded. Review the evidence before submitting again.");
    }
  }

  function replaceCase(nextCase: InspectionCase) {
    const id = caseIdentity(nextCase);
    setCases((current) => {
      const exists = current.some((item) => item.id === id);
      return exists
        ? current.map((item) => (item.id === id ? nextCase : item))
        : [nextCase, ...current];
    });
    setSelectedCase(nextCase);
    setConnected(true);
  }

  async function perform<T>(nextOperation: Exclude<Operation, null>, action: () => Promise<T>): Promise<T | null> {
    if (working.current) return null;
    working.current = true;
    setOperation(nextOperation);
    setError(null);
    setNotice(null);
    try {
      return await action();
    } catch (cause) {
      setError(cause instanceof ApiError && cause.code === "M2_MODEL_UNAVAILABLE"
        ? (ko
          ? 'M2 모델 준비가 필요합니다. BODY 폴더를 지정한 뒤 npm run vision:m2:prepare -- "$BODY" 명령을 실행하세요.'
          : cause.message)
        : cause instanceof Error ? cause.message : "Unknown local operation failure");
      if (cause instanceof ApiError && cause.code === "REVISION_MISMATCH" && selectedCase) {
        setConflictCaseId(caseIdentity(selectedCase));
      }
      if (cause instanceof TypeError || (cause instanceof ApiError && cause.status === 503)) setConnected(false);
      return null;
    } finally {
      working.current = false;
      setOperation(null);
    }
  }

  async function createCase(partId: string, revision: string) {
    if (design) return false;
    const created = await perform("create", () => api.createCase(partId, revision));
    if (created) showCase(created);
    return Boolean(created);
  }

  async function createDemo() {
    if (design) return;
    const demo = await perform("create", api.createDemo);
    if (demo) showCase(demo);
  }

  async function createLinkedCase() {
    if (!design?.sourceHash) return;
    const created = await perform("create", () => api.createStudioCase(design, pendingCreateId(design), locale));
    if (created) {
      showCase(created);
      completeCreate(design);
    }
  }

  async function uploadReference(file: File) {
    if (!selectedCase || conflict) return;
    const updated = await perform("upload", () =>
      api.uploadReference(caseIdentity(selectedCase), selectedCase.case_revision ?? 1, file, design),
    );
    if (updated) replaceCase(updated);
  }

  async function uploadInspection(file: File, nativeM2 = false) {
    if (!selectedCase || conflict) return;
    const updated = await perform("upload", async () => {
      const image = nativeM2 ? await m2Png(file, ko) : file;
      return api.uploadInspection(caseIdentity(selectedCase), selectedCase.case_revision ?? 1, image, design);
    });
    if (updated) {
      replaceCase(updated);
      const newImage = updated.inspection_images.find((item) => !selectedCase.inspection_images.some((old) => old.id === item.id));
      if (newImage) selectImage(newImage.id);
    }
  }

  async function analyze() {
    if (!selectedCase || !imageId || conflict) return;
    const updated = await perform("analyze", () =>
      api.analyze(caseIdentity(selectedCase), selectedCase.case_revision ?? 1, imageId, design),
    );
    if (updated) {
      replaceCase(updated);
      setSelectedImageId(imageId);
      setSelectedAnalysisId(null);
      setShowOverlay(true);
    }
  }

  async function recordDisposition(decision: Decision, reviewer: string, note: string) {
    if (!selectedCase || !activeAnalysis || conflict) return;
    const updated = await perform("disposition", () =>
      api.disposition(
        caseIdentity(selectedCase),
        selectedCase.case_revision ?? 1,
        activeAnalysis.analysis_id,
        decision,
        reviewer,
        note,
        design,
      ),
    );
    if (updated) replaceCase(updated);
  }

  async function exportAndVerify() {
    if (!selectedCase || conflict) return;
    setExportedBundle(null);
    const exported = await perform("export", async () => {
      const bundle = await api.exportEvidence(caseIdentity(selectedCase), selectedCase.case_revision ?? 1);
      const blob = await api.downloadEvidence(bundle.download_url);
      const verification = await api.verifyEvidenceFile(new File([blob], "evidence-bundle.zip", { type: "application/zip" }), {
        partId: selectedCase.part_id, revision: selectedCase.revision,
      });
      if (verification.bundle_sha256 !== bundle.bundle_sha256
          || verification.case_id !== caseIdentity(selectedCase)
          || verification.case_revision !== selectedCase.case_revision) {
        throw new Error("Export identity or hash mismatch; bundle was not published for download");
      }
      const refreshed = await api.getCase(caseIdentity(selectedCase), design);
      replaceCase(refreshed);
      return { blob, verification, filename: `${verification.bundle_id}.zip` };
    });
    if (exported) {
      setExportedBundle(exported);
      setNotice(`${copy.captured} · SHA-256 ${exported.verification.bundle_sha256}`);
    }
  }

  async function loadEvaluation(profile: EvaluationProfile = evaluationProfile) {
    const requestId = evaluationRequestId.current + 1;
    evaluationRequestId.current = requestId;
    setEvaluationProfile(profile);
    setEvaluationState("loading");
    setEvaluationError(null);
    try {
      const latest = await api.getLatestEvaluation(profile);
      if (requestId !== evaluationRequestId.current) return;
      setEvaluation(latest);
      setEvaluationState(latest ? "ready" : "empty");
    } catch (cause) {
      if (requestId !== evaluationRequestId.current) return;
      setEvaluation(null);
      if (cause instanceof ApiError && cause.status === 404) {
        setEvaluationState("empty");
        return;
      }
      setEvaluationError(cause instanceof Error ? cause.message : "Unable to read E1 evaluation");
      setEvaluationState("error");
    }
  }

  function selectSurface(surface: AppSurface) {
    setActiveSurface(surface);
    if (surface === "evaluation" && evaluationState === "idle") {
      void loadEvaluation();
    }
  }

  const busy = operation !== null;
  const bundlePanel = <BundlePanel key={selectedId ?? "unselected"} locale={locale} busy={busy}
    exported={exportedBundle?.verification.case_id === selectedCase?.id ? exportedBundle : null}
    onVerify={(file) => perform("verify", () => api.verifyEvidenceFile(file, design ? {partId: design.partId, revision: design.revision} : undefined))} />;

  return (
    <div className="app-shell">
      {studio && <nav className="studio-context" aria-label="CAD Studio">
        <a href={studioReturnHref(design?.jobId ?? null)}>{design
          ? (ko ? "← 설계 검토로 돌아가기" : "← Return to design review")
          : (ko ? "← CAD Studio로 돌아가기" : "← Return to CAD Studio")}</a>
        {design ? <strong>{design.partId} · {design.revision}</strong> :
          <span>{ko ? "독립 이미지 검사" : "Standalone image inspection"}</span>}
      </nav>}
      <AppHeader
        locale={locale}
        copy={copy}
        connected={connected}
        activeSurface={activeSurface}
        onLocaleChange={(next) => { setLocale(next); studio?.persistLocale(next); }}
        onSurfaceChange={selectSurface}
      />

      <>
        <div
          id="inspection-panel"
          className="app-layout"
          role="tabpanel"
          aria-labelledby="inspection-tab"
          hidden={activeSurface !== "inspection"}
        >
          <CaseRail
            cases={cases}
            selectedId={selectedId}
            copy={copy}
            busy={busy}
            onSelect={selectCase}
            onCreate={createCase}
            onCreateDemo={createDemo}
            design={design}
            locale={locale}
            onCreateLinked={createLinkedCase}
          />

          <main
            id={activeSurface === "inspection" ? "main-content" : "inspection-main-content"}
            className="main-content"
          >
            <div className="workflow-toolbar">
              {!connected ? <button className="button button-secondary" type="button" disabled={busy} onClick={() => void reconnect()}>
                {ko ? "로컬 API 다시 연결" : "Reconnect to local API"}
              </button> : null}
              {selectedCase ? <button className="button button-secondary" type="button" disabled={busy} onClick={() => void refreshCase()}>
                {ko ? "케이스 새로고침" : "Refresh case"}
              </button> : null}
            </div>
            {conflict ? <p className="boundary-note">{ko ? "케이스가 변경되었습니다. 새로고침 후 증거를 다시 검토하세요." : "The case changed. Refresh and review the evidence before another write."}</p> : null}
            {error ? (
              <div className="alert alert-error" role="alert">
                <span aria-hidden="true">!</span>
                <div><strong>{copy.safeFailure}</strong><p>{error}</p></div>
                <button type="button" aria-label={copy.dismissError} onClick={() => setError(null)}>×</button>
              </div>
            ) : null}
            {notice ? (
              <div className="alert alert-success" role="status">
                <span aria-hidden="true">✓</span>
                <p>{notice}</p>
                <button type="button" aria-label={copy.dismissNotice} onClick={() => setNotice(null)}>×</button>
              </div>
            ) : null}

            {viewedCase ? (
              <div className="workspace-grid">
                <div>
                <InspectionWorkspace
                  inspectionCase={viewedCase}
                  locale={locale}
                  selectedImageId={imageId}
                  onImageSelect={selectImage}
                  copy={copy}
                  busy={busy || conflict}
                  showOverlay={showOverlay}
                  onOverlayChange={setShowOverlay}
                  onAnalyze={analyze}
                  onUploadReference={uploadReference}
                  onUploadInspection={uploadInspection}
                  onImportM2={(file) => uploadInspection(file, true)}
                  onCompareM2={(image) => perform("analyze", () => api.compareM2(viewedCase, image))}
                />
                <AnalysisHistory analyses={imageAnalyses} dispositions={analysisDispositions}
                  selectedId={activeAnalysis?.analysis_id} locale={locale} busy={busy}
                  onSelect={setSelectedAnalysisId} />
                </div>
                <div className="side-column">
                  <EvidencePanel inspectionCase={viewedCase} copy={copy} selectedImageId={imageId} />
                  {(design || viewedCase.cadReference) && <section className="side-panel" aria-label={ko ? "CAD 기준 출처" : "CAD reference source"}>
                    <h2>{ko ? "CAD 기준 출처" : "CAD reference source"}</h2>
                    {viewedCase.cadReference ? <dl className="bundle-details">
                      <div><dt>{ko ? "출처" : "Origin"}</dt><dd>{viewedCase.cadReference.origin === "tracked_job"
                        ? (ko ? "추적된 CAD 작업" : "Tracked CAD job")
                        : (ko ? "검증된 ZIP 복사본" : "Verified ZIP copy")}</dd></div>
                      <div><dt>{ko ? "원본 CAD 작업" : "Source CAD job"}</dt><dd>{viewedCase.cadReference.jobId}</dd></div>
                      <div><dt>{ko ? "원본 매니페스트 SHA-256" : "Source manifest SHA-256"}</dt><dd>{viewedCase.cadReference.sourceHash}</dd></div>
                      <div><dt>{ko ? "부위 좌표 SHA-256" : "Feature map SHA-256"}</dt><dd>{viewedCase.cadReference.featureHash}</dd></div>
                    </dl> : <p>{ko ? "이 개정에 저장된 독립 검사 건입니다. CAD 작업 출처가 기록되지 않았습니다." : "An independent case for this design revision. No CAD source job was recorded."}</p>}
                  </section>}
                  <DispositionPanel
                    key={`${viewedCase.id}:${activeAnalysis?.analysis_id ?? imageId}`}
                    current={viewedCase.disposition}
                    copy={copy}
                    disabled={busy || conflict || !activeAnalysis}
                    exportDisabled={busy || conflict}
                    exporting={operation === "export"}
                    onSubmit={recordDisposition}
                    onExport={exportAndVerify}
                  />
                  {bundlePanel}
                </div>
              </div>
            ) : (
              <>
              <section className="empty-workspace">
                <div className="empty-workspace-mark" aria-hidden="true">◇</div>
                <h2>{copy.openCase}</h2>
                <p>{copy.selectCase}</p>
                {!design && <button className="button button-primary" type="button" disabled={busy} onClick={() => void createDemo()}>
                  {copy.loadDemo}
                </button>}
              </section>
              {bundlePanel}
              </>
            )}
          </main>
        </div>
        <div
          id="evaluation-panel"
          role="tabpanel"
          aria-labelledby="evaluation-tab"
          hidden={activeSurface !== "evaluation"}
        >
          <main
            id={activeSurface === "evaluation" ? "main-content" : "evaluation-main-content"}
            className="evaluation-main"
          >
            <EvaluationWorkspace
              copy={copy}
              locale={locale}
              snapshot={evaluation}
              profile={evaluationProfile}
              state={evaluationState}
              error={evaluationError}
              onRefresh={loadEvaluation}
              onProfileChange={loadEvaluation}
            />
          </main>
        </div>
      </>

      <footer className="app-footer">
        <span>{copy.footerTarget}</span>
        <span>{copy.footerContract}</span>
        <span>{copy.footerBoundary}</span>
      </footer>
    </div>
  );
}
