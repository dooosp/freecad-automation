import { useEffect, useState } from "react";
import { App } from "./App";
import { api } from "./api";
import { routeId, studioLocale, studioReturnHref, type StudioSession } from "./studio";
import type { Locale } from "./types";

export function StudioEntry() {
  const [session, setSession] = useState<StudioSession | null>(null);
  const [error, setError] = useState(false);
  const [job, setJob] = useState<string | null>(null);
  const [locale, setLocale] = useState<Locale>("en");
  useEffect(() => {
    let current = true;
    async function open() {
      const language = await studioLocale();
      if (!current) return;
      setLocale(language.initialLocale);
      const id = routeId("job");
      setJob(id);
      routeId("case");
      const design = id ? await api.getStudioDesign(id) : null;
      if (current) setSession({ ...language, design });
    }
    void open().catch(() => { if (current) setError(true); });
    const reload = () => window.location.reload();
    const resume = (event: PageTransitionEvent) => { if (event.persisted) reload(); };
    window.addEventListener("popstate", reload);
    window.addEventListener("pageshow", resume);
    return () => {
      current = false;
      window.removeEventListener("popstate", reload);
      window.removeEventListener("pageshow", resume);
    };
  }, []);

  if (session) return <App studio={session} />;
  const ko = locale === "ko";
  return <main className="main-content studio-entry-status" lang={locale}>
    <a href={studioReturnHref(job)}>{ko ? "CAD Studio로 돌아가기" : "Return to CAD Studio"}</a>
    {error ? <section role="alert">
      <h1>{ko ? "검사 정보를 확인할 수 없습니다" : "Inspection context unavailable"}</h1>
      <p>{ko ? "검사 이력을 열려면 부품과 설계 개정이 확인된 완료 작업이 필요합니다." : "A completed job with a verified part and design revision is required to open its inspection history."}</p>
      <a href="/studio/vision/">{ko ? "독립 이미지 검사 열기" : "Open standalone image inspection"}</a>
    </section> : <p role="status">{ko ? "검사 정보를 확인하는 중…" : "Opening inspection context…"}</p>}
  </main>;
}
