import { useEffect, useState } from "react";
import type { Locale, VerificationResult } from "../types";
import "../workflow-upgrades.css";

export interface VerifiedBundle {
  blob: Blob;
  verification: VerificationResult;
  filename: string;
}

export function BundlePanel({ locale, busy, exported, onVerify }: {
  locale: Locale;
  busy: boolean;
  exported: VerifiedBundle | null;
  onVerify: (file: File) => Promise<VerificationResult | null>;
}) {
  const ko = locale === "ko";
  const [download, setDownload] = useState<{ blob: Blob; url: string } | null>(null);
  const [file, setFile] = useState<File | null>(null);
  const [verified, setVerified] = useState<VerificationResult | null>(null);
  const [copyMessage, setCopyMessage] = useState("");
  useEffect(() => {
    if (!exported) { setDownload(null); return; }
    const url = URL.createObjectURL(exported.blob);
    setDownload({ blob: exported.blob, url });
    setCopyMessage("");
    return () => URL.revokeObjectURL(url);
  }, [exported]);

  async function copyHash() {
    if (!exported) return;
    try {
      await navigator.clipboard.writeText(exported.verification.bundle_sha256);
      setCopyMessage(ko ? "해시를 복사했습니다." : "Hash copied.");
    } catch {
      setCopyMessage(ko ? "복사하지 못했습니다. 표시된 해시를 선택해 복사하세요." : "Copy unavailable. Select the displayed hash to copy it.");
    }
  }

  function details(result: VerificationResult) {
    return <dl className="bundle-details">
      <div><dt>{ko ? "부품 / CAD 개정" : "Part / CAD revision"}</dt><dd>{result.part_identity.part_id} · {result.part_identity.cad_revision}</dd></div>
      <div><dt>{ko ? "케이스 / 상태 개정" : "Case / state revision"}</dt><dd>{result.case_id} · R{result.case_revision}</dd></div>
      <div><dt>{ko ? "검증된 아티팩트" : "Verified artifacts"}</dt><dd>{result.artifact_count}</dd></div>
      <div><dt>SHA-256</dt><dd className="bundle-hash">{result.bundle_sha256}</dd></div>
    </dl>;
  }

  return <section className="side-panel bundle-panel" aria-labelledby="bundle-panel-title">
    <h2 id="bundle-panel-title">{ko ? "증거 번들" : "Evidence bundles"}</h2>
    {exported && download?.blob === exported.blob ? <div className="exported-bundle">
      <p>{ko ? "검증된 스냅샷입니다. 이후의 변경은 포함하지 않습니다." : "Verified snapshot. Later case changes are not included."}</p>
      {details(exported.verification)}
      <a className="button button-export button-full" href={download.url} download={exported.filename}>
        {ko ? "검증된 ZIP 다운로드" : "Download verified ZIP"}
      </a>
      <button className="button button-quiet" type="button" onClick={() => void copyHash()}>{ko ? "SHA-256 복사" : "Copy SHA-256"}</button>
      {copyMessage ? <p aria-live="polite">{copyMessage}</p> : null}
    </div> : null}
    <form onSubmit={(event) => {
      event.preventDefault();
      if (!file || busy) return;
      setVerified(null);
      void onVerify(file).then(setVerified);
    }}>
      <p className="panel-description">{ko ? "로컬 ZIP의 무결성과 부품 식별 정보를 독립적으로 확인합니다. 케이스를 가져오거나 변경하지 않습니다." : "Independently verify a local ZIP and its part identity. This does not import or change a case."}</p>
      <label className="field-label">
        <span>{ko ? "로컬 증거 ZIP" : "Local evidence ZIP"}</span>
        <input type="file" accept=".zip,application/zip" disabled={busy} onChange={(event) => {
          setFile(event.target.files?.[0] ?? null);
          setVerified(null);
        }} />
      </label>
      {file && file.size > 64 * 1024 * 1024 ? <p role="alert">{ko ? "ZIP은 64 MiB 이하여야 합니다." : "ZIP must not exceed 64 MiB."}</p> : null}
      <button type="submit" className="button button-secondary button-full" disabled={busy || !file || file.size === 0 || file.size > 64 * 1024 * 1024}>
        {ko ? "로컬 ZIP 검증" : "Verify local ZIP"}
      </button>
    </form>
    {verified ? <div className="local-verification">
      <p aria-live="polite">{ko ? "로컬 ZIP 검증 완료" : "Local ZIP verified"}</p>
      {details(verified)}
    </div> : null}
  </section>;
}
