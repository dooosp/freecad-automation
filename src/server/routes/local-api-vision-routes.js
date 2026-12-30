import express from 'express';
import { request } from 'node:http';
import { join } from 'node:path';
import { Transform } from 'node:stream';
import { pipeline } from 'node:stream/promises';
import { VISION_PACKAGE_ROOT } from '../studio-vision-service.js';
import { resolveInitialLocale } from '../../shared/i18n-contract.js';

const JSON_LIMIT = 64 * 1024;
const MULTIPART_OVERHEAD = 64 * 1024;
const IMAGE_LIMIT = 25 * 1024 * 1024 + MULTIPART_OVERHEAD;
const ZIP_LIMIT = 64 * 1024 * 1024 + MULTIPART_OVERHEAD;
const ID = '[A-Za-z0-9][A-Za-z0-9._:-]{0,127}';
const reads = [
  /^\/health$/,
  new RegExp(`^/cases(?:/${ID})?$`),
  new RegExp(`^/v1/parts/${ID}/revisions/${ID}/cases(?:/${ID})?$`),
  new RegExp(`^/analyses/${ID}/(?:registered|mask)$`),
  /^\/exports\/[A-Za-z0-9_-]+\.zip$/,
  new RegExp(`^/v1/e1/evaluation/assets/(?:mini|full)/${ID}/${ID}\\.png$`),
];
const writes = new RegExp(`^/(?:demo|cases(?:/${ID}/(?:analyze|m2-compare|disposition|export))?)$`);
const images = new RegExp(`^/cases/${ID}/(?:images|reference)$`);
const imageRead = new RegExp(`^/images/${ID}$`);
const jsonBytes = express.raw({ type: 'application/json', limit: JSON_LIMIT, inflate: false });
const sha256 = /^[0-9a-f]{64}$/;
const requestId = /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/;

function failure(res, status, code, message) {
  if (res.destroyed || res.writableEnded) return;
  if (res.headersSent) { res.destroy(); return; }
  res.status(status).set('Cache-Control', 'no-store').json({ error: { code, message, details: {} } });
}

// Only expose the workbench contract. Filesystem imports, demo reset, arbitrary URLs,
// and the private CAD handoff are unavailable through this forwarding surface.
function publicRoute(method, rawUrl) {
  const [rawPath, query, ...extra] = rawUrl.split('?');
  if (extra.length || /%(?!3a)/i.test(rawPath)) return null;
  const path = rawPath.replace(/%3a/ig, ':');
  if (method === 'GET') {
    if (!query && reads.some((pattern) => pattern.test(path))) return { limit: 0 };
    if (imageRead.test(path) && (!query || /^canonical=(?:true|false)$/.test(query))) return { limit: 0 };
    if (path === '/v1/e1/evaluation/latest' && /^profile=(?:mini|full)$/.test(query)) return { limit: 0 };
  } else if (method === 'POST' && !query) {
    if (writes.test(path)) return { limit: JSON_LIMIT };
    if (images.test(path)) return { limit: IMAGE_LIMIT };
    if (path === '/evidence/verify') return { limit: ZIP_LIMIT };
  }
  return null;
}

async function forward(req, res, service, path, { body = null, limit = 0 } = {}) {
  let endpoint;
  try { endpoint = await service.endpoint(); } catch (error) {
    failure(res, 503, 'VISION_UNAVAILABLE', error.message);
    return;
  }
  if (req.aborted || res.destroyed) return;
  const headers = { 'x-studio-bridge-token': endpoint.token };
  for (const name of ['accept', 'if-match', 'content-type', 'content-length']) {
    if (req.headers[name] !== undefined) headers[name] = req.headers[name];
  }
  if (body !== null) {
    headers['content-length'] = body.length;
    headers['content-type'] = 'application/json';
  }
  const upstream = request({ hostname: '127.0.0.1', port: endpoint.port, method: req.method, path, headers }, (incoming) => {
    res.status(incoming.statusCode);
    res.set('Cache-Control', 'no-store');
    res.set('X-Content-Type-Options', 'nosniff');
    for (const name of ['content-type', 'content-length', 'content-disposition', 'etag']) {
      if (incoming.headers[name] !== undefined) res.set(name, incoming.headers[name]);
    }
    void pipeline(incoming, res).catch(() => res.destroy());
  });
  upstream.on('error', () => failure(res, 503, 'VISION_UNAVAILABLE',
    'Connection to the local Vision API was lost. Reconnect and review the case before submitting again.'));
  upstream.setTimeout(120_000, () => upstream.destroy());
  res.once('close', () => upstream.destroy());
  req.once('aborted', () => upstream.destroy());
  if (!limit || body !== null) { upstream.end(body); return; }

  let received = 0;
  const bounded = new Transform({
    transform(chunk, _encoding, done) {
      received += chunk.length;
      if (received > limit) { done(new Error('Vision upload limit exceeded')); return; }
      done(null, chunk);
    },
  });
  bounded.on('error', () => {
    req.unpipe(bounded);
    req.resume();
    failure(res, 413, 'UPLOAD_TOO_LARGE', 'Vision upload exceeds its size limit.');
    upstream.destroy();
  });
  res.once('close', () => { req.unpipe(bounded); bounded.destroy(); });
  req.pipe(bounded).pipe(upstream);
}

export function registerVisionRoutes(app, { service, jobStore, packageRoot = VISION_PACKAGE_ROOT }) {
  const dist = join(packageRoot, 'web', 'dist');
  app.get(/^\/studio\/vision$/, (req, res) => res.redirect(302, `/studio/vision/${req.url.slice('/studio/vision'.length)}`));
  app.get('/studio/vision/', (req, res) => {
    res.set('Cache-Control', 'no-store').sendFile('index.html', { root: dist, dotfiles: 'deny' }, (error) => {
      if (!error || res.headersSent) return;
      const job = req.query.job;
      const back = typeof job === 'string' && new RegExp(`^${ID}$`).test(job)
        ? `/studio/#review?${new URLSearchParams({ job })}` : '/studio/';
      const locale = resolveInitialLocale({ cookieHeader: req.headers.cookie, browserLanguage: req.headers['accept-language'] });
      const title = locale === 'ko' ? '이미지 검사 화면을 빌드해야 합니다' : 'Image inspection needs its web build';
      const info = locale === 'ko' ? '다음 명령을 실행하고 새로고침하세요.' : 'Run these commands and reload this page.';
      const label = locale === 'ko' ? 'CAD Studio로 돌아가기' : 'Return to CAD Studio';
      res.status(503).type('html').send(`<!doctype html><html lang="${locale}"><meta charset="utf-8"><title>${title}</title>
        <main><h1>${title}</h1><p>${info}</p><pre>npm ci --prefix packages/vision-inspection/web
npm run build --prefix packages/vision-inspection/web</pre><a href="${back}">${label}</a></main></html>`);
    });
  });
  app.use('/studio/vision/assets', express.static(join(dist, 'assets'), { index: false, dotfiles: 'deny' }));
  app.get('/studio/vision/favicon.svg', (_req, res) => res.sendFile('favicon.svg', { root: dist, dotfiles: 'deny' }));

  app.use('/api/vision', (req, res) => {
    const route = publicRoute(req.method, req.url);
    if (!route) return failure(res, 404, 'VISION_ROUTE_NOT_FOUND', 'This inspection route is unavailable.');
    const { limit } = route;
    if (Number(req.headers['content-length'] || 0) > limit || (!limit && req.headers['transfer-encoding'])) {
      return failure(res, 413, 'UPLOAD_TOO_LARGE', 'Vision request exceeds its size limit.');
    }
    const path = `/api${req.url}`;
    if (limit === JSON_LIMIT) {
      if (!req.is('application/json')) return failure(res, 415, 'MEDIA_TYPE', 'Expected a JSON request.');
      return jsonBytes(req, res, (error) => {
        if (error) return failure(res, error.status || 400, 'INVALID_BODY', 'Vision JSON request exceeds its limit or encoding.');
        return forward(req, res, service, path, { body: req.body });
      });
    }
    if (limit && !req.is('multipart/form-data')) return failure(res, 415, 'MEDIA_TYPE', 'Expected a multipart file upload.');
    return forward(req, res, service, path, { limit });
  });

  app.get('/jobs/:id/vision-reference', async (req, res) => {
    try {
      const { readVisionCadContext } = await import('../../services/vision-inspection/cad-transfer.js');
      const context = await readVisionCadContext(jobStore, req.params.id);
      if (context.job_id !== req.params.id) return failure(res, 409, 'CAD_SOURCE_CHANGED', 'The tracked job identity changed.');
      res.set('Cache-Control', 'no-store').json(context);
    } catch (error) {
      failure(res, error.statusCode || 409, error.code || 'CAD_REFERENCE_UNAVAILABLE', 'Verified CAD reference is unavailable for this job.');
    }
  });
  app.post('/jobs/:id/vision-cases', express.json({ limit: JSON_LIMIT, inflate: false }), async (req, res) => {
    const payload = req.body;
    if (!payload || typeof payload.request_id !== 'string' || !requestId.test(payload.request_id)
        || !['en', 'ko'].includes(payload.locale)
        || ![payload.source_manifest_sha256, payload.config_sha256].every((hash) => typeof hash === 'string' && sha256.test(hash))
        || Object.keys(payload).some((key) => !['request_id', 'locale', 'source_manifest_sha256', 'config_sha256'].includes(key))) {
      return failure(res, 400, 'INVALID_CAD_CASE_REQUEST', 'Supply a creation request ID and the selected CAD source hashes.');
    }
    try {
      const { buildVisionCadTransfer } = await import('../../services/vision-inspection/cad-transfer.js');
      const transfer = await buildVisionCadTransfer(jobStore, req.params.id);
      if (transfer.job_id !== req.params.id || transfer.source_manifest_sha256 !== payload.source_manifest_sha256
          || transfer.config_sha256 !== payload.config_sha256) {
        return failure(res, 409, 'CAD_SOURCE_CHANGED', 'The tracked CAD source changed. Reopen its design review.');
      }
      const body = Buffer.from(JSON.stringify({ ...transfer, request_id: payload.request_id, locale: payload.locale }));
      return forward(req, res, service, '/api/internal/cad-cases', { body });
    } catch (error) {
      failure(res, error.statusCode || 409, error.code || 'CAD_REFERENCE_UNAVAILABLE', 'Could not verify this CAD job for image inspection.');
    }
  });
}
