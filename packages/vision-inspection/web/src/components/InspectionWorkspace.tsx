import { useState, type ChangeEvent } from "react";
import type { Copy } from "../copy";
import type { ImageArtifact, InspectionCase, Locale } from "../types";
import type { M2Result } from "../m2";
import { M2Comparison } from "./M2Comparison";
import { PartPreview } from "./PartPreview";
import { viewerCopy } from "./inspectionViewerCopy";
import { StatusPill } from "./StatusPill";

interface InspectionWorkspaceProps {
  inspectionCase: InspectionCase;
  copy: Copy;
  busy: boolean;
  showOverlay: boolean;
  onOverlayChange: (value: boolean) => void;
  onAnalyze: () => Promise<void>;
  onUploadReference: (file: File) => Promise<void>;
  onUploadInspection: (file: File) => Promise<void>;
  onImportM2: (file: File) => Promise<void>;
  onCompareM2: (image: ImageArtifact) => Promise<M2Result | null>;
  selectedImageId?: string | null;
  onImageSelect?: (imageId: string) => void;
  locale?: Locale;
}

function ImageChoice({ image, index, selected, disabled, locale, onSelect }: {
  image: ImageArtifact;
  index: number;
  selected: boolean;
  disabled: boolean;
  locale: Locale;
  onSelect: () => void;
}) {
  const [failed, setFailed] = useState(false);
  const labels = viewerCopy[locale];
  return (
    <button
      className="inspection-image-choice"
      type="button"
      disabled={disabled}
      aria-label={`${labels.selectImage} ${index + 1}: ${image.filename}`}
      aria-pressed={selected}
      onClick={onSelect}
    >
      {image.url && !failed ? (
        <img src={image.url} alt="" onError={() => setFailed(true)} />
      ) : <span className="inspection-thumbnail-failure">{labels.thumbnailFailed}</span>}
      <span title={image.filename}>{index + 1} · {image.filename}</span>
    </button>
  );
}

function ImageUpload({
  label,
  accept,
  disabled,
  onFile,
}: {
  label: string;
  accept: string;
  disabled: boolean;
  onFile: (file: File) => Promise<void>;
}) {
  function handleChange(event: ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0];
    if (file) void onFile(file);
    event.target.value = "";
  }

  return (
    <label className={`button button-quiet upload-button ${disabled ? "is-disabled" : ""}`}>
      <span aria-hidden="true">↑</span>
      {label}
      <input disabled={disabled} type="file" accept={accept} onChange={handleChange} />
    </label>
  );
}

function formatScore(value: number | undefined): string {
  return typeof value === "number" ? value.toFixed(3) : "—";
}

function formatPercent(value: number | undefined): string {
  return typeof value === "number" ? `${(value * 100).toFixed(3)}%` : "—";
}

export function InspectionWorkspace({
  inspectionCase,
  copy,
  busy,
  showOverlay,
  onOverlayChange,
  onAnalyze,
  onUploadReference,
  onUploadInspection,
  onImportM2,
  onCompareM2,
  selectedImageId,
  onImageSelect,
  locale = "en",
}: InspectionWorkspaceProps) {
  const labels = viewerCopy[locale];
  const [zoom, setZoom] = useState(1);
  const [panX, setPanX] = useState(0);
  const [panY, setPanY] = useState(0);
  const [overlayOpacity, setOverlayOpacity] = useState(72);
  const transform = { zoom, panX, panY };
  const inspectionImage = selectedImageId
    ? inspectionCase.inspection_images.find((image) => image.id === selectedImageId)
    : inspectionCase.analysis
    ? inspectionCase.inspection_images.find((image) => image.id === inspectionCase.analysis?.inspection_image_id)
    : inspectionCase.inspection_images[0];
  // A selected image must never borrow a different image's analysis or mask.
  const analysis = inspectionCase.analysis?.inspection_image_id === inspectionImage?.id
    ? inspectionCase.analysis : null;
  const selectedIndex = inspectionCase.inspection_images.findIndex((image) => image.id === inspectionImage?.id);
  const mappedFeatures = analysis?.feature_mappings.filter(
    (feature) => feature.feature_id !== "unmapped" && feature.anomaly_score > 0,
  ) ?? [];
  const topFeature = [...mappedFeatures].sort(
    (left, right) => right.anomaly_score - left.anomaly_score,
  )[0];
  const emptyFeatureLabel = analysis?.verdict === "normal" ? copy.notApplicable : copy.unmapped;
  const displayedFeature = topFeature?.label ?? topFeature?.feature_id ?? emptyFeatureLabel;
  const inspectionAlt = analysis
    ? `${copy.inspection}: ${inspectionCase.part_id} ${inspectionCase.revision}. ${copy.anomalyScore}: ${formatScore(analysis.anomaly_score)}; ${copy.modelVerdict}: ${analysis.verdict}; ${copy.maskArea}: ${formatPercent(analysis.anomaly_score)}; ${copy.maskLocation}: ${displayedFeature}; ${copy.affectedFeature}: ${displayedFeature}; ${copy.disposition}: ${inspectionCase.disposition?.decision ?? copy.missing}.`
    : `${copy.inspection}: ${inspectionCase.part_id} ${inspectionCase.revision}`;

  return (
    <section className="workspace-card" aria-labelledby="workspace-title">
      <div className="workspace-header">
        <div className="case-identity">
          <p className="section-kicker">{copy.workspace}</p>
          <div className="identity-line">
            <h2 id="workspace-title">{inspectionCase.part_id}</h2>
            <span className="revision-chip">{inspectionCase.revision}</span>
            <StatusPill status={inspectionCase.status} copy={copy} />
          </div>
          <p className="case-id">
            {copy.caseLabel} · {(inspectionCase.id || inspectionCase.case_id || "").toUpperCase()} · {copy.stateRevision} {inspectionCase.case_revision ?? 1}
          </p>
        </div>
        <div className="workspace-actions">
          <ImageUpload
            label={copy.uploadReference}
            accept="image/png,image/jpeg"
            disabled={busy || Boolean(inspectionCase.cadReference)}
            onFile={onUploadReference}
          />
          <ImageUpload
            label={copy.uploadInspection}
            accept="image/png,image/jpeg"
            disabled={busy}
            onFile={onUploadInspection}
          />
          <button
            className="button button-primary"
            type="button"
            disabled={busy || !inspectionCase.reference_image || !inspectionImage}
            onClick={() => void onAnalyze()}
          >
            <span aria-hidden="true">◎</span>
            {busy ? copy.processing : analysis ? copy.rerun : copy.run}
          </button>
        </div>
      </div>

      {!inspectionCase.cadReference && <M2Comparison key={inspectionCase.id}
        image={inspectionImage} caseRevision={inspectionCase.case_revision} locale={locale} busy={busy}
        onImport={onImportM2} onCompare={onCompareM2} />}

      <div className="comparison-toolbar">
        <div className="view-legend" aria-label={copy.imageComparison}>
          <span><span className="legend-dot reference-dot" />{copy.reference}</span>
          <span><span className="legend-dot inspection-dot" />{copy.inspection}</span>
        </div>
        <label className="overlay-toggle">
          <span>{copy.overlay}</span>
          <input
            type="checkbox"
            checked={Boolean(analysis && showOverlay)}
            disabled={!analysis}
            onChange={(event) => onOverlayChange(event.target.checked)}
          />
          <span className="toggle-track" aria-hidden="true"><span /></span>
        </label>
      </div>

      {inspectionCase.inspection_images.length > 0 ? (
        <div className="inspection-image-browser" role="group" aria-label={labels.images}>
          <p>
            <span>{labels.images}</span>
            <span>{labels.imagePosition} {selectedIndex >= 0 ? selectedIndex + 1 : "—"} / {inspectionCase.inspection_images.length}</span>
          </p>
          <div className="inspection-image-choices">
            {inspectionCase.inspection_images.map((image, index) => (
              <ImageChoice
                key={`${image.id}:${image.url}`}
                image={image}
                index={index}
                selected={image.id === inspectionImage?.id}
                disabled={busy || !onImageSelect}
                locale={locale}
                onSelect={() => onImageSelect?.(image.id)}
              />
            ))}
          </div>
        </div>
      ) : null}

      <div className="image-comparison">
        <figure>
          <figcaption>
            <span>{copy.reference}</span>
            <span className="image-filename">{inspectionCase.reference_image?.filename ?? "—"}</span>
          </figcaption>
          {inspectionCase.reference_image ? (
            <PartPreview
              variant="reference"
              showOverlay={false}
              imageUrl={inspectionCase.reference_image.url}
              alt={`${copy.reference}: ${inspectionCase.part_id} ${inspectionCase.revision}`}
              locale={locale}
              transform={transform}
            />
          ) : (
            <div className="empty-image-state">
              <span aria-hidden="true">◇</span>
              <p>{copy.noReferenceEvidence}</p>
            </div>
          )}
        </figure>
        <figure>
          <figcaption>
            <span>{copy.inspection}</span>
            <span className="image-filename">{inspectionImage?.filename ?? "—"}</span>
          </figcaption>
          {inspectionImage ? (
            <PartPreview
              variant="inspection"
              showOverlay={Boolean(analysis && showOverlay)}
              imageUrl={inspectionImage.url}
              maskUrl={analysis?.mask_url ?? analysis?.mask?.url}
              alt={inspectionAlt}
              locale={locale}
              transform={transform}
              overlayOpacity={overlayOpacity / 100}
            />
          ) : inspectionCase.analysis || selectedImageId ? (
            <div className="binding-failure" role="alert">{copy.bindingMissing}</div>
          ) : (
            <div className="empty-image-state">
              <span aria-hidden="true">◇</span>
              <p>{copy.noInspectionEvidence}</p>
            </div>
          )}
        </figure>
      </div>

      <div className="viewer-controls" role="group" aria-label={copy.imageComparison}>
        <label>
          <span>{labels.zoom}<output aria-hidden="true">{zoom.toFixed(2)}×</output></span>
          <input type="range" min="1" max="4" step="0.05" value={zoom} aria-label={labels.zoom}
            onChange={(event) => setZoom(Number(event.target.value))} />
        </label>
        <label>
          <span>{labels.panX}<output aria-hidden="true">{panX}%</output></span>
          <input type="range" min="-50" max="50" step="1" value={panX} aria-label={labels.panX}
            onChange={(event) => setPanX(Number(event.target.value))} />
        </label>
        <label>
          <span>{labels.panY}<output aria-hidden="true">{panY}%</output></span>
          <input type="range" min="-50" max="50" step="1" value={panY} aria-label={labels.panY}
            onChange={(event) => setPanY(Number(event.target.value))} />
        </label>
        <label>
          <span>{labels.opacity}<output aria-hidden="true">{overlayOpacity}%</output></span>
          <input type="range" min="0" max="100" step="1" value={overlayOpacity} aria-label={labels.opacity}
            disabled={!analysis || !showOverlay}
            onChange={(event) => setOverlayOpacity(Number(event.target.value))} />
        </label>
        <button className="button button-quiet" type="button" onClick={() => {
          setZoom(1); setPanX(0); setPanY(0); setOverlayOpacity(72);
        }}>{labels.reset}</button>
        <p className="viewer-control-hint">{labels.synchronized}</p>
      </div>

      <div className="metrics-strip" aria-label={copy.inspectionMetrics}>
        <div className="metric-primary">
          <span>{copy.anomalyScore}</span>
          <strong>{formatScore(analysis?.anomaly_score)}</strong>
          <div className="score-bar" aria-hidden="true">
            <span style={{ width: `${Math.min(100, (analysis?.anomaly_score ?? 0) * 100)}%` }} />
            <i style={{ left: `${Math.min(100, (analysis?.threshold ?? 0.18) * 100)}%` }} />
          </div>
        </div>
        <div className="metric-cell">
          <span>{copy.threshold}</span>
          <strong>{formatScore(analysis?.threshold)}</strong>
        </div>
        <div className="metric-cell">
          <span>{copy.modelVerdict}</span>
          <strong className={analysis?.verdict === "anomaly" ? "danger-text" : ""}>
            {analysis?.verdict?.toUpperCase() ?? "—"}
          </strong>
        </div>
        <div className="metric-cell feature-cell">
          <span>{copy.affectedFeature}</span>
          <strong>{topFeature?.label ?? topFeature?.feature_id ?? (analysis ? emptyFeatureLabel : "—")}</strong>
          <small>{topFeature ? `${formatScore(topFeature.anomaly_score)} ${copy.normalizedDifference}` : analysis ? emptyFeatureLabel : copy.noAnalysis}</small>
        </div>
        <div className="metric-cell pipeline-cell">
          <span>{copy.pipeline}</span>
          <strong>{analysis?.pipeline_version ?? "—"}</strong>
          <small>{analysis?.model_version ?? "—"}</small>
        </div>
      </div>
    </section>
  );
}
