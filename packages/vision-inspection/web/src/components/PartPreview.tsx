import { useState } from "react";
import type { Locale } from "../types";
import { viewerCopy } from "./inspectionViewerCopy";
import "./inspectionViewer.css";

export interface ComparisonTransform {
  zoom: number;
  panX: number;
  panY: number;
}

interface PartPreviewProps {
  variant: "reference" | "inspection";
  showOverlay: boolean;
  imageUrl?: string;
  maskUrl?: string;
  alt: string;
  locale?: Locale;
  transform?: ComparisonTransform;
  overlayOpacity?: number;
}

type LoadState = "loading" | "loaded" | "failed";

function ImagePreview({
  variant, showOverlay, imageUrl, maskUrl, alt, locale = "en",
  transform = { zoom: 1, panX: 0, panY: 0 }, overlayOpacity = 0.72,
}: PartPreviewProps) {
  const labels = viewerCopy[locale];
  const [imageState, setImageState] = useState<LoadState>("loading");
  const [maskState, setMaskState] = useState<LoadState>("loading");
  const [imageAttempt, setImageAttempt] = useState(0);
  const [maskAttempt, setMaskAttempt] = useState(0);
  const [imageSize, setImageSize] = useState<{ width: number; height: number } | null>(null);
  const [maskMismatch, setMaskMismatch] = useState(false);
  const hasOverlay = variant === "inspection" && showOverlay;

  return (
    <div className="part-preview image-preview evidence-viewer" aria-busy={Boolean(imageUrl && imageState === "loading")}>
      <div
        className="viewer-image-layer"
        style={{ transform: `translate(${transform.panX}%, ${transform.panY}%) scale(${transform.zoom})` }}
      >
        {imageUrl && imageState !== "failed" ? (
          <img
            key={`source-${imageAttempt}`}
            className="viewer-source-image"
            alt={alt}
            src={imageUrl}
            style={{ visibility: imageState === "loaded" ? "visible" : "hidden" }}
            onLoad={(event) => {
              const { naturalWidth, naturalHeight } = event.currentTarget;
              if (naturalWidth <= 0 || naturalHeight <= 0) {
                setImageState("failed");
                return;
              }
              setImageSize({ width: naturalWidth, height: naturalHeight });
              setImageState("loaded");
            }}
            onError={() => setImageState("failed")}
          />
        ) : null}
        {hasOverlay && imageState === "loaded" && maskUrl ? (
          <img
            key={`mask-${maskAttempt}`}
            className="viewer-mask-loader"
            src={maskUrl}
            alt=""
            aria-hidden="true"
            onLoad={(event) => {
              const { naturalWidth, naturalHeight } = event.currentTarget;
              const matches = imageSize?.width === naturalWidth && imageSize.height === naturalHeight;
              setMaskMismatch(!matches);
              setMaskState(matches ? "loaded" : "failed");
            }}
            onError={() => { setMaskMismatch(false); setMaskState("failed"); }}
          />
        ) : null}
        {hasOverlay && imageState === "loaded" && maskUrl && maskState === "loaded" ? (
          <div
            className="mask-image-overlay"
            style={{
              WebkitMaskImage: `url(${maskUrl})`, maskImage: `url(${maskUrl})`,
              opacity: Math.max(0, Math.min(1, overlayOpacity)),
            }}
            aria-hidden="true"
          />
        ) : null}
      </div>
      {!imageUrl || imageState === "failed" ? (
        <div className="viewer-load-state" role="alert">
          <p>{imageUrl ? labels.imageFailed : labels.imageUnavailable}</p>
          {imageUrl ? (
            <button className="button button-quiet" type="button" onClick={() => {
              setImageState("loading");
              setImageAttempt((attempt) => attempt + 1);
            }}>{labels.retryImage}</button>
          ) : null}
        </div>
      ) : imageState === "loading" ? (
        <div className="viewer-load-state" role="status"><p>{labels.imageLoading}</p></div>
      ) : null}
      {hasOverlay && imageState === "loaded" && (!maskUrl || maskState === "failed") ? (
        <div className="viewer-mask-state" role="alert">
          <p>{!maskUrl ? labels.maskUnavailable : maskMismatch ? labels.maskMismatch : labels.maskFailed}</p>
          {maskUrl ? (
            <button className="button button-quiet" type="button" onClick={() => {
              setMaskState("loading");
              setMaskMismatch(false);
              setMaskAttempt((attempt) => attempt + 1);
            }}>{labels.retryMask}</button>
          ) : null}
        </div>
      ) : hasOverlay && imageState === "loaded" && maskState === "loading" ? (
        <div className="viewer-mask-state" role="status"><p>{labels.maskLoading}</p></div>
      ) : null}
    </div>
  );
}

export function PartPreview(props: PartPreviewProps) {
  // Reset loading state atomically when an evidence binding changes.
  return <ImagePreview key={`${props.imageUrl ?? "missing"}:${props.maskUrl ?? "missing"}`} {...props} />;
}
