import type { ImageArtifact, InspectionCase } from "./types";

export interface M2Result {
  protocol: "m2-transfer-2.7.0";
  part_id: string;
  cad_revision: string;
  case_id: string;
  case_revision: number;
  image_id: string;
  image_sha256: string;
  physical_evidence: false;
  requires_human_disposition: true;
  configuration_sha256: string;
  pixel_sha256: string;
  v26_votes: number | null;
  v27_votes: number | null;
  v26_cutoff: number;
  v27_cutoff: number;
  fallback: boolean;
  route: "alert" | "second_look" | "needs_review" | "no_alert";
}

export function m2Request(item: InspectionCase, image: ImageArtifact) {
  return { part_id: item.part_id, cad_revision: item.revision, image_id: image.id, image_sha256: image.sha256 };
}

function vote(n: unknown): n is number {
  return typeof n === "number" && Number.isInteger(n) && n >= 0 && n <= 160;
}

export function validateM2(raw: unknown, item: InspectionCase, image: ImageArtifact): M2Result {
  const data = raw as Record<string, unknown> | null;
  const digest = (n: unknown): n is string => typeof n === "string" && /^[a-f0-9]{64}$/.test(n);
  if (!data || data.protocol !== "m2-transfer-2.7.0" || data.case_id !== item.id
    || !Number.isSafeInteger(item.case_revision) || data.case_revision !== item.case_revision || data.physical_evidence !== false
    || data.requires_human_disposition !== true || !digest(data.configuration_sha256)
    || !digest(data.pixel_sha256) || data.pixel_sha256 !== image.pixel_sha256 || !digest(image.sha256)
    || Object.entries(m2Request(item, image)).some(([key, value]) => data[key] !== value)
    || !vote(data.v26_cutoff) || data.v26_cutoff < 80 || data.v26_cutoff === 160
    || !vote(data.v27_cutoff) || data.v27_cutoff < 80 || data.v27_cutoff === 160
    || (data.v26_votes !== null && !vote(data.v26_votes))
    || (data.v27_votes !== null && !vote(data.v27_votes))) {
    throw new Error("Invalid M2 comparison or inspection identity.");
  }
  const oldAlert = data.v26_votes !== null && data.v26_votes > data.v26_cutoff;
  const fallback = data.v26_votes !== null && data.v27_votes === null;
  const alert = fallback ? oldAlert : data.v27_votes !== null && data.v27_votes > data.v27_cutoff;
  const route = data.v26_votes === null ? "needs_review" : alert ? "alert" : oldAlert ? "second_look" : "no_alert";
  if (data.route !== route || data.fallback !== fallback) throw new Error("Inconsistent M2 decision.");
  return {
    ...m2Request(item, image), case_id: item.id, case_revision: item.case_revision ?? 1,
    protocol: data.protocol, physical_evidence: false, requires_human_disposition: true,
    configuration_sha256: data.configuration_sha256, pixel_sha256: data.pixel_sha256,
    v26_votes: data.v26_votes, v27_votes: data.v27_votes,
    v26_cutoff: data.v26_cutoff, v27_cutoff: data.v27_cutoff, route, fallback,
  };
}

// Decode only the publisher's native bottom-up BGR24 layout. The registry continues
// to receive ordinary lossless PNGs. Never infer class or identity from the filename.
export async function m2Png(file: File, ko: boolean): Promise<File> {
  const width = 1024, height = 1280, size = 54 + width * height * 3;
  const invalid = new Error(ko ? "1024 × 1280 크기의 M2 BODY 24비트 BMP가 필요합니다." : "Expected a 1024 × 1280 M2 BODY 24-bit BMP.");
  if (file.size !== size) throw invalid;
  const bytes = await file.arrayBuffer();
  const header = new DataView(bytes);
  const u32 = (offset: number) => header.getUint32(offset, true);
  if (header.getUint16(0) !== 0x424d || u32(2) !== size || u32(10) !== 54
    || u32(14) !== 40 || u32(18) !== width || u32(22) !== height
    || header.getUint16(26, true) !== 1 || header.getUint16(28, true) !== 24 || u32(30) !== 0) {
    throw invalid;
  }
  const canvas = document.createElement("canvas");
  canvas.width = width;
  canvas.height = height;
  const ctx = canvas.getContext("2d");
  if (!ctx) throw invalid;
  const rgb = ctx.createImageData(width, height);
  const bgr = new Uint8Array(bytes, 54);
  for (let y = 0; y < height; y++) {
    let src = (height - 1 - y) * width * 3;
    let dst = y * width * 4;
    for (let x = 0; x < width; x++, src += 3) {
      rgb.data[dst++] = bgr[src + 2];
      rgb.data[dst++] = bgr[src + 1];
      rgb.data[dst++] = bgr[src];
      rgb.data[dst++] = 255;
    }
  }
  ctx.putImageData(rgb, 0, 0);
  const png = await new Promise<Blob | null>((resolve) => canvas.toBlob(resolve, "image/png"));
  if (!png) throw invalid;
  const hash = new Uint8Array(await crypto.subtle.digest("SHA-256", bytes));
  const id = Array.from(hash, (b) => b.toString(16).padStart(2, "0")).join("");
  return new File([png], `m2-${id}.png`, { type: "image/png" });
}
