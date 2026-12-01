import { useEffect, useRef, useState } from "react";
import type { Copy } from "../copy";
import type { EvaluationGalleryItem, Locale } from "../types";
import "../evaluation-upgrades.css";

const PAGE_SIZE = 8;

export const evaluationExplorerCopy = {
  en: {
    category: "Failure category",
    feature: "Expected or predicted feature",
    allCategories: "All categories",
    allFeatures: "All features",
    clearFilters: "Clear gallery filters",
    loadMore: "Load more retained items",
    noMatch: "No retained items match these filters.",
    retainedNote: "Retained examples are selected for review; this is not a complete failure count.",
    linksHint: "Open retained gallery evidence where a matching case is available.",
    viewGallery: "View retained gallery for",
    imageError: "Image could not be loaded.",
    retryImage: "Retry image",
    enlarge: "Enlarge",
    closeImage: "Close enlarged image",
  },
  ko: {
    category: "실패 유형",
    feature: "예상 또는 예측 피처",
    allCategories: "모든 유형",
    allFeatures: "모든 피처",
    clearFilters: "갤러리 필터 초기화",
    loadMore: "보존된 항목 더 보기",
    noMatch: "이 필터와 일치하는 보존된 항목이 없습니다.",
    retainedNote: "검토를 위해 선택하여 보존한 예시이며, 전체 실패 건수를 나타내지 않습니다.",
    linksHint: "일치하는 케이스가 보존된 경우 갤러리 증거를 열 수 있습니다.",
    viewGallery: "보존된 갤러리 보기:",
    imageError: "이미지를 불러오지 못했습니다.",
    retryImage: "이미지 다시 불러오기",
    enlarge: "확대",
    closeImage: "확대 이미지 닫기",
  },
} as const;

const CATEGORY_LABELS: Record<Locale, Record<EvaluationGalleryItem["category"], string>> = {
  en: {
    false_positive: "False positive", false_negative: "False negative", low_dice: "Low Dice",
    wrong_feature_mapping: "Wrong feature mapping", unsupported_view: "Unsupported view",
    revision_mismatch: "Revision mismatch", bundle_verification_failure: "Bundle verification failure",
  },
  ko: {
    false_positive: "위양성", false_negative: "위음성", low_dice: "낮은 Dice",
    wrong_feature_mapping: "잘못된 피처 매핑", unsupported_view: "지원하지 않는 뷰",
    revision_mismatch: "리비전 불일치", bundle_verification_failure: "번들 검증 실패",
  },
};

export interface GalleryFocusRequest {
  caseId: string;
  requestId: number;
}

function galleryElementId(item: EvaluationGalleryItem): string {
  return `evaluation-gallery-case-${encodeURIComponent(item.gallery_item_id)}`;
}

interface SelectedAsset {
  caseId: string;
  label: string;
  url: string;
  opener: HTMLButtonElement;
}

function GalleryAsset({ caseId, label, unavailable, url, locale, onEnlarge, expanded = false }: {
  caseId: string;
  label: string;
  unavailable: string;
  url: string | null;
  locale: Locale;
  onEnlarge?: (asset: SelectedAsset) => void;
  expanded?: boolean;
}) {
  const labels = evaluationExplorerCopy[locale];
  const [failed, setFailed] = useState(false);
  const [loaded, setLoaded] = useState(false);
  const [attempt, setAttempt] = useState(0);
  const image = url ? <img
    key={attempt}
    src={url}
    alt={`${caseId} — ${label}`}
    loading={expanded ? "eager" : "lazy"}
    decoding="async"
    onError={() => { setFailed(true); setLoaded(false); }}
    onLoad={() => setLoaded(true)}
  /> : null;

  return <div className={`evaluation-gallery-asset${expanded ? " evaluation-expanded-asset" : ""}`}>
    {!expanded ? <span>{label}</span> : null}
    {!url ? (
      <div className="evaluation-gallery-asset-missing" role="img" aria-label={`${label}: ${unavailable}`}>
        <span aria-hidden="true">∅</span><small>{unavailable}</small>
      </div>
    ) : failed ? (
      <div className="evaluation-gallery-asset-error">
        <p role="alert">{labels.imageError}</p>
        <button type="button" className="button button-secondary" onClick={() => {
          setFailed(false); setLoaded(false); setAttempt((value) => value + 1);
        }}>{labels.retryImage}</button>
      </div>
    ) : onEnlarge ? (
      <button className="evaluation-gallery-asset-button" type="button" disabled={!loaded}
        aria-label={`${labels.enlarge} ${caseId} — ${label}`}
        onClick={(event) => onEnlarge({ caseId, label, url, opener: event.currentTarget })}>
        {image}
        <span aria-hidden="true">↗ {labels.enlarge}</span>
      </button>
    ) : image}
  </div>;
}

function EnlargedAsset({ asset, locale, unavailable, onClose }: {
  asset: SelectedAsset;
  locale: Locale;
  unavailable: string;
  onClose: () => void;
}) {
  const dialogRef = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const dialog = dialogRef.current;
    dialog?.showModal();
    return () => { dialog?.close(); asset.opener.focus({ preventScroll: true }); };
  }, [asset]);

  return <dialog ref={dialogRef} className="evaluation-asset-dialog" aria-label={`${asset.caseId} — ${asset.label}`}
    onCancel={(event) => { event.preventDefault(); onClose(); }}>
    <div className="evaluation-asset-dialog-heading">
      <h3>{asset.caseId} — {asset.label}</h3>
      <button type="button" className="button button-secondary" autoFocus onClick={onClose}>
        {evaluationExplorerCopy[locale].closeImage}
      </button>
    </div>
    <GalleryAsset caseId={asset.caseId} label={asset.label} url={asset.url}
      unavailable={unavailable} locale={locale} expanded />
  </dialog>;
}

function GalleryCase({ item, copy, locale, onEnlarge }: {
  item: EvaluationGalleryItem;
  copy: Copy;
  locale: Locale;
  onEnlarge: (asset: SelectedAsset) => void;
}) {
  const evaluationCopy = copy.evaluation;
  const category = CATEGORY_LABELS[locale][item.category];
  const assets = [
    [evaluationCopy.referenceAsset, item.assets.reference_image_url],
    [evaluationCopy.inspectionAsset, item.assets.inspection_image_url],
    [evaluationCopy.authoritativeMaskAsset, item.assets.authoritative_mask_url],
    [evaluationCopy.predictedMaskAsset, item.assets.predicted_mask_url],
    [evaluationCopy.overlayAsset, item.assets.overlay_url],
  ] as const;
  const hashes = [
    [evaluationCopy.sourceReferenceHash, item.source_hashes.reference_sha256],
    [evaluationCopy.sourceInspectionHash, item.source_hashes.inspection_sha256],
    [evaluationCopy.sourceAuthoritativeMaskHash, item.source_hashes.authoritative_mask_sha256],
    [evaluationCopy.sourcePredictedMaskHash, item.source_hashes.predicted_mask_sha256],
  ] as const;

  return <figure id={galleryElementId(item)} tabIndex={-1} aria-label={`${item.case_id} — ${category}`}>
    <figcaption>
      <div className="evaluation-gallery-heading"><strong>{item.case_id}</strong><span>{category}</span></div>
    </figcaption>
    <div className="evaluation-gallery-assets" role="group" aria-label={`${item.case_id}: ${evaluationCopy.galleryTitle}`}>
      {assets.map(([label, url]) => <GalleryAsset key={`${label}:${url}`} caseId={item.case_id} label={label}
        unavailable={evaluationCopy.assetUnavailable} url={url} locale={locale} onEnlarge={onEnlarge} />)}
    </div>
    <div className="evaluation-gallery-evidence">
      <dl className="evaluation-gallery-metadata">
        <div><dt>{evaluationCopy.category}</dt><dd>{category}</dd></div>
        <div><dt>{evaluationCopy.part}</dt><dd>{item.part_id}</dd></div>
        <div><dt>{evaluationCopy.cadRevision}</dt><dd>{item.cad_revision}</dd></div>
        <div><dt>{evaluationCopy.expectedFeature}</dt><dd>{item.expected_feature_id ?? evaluationCopy.notRecorded}</dd></div>
        <div><dt>{evaluationCopy.predictedFeature}</dt><dd>{item.predicted_feature_id ?? evaluationCopy.notRecorded}</dd></div>
        <div><dt>{evaluationCopy.score}</dt><dd>{item.score === null ? "—" : String(item.score)}</dd></div>
        <div><dt>{evaluationCopy.galleryThreshold}</dt><dd>{item.threshold.toFixed(4)}</dd></div>
        <div><dt>{evaluationCopy.failureReason}</dt><dd>{item.failure_reason ?? evaluationCopy.notRecorded}</dd></div>
      </dl>
      <div className="evaluation-source-hashes">
        <h4>{evaluationCopy.sourceHashes}</h4>
        <dl>{hashes.map(([label, digest]) => <div key={label}>
          <dt>{label}</dt><dd>{digest ? <code>{digest}</code> : evaluationCopy.notRecorded}</dd>
        </div>)}</dl>
      </div>
    </div>
  </figure>;
}

export function EvaluationGalleryExplorer({ gallery, copy, locale, focusRequest }: {
  gallery: EvaluationGalleryItem[];
  copy: Copy;
  locale: Locale;
  focusRequest: GalleryFocusRequest | null;
}) {
  const labels = evaluationExplorerCopy[locale];
  const [category, setCategory] = useState("");
  const [feature, setFeature] = useState("");
  const [visibleCount, setVisibleCount] = useState(PAGE_SIZE);
  const [selectedAsset, setSelectedAsset] = useState<SelectedAsset | null>(null);
  const focusedRequest = useRef<number | null>(null);
  const categories = [...new Set(gallery.map((item) => item.category))];
  const features = [...new Set(gallery.flatMap((item) =>
    [item.expected_feature_id, item.predicted_feature_id].filter((value): value is string => value !== null),
  ))].sort();
  const matchingItems = gallery.filter((item) => (!category || item.category === category)
    && (!feature || item.expected_feature_id === feature || item.predicted_feature_id === feature));
  const visibleItems = matchingItems.slice(0, visibleCount);

  useEffect(() => {
    if (!focusRequest) return;
    const index = gallery.findIndex((item) => item.case_id === focusRequest.caseId);
    if (index < 0) return;
    setCategory(""); setFeature(""); setVisibleCount(Math.max(PAGE_SIZE, index + 1));
  }, [focusRequest, gallery]);

  useEffect(() => {
    if (!focusRequest || focusedRequest.current === focusRequest.requestId) return;
    const item = visibleItems.find((candidate) => candidate.case_id === focusRequest.caseId);
    if (!item) return;
    const target = document.getElementById(galleryElementId(item));
    if (!target) return;
    target.focus({ preventScroll: true });
    target.scrollIntoView({ block: "start" });
    focusedRequest.current = focusRequest.requestId;
  }, [focusRequest, visibleItems]);

  return <>
    <p className="evaluation-gallery-retained-note">{labels.retainedNote}</p>
    {gallery.length > 0 ? <>
      <div className="evaluation-gallery-filters">
        <label>{labels.category}<select value={category} onChange={(event) => {
          setCategory(event.target.value); setVisibleCount(PAGE_SIZE);
        }}>
          <option value="">{labels.allCategories}</option>
          {categories.map((value) => <option key={value} value={value}>{CATEGORY_LABELS[locale][value]}</option>)}
        </select></label>
        <label>{labels.feature}<select value={feature} onChange={(event) => {
          setFeature(event.target.value); setVisibleCount(PAGE_SIZE);
        }}>
          <option value="">{labels.allFeatures}</option>
          {features.map((value) => <option key={value} value={value}>{value}</option>)}
        </select></label>
        <button type="button" className="button button-quiet" disabled={!category && !feature} onClick={() => {
          setCategory(""); setFeature(""); setVisibleCount(PAGE_SIZE);
        }}>{labels.clearFilters}</button>
      </div>
      <p className="gallery-count" role="status" aria-live="polite">
        {copy.evaluation.showingGallery} {visibleItems.length}
        {` ${copy.evaluation.ofGallery} ${matchingItems.length} ${copy.evaluation.galleryItems}`}
      </p>
      <div className="evaluation-gallery">
        {visibleItems.map((item) => <GalleryCase key={item.gallery_item_id} item={item} copy={copy}
          locale={locale} onEnlarge={setSelectedAsset} />)}
      </div>
      {matchingItems.length === 0 ? <p className="evaluation-section-empty">{labels.noMatch}</p> : null}
      {visibleItems.length < matchingItems.length ? <button type="button"
        className="button button-secondary evaluation-gallery-load-more"
        onClick={() => setVisibleCount((value) => value + PAGE_SIZE)}>{labels.loadMore}</button> : null}
    </> : <p className="evaluation-section-empty">{copy.evaluation.noGallery}</p>}
    {selectedAsset ? <EnlargedAsset asset={selectedAsset} locale={locale}
      unavailable={copy.evaluation.assetUnavailable} onClose={() => setSelectedAsset(null)} /> : null}
  </>;
}
