import type { Locale } from "./types";

export const inStudio = window.location.pathname === "/studio/vision/";
export const identifier = /^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$/;

export interface StudioDesign {
  jobId: string;
  partId: string;
  revision: string;
  configHash: string;
  sourceHash: string | null;
}

export interface StudioSession {
  design: StudioDesign | null;
  initialLocale: Locale;
  persistLocale: (locale: Locale) => void;
}

export function routeId(key: "case" | "job"): string | null {
  const values = new URLSearchParams(window.location.search).getAll(key);
  if (!values.length) return null;
  if (values.length !== 1 || !identifier.test(values[0])) throw new Error("Invalid Studio inspection link.");
  return values[0];
}

function caseKey(design: StudioDesign) {
  return `studio.vision.${design.jobId}.${design.configHash}`;
}

export function rememberedCase(design: StudioDesign) {
  try { return sessionStorage.getItem(caseKey(design)); } catch { return null; }
}

export function selectStudioCase(id: string, design: StudioDesign | null, replace = false) {
  if (design) {
    try { sessionStorage.setItem(caseKey(design), id); } catch { /* URL still retains selection. */ }
  }
  const url = new URL(window.location.href);
  if (url.searchParams.get("case") === id) return;
  url.searchParams.set("case", id);
  if (replace) window.history.replaceState(null, "", url);
  else window.history.pushState(null, "", url);
}

let pendingRequest: { key: string; id: string } | null = null;

export function pendingCreateId(design: StudioDesign): string {
  const key = `${caseKey(design)}.pending`;
  if (pendingRequest?.key === key) return pendingRequest.id;
  let prior: string | null = null;
  try { prior = sessionStorage.getItem(key); } catch { /* Keep the request in this page. */ }
  const id = prior || crypto.randomUUID();
  pendingRequest = { key, id };
  try { sessionStorage.setItem(key, id); } catch { /* The in-memory ID still protects a retry. */ }
  return id;
}

export function completeCreate(design: StudioDesign) {
  pendingRequest = null;
  try { sessionStorage.removeItem(`${caseKey(design)}.pending`); } catch { /* No stored ID. */ }
}

export function studioReturnHref(jobId: string | null) {
  return jobId ? `/studio/#review?${new URLSearchParams({ job: jobId })}` : "/studio/#start";
}

export async function studioLocale() {
  const source = "/js/shared/i18n-contract.js";
  const shared = await import(/* @vite-ignore */ source) as {
    resolveInitialLocale: (input: { cookieHeader: string; browserLanguage: string }) => Locale;
    formatLocaleCookie: (locale: Locale) => string;
    LOCALE_COOKIE_NAME: string;
  };
  return {
    initialLocale: shared.resolveInitialLocale({ cookieHeader: document.cookie, browserLanguage: navigator.language }),
    persistLocale(locale: Locale) {
      document.cookie = shared.formatLocaleCookie(locale);
      try { localStorage.setItem(shared.LOCALE_COOKIE_NAME, locale); } catch { /* Cookie persists selection. */ }
    },
  };
}
