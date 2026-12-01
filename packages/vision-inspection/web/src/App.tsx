import { useEffect, useMemo, useRef, useState } from "react";
import { ApiError, api } from "./api";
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
import type {
  AppSurface,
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

export function App() {
  const [locale, setLocale] = useState<Locale>("en");
  const [activeSurface, setActiveSurface] = useState<AppSurface>("inspection");
  const [cases, setCases] = useState<InspectionCase[]>([]);
  const [selectedId, setSelectedId] = useState<string | null>(null);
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
  const evaluationRequestId = useRef(0);
  const copy = getCopy(locale);

  const selectedCase = useMemo(
    () => cases.find((item) => caseIdentity(item) === selectedId) ?? cases[0] ?? null,
    [cases, selectedId],
  );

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

  function selectCase(id: string) {
    setSelectedId(id);
    setSelectedImageId(null);
    setSelectedAnalysisId(null);
    setError(null);
    setNotice(null);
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
      const [health, existingCases] = await Promise.all([api.health(), api.listCases()]);
      if (health.status !== "ok" && health.status !== "healthy") throw new Error("Local API is not ready");
      setConnected(true);
      setCases(existingCases);
      setSelectedId((current) => existingCases.some((item) => caseIdentity(item) === current)
        ? current : existingCases[0] ? caseIdentity(existingCases[0]) : null);
    });
  }

  async function refreshCase() {
    if (!selectedCase) return;
    const updated = await perform("loading", () => api.getCase(caseIdentity(selectedCase)));
    if (updated) {
      replaceCase(updated);
      setConflictCaseId(null);
      setNotice(ko ? "최신 상태를 불러왔습니다. 내용을 검토한 뒤 다시 제출하세요." : "Latest case loaded. Review the evidence before submitting again.");
    }
  }

  function replaceCase(nextCase: InspectionCase) {
    const id = caseIdentity(nextCase);
    setCases((current) => {
      const exists = current.some((item) => caseIdentity(item) === id);
      return exists
        ? current.map((item) => (caseIdentity(item) === id ? nextCase : item))
        : [nextCase, ...current];
    });
    setSelectedId(id);
    setConnected(true);
  }

  async function perform<T>(nextOperation: Exclude<Operation, null>, action: () => Promise<T>): Promise<T | null> {
    setOperation(nextOperation);
    setError(null);
    setNotice(null);
    try {
      return await action();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Unknown local operation failure");
      if (cause instanceof ApiError && cause.code === "REVISION_MISMATCH" && selectedCase) {
        setConflictCaseId(caseIdentity(selectedCase));
      }
      if (cause instanceof TypeError) setConnected(false);
      return null;
    } finally {
      setOperation(null);
    }
  }

  async function createCase(partId: string, revision: string) {
    const created = await perform("create", () => api.createCase(partId, revision));
    if (created) { replaceCase(created); selectCase(caseIdentity(created)); }
    return Boolean(created);
  }

  async function createDemo() {
    const demo = await perform("create", api.createDemo);
    if (demo) { replaceCase(demo); selectCase(caseIdentity(demo)); }
  }

  async function uploadReference(file: File) {
    if (!selectedCase || conflict) return;
    const updated = await perform("upload", () =>
      api.uploadReference(caseIdentity(selectedCase), selectedCase.case_revision ?? 1, file),
    );
    if (updated) replaceCase(updated);
  }

  async function uploadInspection(file: File) {
    if (!selectedCase || conflict) return;
    const updated = await perform("upload", () =>
      api.uploadInspection(caseIdentity(selectedCase), selectedCase.case_revision ?? 1, file),
    );
    if (updated) {
      replaceCase(updated);
      const newImage = updated.inspection_images.find((item) => !selectedCase.inspection_images.some((old) => old.id === item.id));
      if (newImage) selectImage(newImage.id);
    }
  }

  async function analyze() {
    if (!selectedCase || !imageId || conflict) return;
    const updated = await perform("analyze", () =>
      api.analyze(caseIdentity(selectedCase), selectedCase.case_revision ?? 1, imageId),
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
      const refreshed = await api.getCase(caseIdentity(selectedCase));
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
  const bundlePanel = <BundlePanel locale={locale} busy={busy}
    exported={exportedBundle?.verification.case_id === selectedCase?.id ? exportedBundle : null}
    onVerify={(file) => perform("verify", () => api.verifyEvidenceFile(file))} />;

  return (
    <div className="app-shell">
      <AppHeader
        locale={locale}
        copy={copy}
        connected={connected}
        activeSurface={activeSurface}
        onLocaleChange={setLocale}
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
                />
                <AnalysisHistory analyses={imageAnalyses} dispositions={analysisDispositions}
                  selectedId={activeAnalysis?.analysis_id} locale={locale} busy={busy}
                  onSelect={setSelectedAnalysisId} />
                </div>
                <div className="side-column">
                  <EvidencePanel inspectionCase={viewedCase} copy={copy} selectedImageId={imageId} />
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
                <button className="button button-primary" type="button" disabled={busy} onClick={() => void createDemo()}>
                  {copy.loadDemo}
                </button>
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
