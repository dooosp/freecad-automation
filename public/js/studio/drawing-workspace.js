import {
  createDrawingRenderer,
  createViewerStore,
} from '../app/index.js';
import {
  deriveDrawingTrackedRunPresentation,
  ensureDrawingTrackedRunState,
  updateDrawingTrackedRunFromJob,
} from './drawing-tracked-runs.js';
import {
  buildDrawingQaRows,
  buildDrawingPreviewReadySummary,
  buildDrawingPreviewResultSummary,
  previewReference,
} from './drawing-preview-copy.js';
import {
  buildTrackedReportJobOptions,
  deriveModelTrackedRunPresentation,
  ensureModelTrackedRunState,
} from './model-tracked-runs.js';
import { applyTranslations, t } from '../i18n/index.js';
import { syncSectionBadges } from './renderers.js';
import { drawingInputSnapshot, isDrawingPreviewStale, STALE_DRAWING_COPY, drawingWorkspaceBadges, drawingWorkspaceSummary, workingConfigRows } from './workbench-presentation.js';

// Route/locale remounts replace the renderer while a shared request can continue.
const mountedDrawingWorkspaces = new WeakMap();

function ensureDrawingState(drawing = {}) {
  drawing.status = drawing.status || 'idle';
  drawing.summary = drawing.summary || 'Preview Drawing keeps the sheet-first loop fast, or Run Tracked Draw Job to publish the run.';
  drawing.errorMessage = drawing.errorMessage || '';
  drawing.preview = drawing.preview || null;
  drawing.settings = drawing.settings || {
    views: ['front', 'top', 'right', 'iso'],
    scale: 'auto',
    section_assist: false,
    detail_assist: false,
  };
  drawing.history = Array.isArray(drawing.history) ? drawing.history : [];
  drawing.historyIndex = Number.isInteger(drawing.historyIndex) ? drawing.historyIndex : drawing.history.length - 1;
  ensureDrawingTrackedRunState(drawing);
  return drawing;
}

async function parseError(response) {
  try {
    const payload = await response.json();
    return payload?.error?.messages?.join(' ') || payload?.message || `${response.status}`;
  } catch {
    return `${response.status}`;
  }
}

async function postJson(url, body) {
  const response = await fetch(url, {
    method: 'POST',
    headers: {
      'content-type': 'application/json',
      accept: 'application/json',
    },
    body: JSON.stringify(body),
  });

  if (!response.ok) {
    throw new Error(await parseError(response));
  }

  return response.json();
}

function drawingFailureMessage(error) {
  const detail = error instanceof Error ? error.message : String(error);
  if (detail === 'Failed to fetch') {
    return 'The local API connection failed. Reconnect to the local server, then retry. After a server restart, use Preview Drawing before reapplying annotation edits.';
  }
  if (/^No drawing preview found for id .+\.$/.test(detail)) {
    return 'This drawing preview is no longer available on the server. Use Preview Drawing to recreate it from the current TOML, then reapply annotation edits.';
  }
  return detail;
}

function setSurface(surface, label, copy, tone) {
  if (!surface) return;
  surface.dataset.tone = tone;
  const title = surface.querySelector('.model-status-title');
  const body = surface.querySelector('.model-status-copy');
  if (title) title.textContent = label;
  if (body) body.textContent = copy;
}

function renderInfoRows(container, rows = []) {
  if (!container) return;
  container.replaceChildren(
    ...rows.map(([label, value]) => {
      const row = document.createElement('div');
      row.className = 'info-row';

      const title = document.createElement('div');
      title.className = 'info-label';
      title.textContent = label;

      const wrap = document.createElement('div');
      wrap.className = 'info-value-wrap';

      const content = document.createElement('div');
      content.className = 'info-value';
      content.textContent = value;

      wrap.append(content);
      row.append(title, wrap);
      return row;
    })
  );
}

function renderNoteList(container, items = [], emptyCopy) {
  if (!container) return;

  if (!items.length) {
    const note = document.createElement('p');
    note.className = 'inline-note';
    note.textContent = emptyCopy;
    container.replaceChildren(note);
    return;
  }

  container.replaceChildren(
    ...items.map((item) => {
      const block = document.createElement('div');
      block.className = 'list-item';

      const body = document.createElement('div');
      const label = document.createElement('p');
      label.className = 'list-label';
      label.textContent = item.label;
      body.append(label);

      if (item.copy) {
        const copy = document.createElement('p');
        copy.className = 'list-copy';
        copy.textContent = item.copy;
        body.append(copy);
      }

      block.append(body);

      if (item.meta) {
        const meta = document.createElement('span');
        meta.className = 'pill';
        meta.textContent = item.meta;
        block.append(meta);
      }

      return block;
    })
  );
}

function formatNumber(value) {
  return Number.isFinite(value) ? `${value}` : 'Unset';
}

function emptyStateFor(status, errorMessage = '') {
  if (status === 'generating') {
    return {
      title: 'Generating preview drawing',
      copy: 'The studio is running the draw pipeline and preparing the sheet, BOM, and QA sidecars.',
    };
  }
  if (status === 'error') {
    return {
      title: 'Drawing failed',
      copy: errorMessage || 'The last drawing request failed before a sheet could be prepared.',
    };
  }
  return {
    title: 'No drawing yet',
    copy: 'Use Preview Drawing for the fast loop or Run Tracked Draw Job to queue the current TOML and sheet settings.',
  };
}

export function mountDrawingWorkspace({
  root,
  state,
  addLog,
  navigateTo,
  openJob,
  loadSelectedExampleIntoSharedModel,
  loadConfigFileIntoSharedModel,
  submitTrackedJob,
  onDraftChange = () => {},
}) {
  let drawing = ensureDrawingState(state.data.drawing);
  const viewerStore = createViewerStore();
  restoreRendererHistory();

  function restoreRendererHistory() {
    viewerStore.state.dimensions.history = structuredClone(drawing.history);
    viewerStore.state.dimensions.index = drawing.historyIndex;
    // Older in-memory history belongs to its current preview.
    viewerStore.state.drawing.lastPlanPath = drawing.historyPlanReference ?? previewReference(drawing.preview || {});
  }

  function publishRendererHistory() {
    drawing.history = structuredClone(viewerStore.state.dimensions.history);
    drawing.historyIndex = viewerStore.state.dimensions.index;
    drawing.historyPlanReference = viewerStore.state.drawing.lastPlanPath;
  }

  const runtimeSurface = root.querySelector('[data-hook="drawing-runtime-surface"]');
  const sourceSurface = root.querySelector('[data-hook="drawing-source-surface"]');
  const jobSurface = root.querySelector('[data-hook="drawing-job-surface"]');
  const resultSurface = root.querySelector('[data-hook="drawing-result-surface"]');
  const sourceSummaryElement = root.querySelector('[data-hook="drawing-source-summary"]');
  const summaryElement = root.querySelector('[data-hook="drawing-summary"]');
  const emptyElement = root.querySelector('[data-hook="drawing-empty"]');
  const canvasElement = root.querySelector('[data-hook="drawing-canvas"]');
  const sheetSection = root.querySelector('[data-hook="drawing-sheet-section"]');
  const actionSection = root.querySelector('[data-hook="drawing-action-section"]');
  const canvasCaptionElement = root.querySelector('[data-hook="drawing-canvas-caption"]');
  const bomElement = root.querySelector('[data-hook="drawing-bom"]');
  const annotationsElement = root.querySelector('[data-hook="drawing-annotations"]');
  const qaElement = root.querySelector('[data-hook="drawing-qa"]');
  const dimensionsElement = root.querySelector('[data-hook="drawing-dimensions"]');
  const historyElement = root.querySelector('[data-hook="drawing-history"]');
  const zoomLabelElement = root.querySelector('[data-hook="drawing-zoom-label"]');
  const viewInputs = [...root.querySelectorAll('[data-hook="drawing-view"]')];
  const scaleSelect = root.querySelector('[data-hook="drawing-scale"]');
  const sectionAssistInput = root.querySelector('[data-hook="drawing-section-assist"]');
  const detailAssistInput = root.querySelector('[data-hook="drawing-detail-assist"]');
  const loadExampleButton = root.querySelector('[data-action="drawing-load-example"]');
  const generateButton = root.querySelector('[data-hook="drawing-generate"]');
  const trackedRunButton = root.querySelector('[data-hook="drawing-tracked-run"]');
  const trackedStatusElement = root.querySelector('[data-hook="drawing-tracked-status"]');
  const reportActionElement = root.querySelector('[data-hook="drawing-report-action"]');
  const reportButton = root.querySelector('[data-hook="drawing-report"]');
  const reportStatusElement = root.querySelector('[data-hook="drawing-report-status"]');
  const configFileInput = root.querySelector('[data-hook="drawing-config-file"]');
  const exampleSelect = root.querySelector('[data-hook="example-select"]');

  let destroyed = false;
  let renderedSignature = '';
  let drawingRenderer = null;

  function currentModel() {
    return ensureModelTrackedRunState(state.data.model);
  }

  function syncDrawingReference() {
    const nextDrawing = ensureDrawingState(state.data.drawing);
    if (nextDrawing === drawing) return;
    drawing = nextDrawing;
    renderedSignature = '';
    dimensionsSignature = '';
  }

  function reportPresentation() {
    const model = currentModel();
    if (model.trackedRun.type !== 'report') {
      return { status: 'idle', job: null };
    }
    return deriveModelTrackedRunPresentation({
      model,
      recentJobs: state.data.recentJobs.items || [],
      jobMonitor: state.data.jobMonitor || {},
    });
  }

  function reportRunIsActive() {
    return ['submitting', 'queued', 'running'].includes(reportPresentation().status);
  }

  function setPrimaryActionState(button, primary) {
    if (!button) return;
    button.classList.toggle('action-button-primary', primary);
    button.classList.toggle('action-button-ghost', !primary);
    button.dataset.actionKind = primary ? 'primary' : 'secondary';
  }

  let dimensionsSignature = '';

  function requestIsCurrent(request) {
    if (state.data.drawing !== drawing || drawing.activeRequest !== request) return false;
    if (request.input === drawingInputSnapshot(state.data.model, drawing.settings)) return true;
    drawing.activeRequest = null;
    drawing.status = drawing.preview ? 'ready' : 'idle';
    drawing.summary = STALE_DRAWING_COPY;
    drawingRenderer?.clearPendingEdit();
    syncAll();
    return false;
  }

  function hasPendingRequest() {
    return drawing.activeRequest?.input === drawingInputSnapshot(state.data.model, drawing.settings);
  }

  function startRequest() {
    const request = { input: drawingInputSnapshot(state.data.model, drawing.settings), settings: structuredClone(drawing.settings) };
    drawing.activeRequest = request;
    return request;
  }

  function canReusePreviewPlan() {
    const preview = drawing.preview;
    // Compare against the accepted sheet settings, so changing only the sheet
    // can reuse its plan while any source change starts a new plan.
    return Boolean(preview?.id && preview.revision && preview.settings)
      && drawing.previewInputSnapshot === drawingInputSnapshot(state.data.model, preview.settings);
  }

  function recordDrawingFailure(error) {
    const detail = error instanceof Error ? error.message : String(error);
    if (/Drawing preview cannot be (?:preserved|edited): (?:preview_not_found|revision_changed|settings_changed|config_changed)\./.test(detail)) {
      drawing.previewInputSnapshot = null;
      return t('studio.drawing.preview-reset-needed');
    }
    if (/^No drawing preview found for id .+\.$/.test(detail)) drawing.previewInputSnapshot = null;
    return drawingFailureMessage(error);
  }

  function syncSettingsFromControls() {
    const views = viewInputs
      .filter((input) => input.checked)
      .map((input) => input.dataset.view)
      .filter(Boolean);
    drawing.settings = {
      views: views.length > 0 ? views : ['front', 'top', 'right', 'iso'],
      scale: scaleSelect?.value || 'auto',
      section_assist: Boolean(sectionAssistInput?.checked),
      detail_assist: Boolean(detailAssistInput?.checked),
    };
  }

  function syncControls() {
    const apiReady = state.connectionState === 'connected';
    const runtimeReady = state.data.health.available === true;
    const hasConfig = Boolean(String(state.data.model.configText || '').trim());
    const canPreview = apiReady && runtimeReady && hasConfig && drawing.status !== 'generating' && !drawing.trackedRun.submitting;
    const canRunTracked = canPreview && !isDrawingPreviewStale(drawing, state.data.model);
    const hasPreview = drawing.status === 'ready' && Boolean(drawing.preview?.svg) && !isDrawingPreviewStale(drawing, state.data.model);
    const canRunReport = apiReady
      && runtimeReady
      && hasConfig
      && hasPreview
      && Boolean(drawing.preview?.revision)
      && !currentModel().trackedRun.submitting
      && !reportRunIsActive();

    const settingsLocked = hasPendingRequest();
    [...viewInputs, scaleSelect, sectionAssistInput, detailAssistInput].filter(Boolean).forEach((input) => {
      input.disabled = settingsLocked;
    });
    if (exampleSelect) exampleSelect.value = state.data.examples.selectedId || '';
    const views = new Set(drawing.settings.views || []);
    viewInputs.forEach((input) => {
      input.checked = views.has(input.dataset.view);
    });
    if (scaleSelect) scaleSelect.value = drawing.settings.scale || 'auto';
    if (sectionAssistInput) sectionAssistInput.checked = drawing.settings.section_assist === true;
    if (detailAssistInput) detailAssistInput.checked = drawing.settings.detail_assist === true;
    setPrimaryActionState(loadExampleButton, !hasConfig);
    setPrimaryActionState(generateButton, hasConfig && !hasPreview);
    if (generateButton) generateButton.disabled = !canPreview;
    if (trackedRunButton) trackedRunButton.disabled = !canRunTracked;
    if (reportActionElement) reportActionElement.hidden = !hasPreview;
    if (reportButton) reportButton.disabled = !canRunReport;
  }

  function syncReportStatus() {
    if (!reportStatusElement) return;
    const model = currentModel();
    const presentation = reportPresentation();
    const jobId = presentation.job?.id || model.trackedRun.lastJobId || '';
    const shortJobId = jobId ? jobId.slice(0, 8) : '';

    if (model.trackedRun.type === 'report' && model.trackedRun.error) {
      reportStatusElement.textContent = t('studio.drawing.report.status.failed', {
        message: model.trackedRun.error,
      });
      reportStatusElement.dataset.tone = 'bad';
      return;
    }

    const statusKey = ['submitting', 'queued', 'running', 'succeeded', 'failed'].includes(presentation.status)
      ? presentation.status
      : 'idle';
    reportStatusElement.textContent = statusKey === 'failed'
      ? t('studio.drawing.report.status.job-failed', { job: shortJobId })
      : t(`studio.drawing.report.status.${statusKey}`, { job: shortJobId });
    reportStatusElement.dataset.tone = statusKey === 'failed'
      ? 'bad'
      : statusKey === 'succeeded'
        ? 'ok'
        : ['submitting', 'queued', 'running'].includes(statusKey)
          ? 'warn'
          : 'info';
  }

  function syncSourceSummary() {
    renderInfoRows(sourceSummaryElement, workingConfigRows(state.data.model));
  }

  function syncStatusSurfaces() {
    syncSectionBadges(root, drawingWorkspaceBadges(state));
    const runtimeAvailable = state.data.health.status === 'ready' && state.data.health.available;
    const hasConfig = Boolean(state.data.model.configText?.trim());
    const stale = isDrawingPreviewStale(drawing, state.data.model);
    const ready = drawing.status === 'ready' && drawing.preview?.svg && !stale;
    const tone = stale ? 'warn' : ready ? 'ok' : drawing.status === 'error' ? 'bad' : drawing.status === 'generating' ? 'warn' : 'info';

    setSurface(
      sourceSurface,
      hasConfig ? 'Config ready' : 'Config pending',
      hasConfig
        ? 'This workspace can generate sheets directly from the shared config state.'
        : 'Load an example or config here before generating a drawing.',
      hasConfig ? 'ok' : 'warn',
    );
    setSurface(
      runtimeSurface,
      runtimeAvailable ? 'Runtime ready' : state.connectionState === 'legacy' ? 'Legacy-only path' : 'Runtime check required',
      runtimeAvailable
        ? (state.data.health.runtimeSummary || 'FreeCAD-backed drawing runtime is available.')
        : (state.data.health.fallbackMessage || 'Drawing generation needs a serve path with runtime connected.'),
      runtimeAvailable ? 'ok' : 'warn',
    );
    setSurface(
      jobSurface,
      stale ? 'Drawing needs regeneration' : drawing.status === 'generating' ? 'Generating' : ready ? 'Drawing ready' : drawing.status === 'error' ? 'Drawing failed' : 'No drawing yet',
      stale ? STALE_DRAWING_COPY : drawing.summary || 'Preview Drawing iterates locally, while tracked drawing uses the shell monitor and recent jobs list.',
      tone,
    );
    setSurface(
      resultSurface,
      stale ? 'Previous sheet' : ready ? 'Sheet ready' : drawing.status === 'error' ? 'Last run failed' : 'Sheet pending',
      stale ? STALE_DRAWING_COPY : ready
        ? buildDrawingPreviewResultSummary(drawing.preview, drawing.settings)
        : (drawing.errorMessage || 'BOM, annotations, QA, and dimension status summarize here after the first render.'),
      tone,
    );
  }

  function syncEmptyState() {
    if (!emptyElement) return;
    const hasPreview = Boolean(drawing.preview?.svg);
    emptyElement.hidden = hasPreview;
    if (hasPreview) return;

    const next = emptyStateFor(drawing.status, drawing.errorMessage);
    const title = emptyElement.querySelector('h3');
    const copy = emptyElement.querySelector('p');
    if (title) title.textContent = next.title;
    if (copy) copy.textContent = next.copy;
  }

  function syncCanvas() {
    const preview = drawing.preview;
    const showPreview = Boolean(preview?.svg);
    const sectionsParent = sheetSection?.parentElement;
    if (sectionsParent && actionSection?.parentElement === sectionsParent) {
      const first = showPreview ? sheetSection : actionSection;
      const second = showPreview ? actionSection : sheetSection;
      const children = [...sectionsParent.children];
      if (children.indexOf(first) > children.indexOf(second)) sectionsParent.insertBefore(first, second);
    }
    bomElement.closest('.studio-card').hidden = !preview?.bom?.length;
    const nextSignature = showPreview ? `${preview.id}:${preview.revision || preview.drawn_at}` : '';

    if (!showPreview) {
      renderedSignature = '';
      canvasElement.replaceChildren();
      bomElement.replaceChildren();
      if (canvasCaptionElement) {
        canvasCaptionElement.textContent = drawing.status === 'error'
          ? (drawing.errorMessage || 'The last drawing request failed before the sheet was ready.')
          : t('studio.drawing.canvas.empty-guidance');
      }
      return;
    }

    if (canvasCaptionElement) {
      canvasCaptionElement.textContent = preview.editable_plan_available
        && !isDrawingPreviewStale(drawing, state.data.model)
        && !drawing.trackedRun.submitting
        ? t('studio.drawing.canvas.edit-guidance')
        : t('studio.drawing.canvas.view-guidance');
    }

    if (drawingRenderer && renderedSignature !== nextSignature) {
      drawingRenderer.showDrawing(preview.svg, preview.bom || [], preview.scale || drawing.settings.scale, previewReference(preview));
      renderedSignature = nextSignature;
    }
    drawingRenderer?.syncDimensionEditingAvailability();
  }

  function syncAnnotations() {
    const notes = Array.isArray(drawing.preview?.annotations) ? drawing.preview.annotations : [];
    const emptyState = !drawing.preview ? 'pending'
      : Array.isArray(drawing.preview.annotations) ? 'empty' : 'unavailable';
    renderNoteList(
      annotationsElement,
      notes.map((note) => ({ label: note })),
      t(`studio.drawing.annotations.${emptyState}`)
    );
  }

  function syncQa() {
    const qaSummary = drawing.preview?.qa_summary;
    if (!qaSummary) {
      const note = document.createElement('p');
      note.className = 'inline-note';
      note.textContent = 'QA score and dimension status will appear here after drawing generation.';
      qaElement.replaceChildren(note);
      return;
    }

    renderInfoRows(qaElement, buildDrawingQaRows(qaSummary));
  }

  async function updateDimension({ dimId, valueMm, historyOp = 'edit' }) {
    if (hasPendingRequest() || drawing.trackedRun.submitting) return;
    const previewId = drawing.preview?.id;
    if (!previewId || isDrawingPreviewStale(drawing, state.data.model)) {
      drawingRenderer?.clearPendingEdit();
      return;
    }
    if (!dimId || !Number.isFinite(valueMm) || valueMm <= 0) {
      drawing.errorMessage = 'Enter a valid positive dimension value before applying.';
      drawing.summary = drawing.errorMessage;
      drawingRenderer?.clearPendingEdit();
      syncAll();
      return;
    }
    const request = startRequest();
    const submittedDraft = drawing.dimensionDrafts?.[dimId];

    drawing.status = 'generating';
    drawing.errorMessage = '';
    drawing.summary = `Applying ${dimId} and regenerating the sheet...`;
    syncAll();

    try {
      const payload = await postJson(`/api/studio/drawing-previews/${previewId}/dimensions`, {
        dim_id: dimId,
        value_mm: valueMm,
        history_op: historyOp,
        ...(drawing.preview?.revision ? { drawing_preview_revision: drawing.preview.revision } : {}),
      });
      if (!requestIsCurrent(request)) return;
      restoreRendererHistory();
      drawingRenderer?.handleDimensionUpdated(payload.update);
      // An accepted response may belong to a renderer retired during the request.
      publishRendererHistory();
      if (drawing.dimensionDrafts?.[dimId] === submittedDraft) delete drawing.dimensionDrafts[dimId];
      drawing.activeRequest = null;
      drawing.status = 'ready';
      drawing.errorMessage = '';
      drawing.preview = payload.preview;
      drawing.summary = `Updated ${payload.update.dim_id}. ${buildDrawingPreviewReadySummary(payload.preview, drawing.settings)}`;
      addLog({
        status: 'Drawing',
        message: `${payload.update.history_op === 'edit' ? 'Updated' : payload.update.history_op === 'undo' ? 'Undid' : 'Redid'} ${payload.update.dim_id} in the sheet-first workbench.`,
        tone: 'ok',
        time: 'drawing',
      });
      syncAll();
    } catch (error) {
      if (!requestIsCurrent(request)) return;
      drawing.activeRequest = null;
      drawing.status = 'error';
      drawing.errorMessage = recordDrawingFailure(error);
      drawing.summary = drawing.errorMessage;
      drawingRenderer?.clearPendingEdit();
      addLog({
        status: 'Drawing',
        message: error instanceof Error ? error.message : String(error),
        tone: 'warn',
        time: 'drawing',
      });
      syncAll();
    }
  }

  function syncDimensions() {
    const dimensions = drawing.preview?.dimensions || [];
    const owner = JSON.stringify([previewReference(drawing.preview || {}), drawingInputSnapshot(state.data.model, drawing.settings)]);
    if (drawing.dimensionDraftOwner !== owner) {
      drawing.dimensionDraftOwner = owner;
      drawing.dimensionDrafts = Object.create(null);
      drawing.dimensionFocus = '';
    }
    dimensionsElement.querySelectorAll('[data-action="drawing-apply-dimension"]').forEach((button) => {
      button.disabled = hasPendingRequest() || drawing.trackedRun.submitting || isDrawingPreviewStale(drawing, state.data.model);
    });
    const signature = JSON.stringify([owner, dimensions, drawing.preview?.editable_plan_available, isDrawingPreviewStale(drawing, state.data.model)]);
    if (dimensionsSignature === signature) return;
    dimensionsSignature = signature;
    if (!dimensions.length) {
      const note = document.createElement('p');
      note.className = 'inline-note';
      note.textContent = drawing.preview
        ? drawing.preview.editable_plan_available
          ? 'No editable dimension intent was found for this sheet.'
          : 'No editable preview plan is available, so this sheet remains preview-only.'
        : 'Generate a drawing to populate editable dimensions here.';
      dimensionsElement.replaceChildren(note);
      return;
    }

    dimensionsElement.replaceChildren(
      ...dimensions.map((dimension) => {
        const card = document.createElement('div');
        card.className = 'drawing-dimension-row';

        const copy = document.createElement('div');
        copy.className = 'drawing-dimension-copy';

        const label = document.createElement('p');
        label.className = 'list-label';
        const dimensionLabel = dimension.id || t('studio.drawing.dimension.unnamed');
        label.textContent = dimensionLabel;

        const meta = document.createElement('p');
        meta.className = 'list-copy';
        meta.textContent = `${dimension.feature || t('studio.drawing.dimension.feature-missing')}${dimension.required ? ` · ${t('studio.drawing.dimension.required')}` : ''}`;

        copy.append(label, meta);

        const controls = document.createElement('div');
        controls.className = 'drawing-dimension-controls';

        const input = document.createElement('input');
        input.className = 'studio-textarea drawing-dimension-input';
        input.type = 'number';
        input.step = '0.1';
        input.min = '0.01';
        input.value = drawing.dimensionDrafts[dimension.id] ?? formatNumber(dimension.value_mm);
        input.dataset.dimId = dimension.id;
        input.setAttribute('aria-label', t('studio.drawing.dimension.value', { dimension: dimensionLabel }));

        const applyButton = document.createElement('button');
        applyButton.className = 'action-button action-button-ghost';
        applyButton.type = 'button';
        applyButton.textContent = 'Apply';
        applyButton.dataset.action = 'drawing-apply-dimension';
        applyButton.dataset.dimId = dimension.id;
        applyButton.setAttribute('aria-label', t('studio.drawing.dimension.apply', { dimension: dimensionLabel }));
        applyButton.disabled = hasPendingRequest() || drawing.trackedRun.submitting || isDrawingPreviewStale(drawing, state.data.model);

        controls.append(input, applyButton);
        card.append(copy, controls);
        return card;
      })
    );
    const focused = [...dimensionsElement.querySelectorAll('input[data-dim-id]')].find((input) => input.dataset.dimId === drawing.dimensionFocus);
    focused?.focus();
  }

  function syncHistory() {
    if (!drawing.history.length) {
      const note = document.createElement('p');
      note.className = 'inline-note';
      note.textContent = 'Changes made on the sheet or dimension list will be recorded here.';
      historyElement.replaceChildren(note);
      return;
    }

    renderNoteList(
      historyElement,
      drawing.history
        .slice()
        .reverse()
        .map((entry, index) => ({
          label: `${entry.dimId}: ${entry.oldValue} -> ${entry.newValue}`,
          meta: drawing.history.length - index - 1 <= drawing.historyIndex ? 'Applied' : 'Undone',
        })),
      'Dimension history will appear here after the first change.'
    );
  }

  function syncSummary() {
    summaryElement.textContent = drawingWorkspaceSummary(drawing, state.data.model);
  }

  function syncTrackedStatus() {
    if (!trackedStatusElement) return;

    const presentation = deriveDrawingTrackedRunPresentation({
      drawing,
      recentJobs: state.data.recentJobs.items || [],
      jobMonitor: state.data.jobMonitor || {},
    });
    const trackedSettings = drawing.trackedRun.submittedDrawingSettings || drawing.settings;

    const rows = [
      ['Tracked status', presentation.title],
      ['Execution', presentation.copy],
      ['Tracked settings', `${(trackedSettings.views || []).join(', ') || 'front, top, right, iso'} • scale ${trackedSettings.scale || 'auto'} • section ${trackedSettings.section_assist ? 'on' : 'off'} • detail ${trackedSettings.detail_assist ? 'on' : 'off'}`],
      ['Tracked draw handoff', presentation.previewPlanCopy],
    ];

    if (presentation.meta) {
      rows.splice(1, 0, ['Tracked job', presentation.meta]);
    }

    trackedStatusElement.replaceChildren(
      ...rows.map(([label, value]) => {
        const row = document.createElement('div');
        row.className = 'info-row';

        const title = document.createElement('div');
        title.className = 'info-label';
        title.textContent = label;

        const wrap = document.createElement('div');
        wrap.className = 'info-value-wrap';

        const content = document.createElement('div');
        content.className = 'info-value';
        content.textContent = value;

        wrap.append(content);
        row.append(title, wrap);
        return row;
      })
    );

    if (presentation.canOpenArtifacts && presentation.job?.id) {
      const actions = document.createElement('div');
      actions.className = 'model-action-row';

      const button = document.createElement('button');
      button.className = 'action-button action-button-ghost';
      button.type = 'button';
      button.textContent = 'Open artifacts';
      button.dataset.action = 'drawing-open-tracked-artifacts';
      button.dataset.jobId = presentation.job.id;

      actions.append(button);
      trackedStatusElement.append(actions);
    }
  }

  function syncAll() {
    if (destroyed) {
      if (state.data.drawing === drawing) mountedDrawingWorkspaces.get(state)?.();
      return;
    }
    syncDrawingReference();
    // Shared history is canonical; rendering must never publish a pre-response copy.
    restoreRendererHistory();
    if (!hasPendingRequest()) drawingRenderer?.clearPendingEdit();
    if (drawing.activeRequest && drawing.activeRequest.input !== drawingInputSnapshot(state.data.model, drawing.settings)) {
      drawing.activeRequest = null;
      drawing.status = drawing.preview ? 'ready' : 'idle';
      drawing.summary = STALE_DRAWING_COPY;
      drawingRenderer?.clearPendingEdit();
    }
    onDraftChange();
    syncControls();
    syncSourceSummary();
    syncStatusSurfaces();
    syncSummary();
    syncEmptyState();
    syncCanvas();
    syncAnnotations();
    syncQa();
    syncDimensions();
    syncHistory();
    syncTrackedStatus();
    syncReportStatus();
    applyTranslations(root);
  }

  async function generateDrawing() {
    if (hasPendingRequest() || drawing.trackedRun.submitting) return;
    const configToml = String(state.data.model.configText || '').trim();
    if (!configToml) {
      drawing.status = 'error';
      drawing.errorMessage = 'Load an example or open a config before generating a drawing.';
      drawing.summary = drawing.errorMessage;
      syncAll();
      return;
    }

    syncSettingsFromControls();
    const request = startRequest();
    drawing.status = 'generating';
    drawing.errorMessage = '';
    drawing.summary = 'Generating drawing, sheet QA, and drawing-sidecar data...';
    syncAll();

    try {
      const payload = await postJson('/api/studio/drawing-preview', {
        config_toml: configToml,
        drawing_settings: request.settings,
        ...(canReusePreviewPlan() ? {
          drawing_preview_id: drawing.preview.id,
          drawing_preview_revision: drawing.preview.revision,
        } : {}),
      });
      if (!requestIsCurrent(request)) return;
      drawing.activeRequest = null;
      drawing.status = 'ready';
      drawing.preview = payload.preview;
      drawing.previewInputSnapshot = request.input;
      if (state.data.model.configText.trim() === configToml) {
        state.data.model.overview = payload.preview.overview || state.data.model.overview;
      }
      drawing.summary = buildDrawingPreviewReadySummary(payload.preview, drawing.settings);
      addLog({
        status: 'Drawing',
        message: `Generated a sheet for ${payload.preview.overview?.name || state.data.model.sourceName || 'the active config'} inside the dedicated Drawing workspace.`,
        tone: 'ok',
        time: 'drawing',
      });
      syncAll();
      const ownerDocument = canvasElement.ownerDocument;
      const previousFocus = ownerDocument.activeElement;
      const focusSheet = () => {
        if (!destroyed && canvasElement.isConnected
          && ownerDocument.activeElement === previousFocus && canvasElement.getClientRects().length) {
          canvasElement.focus();
        }
      };
      focusSheet();
      if (ownerDocument.activeElement !== canvasElement) requestAnimationFrame(focusSheet);
    } catch (error) {
      if (!requestIsCurrent(request)) return;
      drawing.activeRequest = null;
      drawing.status = 'error';
      drawing.errorMessage = recordDrawingFailure(error);
      drawing.summary = drawing.errorMessage;
      addLog({
        status: 'Drawing',
        message: error instanceof Error ? error.message : String(error),
        tone: 'warn',
        time: 'drawing',
      });
      syncAll();
    }
  }

  async function runTrackedDraw() {
    if (hasPendingRequest() || drawing.trackedRun.submitting) return;
    const configToml = String(state.data.model.configText || '').trim();
    if (!configToml) {
      drawing.errorMessage = 'Load an example or open a config before starting a tracked draw.';
      drawing.summary = drawing.errorMessage;
      syncAll();
      return;
    }

    syncSettingsFromControls();
    if (isDrawingPreviewStale(drawing, state.data.model)) return;
    const owner = drawing;
    const ownsSubmission = () => state.data.drawing === owner;
    drawing.trackedRun.submitting = true;
    drawing.trackedRun.error = '';
    drawing.summary = 'Submitting tracked draw while keeping the preview sheet available.';
    syncAll();

    try {
      const job = await submitTrackedJob({
        type: 'draw',
        configToml,
        drawingSettings: structuredClone(drawing.settings),
        drawingPreviewId: drawing.preview?.id || '',
        drawingPreviewRevision: drawing.preview?.revision || '',
        completionAction: {
          type: 'open-artifacts-on-success',
          route: 'artifacts',
        },
      });
      if (!ownsSubmission()) return;
      updateDrawingTrackedRunFromJob(drawing, job);
      drawing.errorMessage = '';
      drawing.summary = drawing.trackedRun.preservedEditedPreview
        ? 'Tracked draw queued with the edited preview plan preserved. Preview sheet stays available while the job runs.'
        : 'Tracked draw queued with the current TOML and drawing settings. Preview sheet stays available while the job runs.';
      addLog({
        status: 'Drawing',
        message: drawing.trackedRun.preservedEditedPreview
          ? `Queued tracked draw for ${state.data.model.sourceName || 'the active config'} with edited preview intent preserved.`
          : `Queued tracked draw for ${state.data.model.sourceName || 'the active config'} with the current sheet settings.`,
        tone: 'info',
        time: 'job',
      });
      syncAll();
    } catch (error) {
      if (!ownsSubmission()) return;
      drawing.trackedRun.submitting = false;
      drawing.trackedRun.error = error instanceof Error ? error.message : String(error);
      drawing.errorMessage = recordDrawingFailure(error);
      drawing.summary = `Tracked draw could not be queued: ${drawing.errorMessage}`;
      addLog({
        status: 'Drawing',
        message: drawing.summary,
        tone: 'warn',
        time: 'job',
      });
      syncAll();
    }
  }

  async function runTrackedReport() {
    const model = currentModel();
    const configToml = String(model.configText || '').trim();
    if (
      reportRunIsActive()
      || model.trackedRun.submitting
      || !configToml
      || drawing.status !== 'ready'
      || !drawing.preview?.svg
      || !drawing.preview?.revision
      || isDrawingPreviewStale(drawing, model)
    ) return;

    const submission = {};
    model.activeTrackedSubmission = submission;
    const ownsSubmission = () => state.data.model === model && model.activeTrackedSubmission === submission;
    model.trackedRun = {
      type: 'report',
      lastJobId: '',
      status: 'submitting',
      submitting: true,
      error: '',
    };
    syncAll();

    try {
      const job = await submitTrackedJob({
        type: 'report',
        configToml,
        drawingSettings: structuredClone(drawing.settings),
        drawingPreviewId: drawing.preview.id,
        drawingPreviewRevision: drawing.preview.revision,
        reportOptions: { include_drawing: true },
        options: {
          ...buildTrackedReportJobOptions({
            ...model.reportOptions,
            includeDrawing: true,
            includeDfm: true,
          }),
          full_quality: true,
        },
      });
      if (!ownsSubmission()) return;
      model.trackedRun = {
        type: 'report',
        lastJobId: job.id,
        status: job.status,
        submitting: false,
        error: '',
      };
      addLog({
        status: 'Drawing',
        message: `Queued a tracked report for ${model.sourceName || 'the active config'} after checking the drawing preview.`,
        tone: 'info',
        time: 'job',
      });
    } catch (error) {
      if (!ownsSubmission()) return;
      model.trackedRun = {
        ...model.trackedRun,
        submitting: false,
        error: recordDrawingFailure(error),
      };
      addLog({
        status: 'Drawing',
        message: model.trackedRun.error,
        tone: 'warn',
        time: 'job',
      });
    } finally {
      if (ownsSubmission()) syncAll();
    }
  }

  function handleClick(event) {
    const target = event.target instanceof Element ? event.target.closest('[data-action]') : null;
    if (!target) return;

    if (target.dataset.action === 'drawing-generate') {
      generateDrawing();
      return;
    }

    if (target.dataset.action === 'drawing-run-tracked') {
      runTrackedDraw();
      return;
    }

    if (target.dataset.action === 'drawing-run-report') {
      runTrackedReport();
      return;
    }

    if (target.dataset.action === 'drawing-open-tracked-artifacts' && target.dataset.jobId) {
      openJob(target.dataset.jobId, { route: 'artifacts' });
      return;
    }

    if (target.dataset.action === 'drawing-load-example') {
      loadSelectedExampleIntoSharedModel();
      syncAll();
      return;
    }

    if (target.dataset.action === 'drawing-open-config') {
      configFileInput?.click();
      return;
    }

    if (target.dataset.action === 'drawing-open-model') {
      navigateTo('model', { pendingFocus: 'config' });
      return;
    }

    if (target.dataset.action === 'drawing-fit') {
      drawingRenderer?.fitDrawing();
      return;
    }

    if (target.dataset.action === 'drawing-apply-dimension') {
      const dimId = target.dataset.dimId;
      const input = dimensionsElement.querySelector(`input[data-dim-id="${CSS.escape(dimId)}"]`);
      const valueMm = Number(input?.value || '');
      updateDimension({ dimId, valueMm, historyOp: 'edit' });
    }
  }

  async function handleChange(event) {
    const target = event.target;
    if (!(target instanceof HTMLElement)) return;

    if (target === exampleSelect) {
      state.data.examples.selectedId = exampleSelect.value;
      return;
    }

    if (target === configFileInput) {
      const [file] = [...(configFileInput.files || [])];
      if (file) {
        await loadConfigFileIntoSharedModel(file);
        syncAll();
        configFileInput.value = '';
      }
      return;
    }

    if (target.matches('[data-hook="drawing-view"], [data-hook="drawing-scale"], [data-hook="drawing-section-assist"], [data-hook="drawing-detail-assist"]')) {
      if (hasPendingRequest()) {
        syncControls();
        return;
      }
      syncSettingsFromControls();
      syncAll();
    }
  }

  function handleDraftInput(event) {
    const target = event.target;
    if (!target?.matches?.('input[data-dim-id]')) return;
    drawing.dimensionDrafts[target.dataset.dimId] = target.value;
    drawing.dimensionFocus = target.dataset.dimId;
  }

  root.addEventListener('input', handleDraftInput);
  root.addEventListener('click', handleClick);
  root.addEventListener('change', handleChange);

  drawingRenderer = createDrawingRenderer({
    state: viewerStore.state,
    drawingOverlayElement: root.querySelector('[data-hook="drawing-stage"]'),
    drawingContainerElement: canvasElement,
    drawingBomElement: bomElement,
    drawZoomLabelElement: zoomLabelElement,
    closeButton: null,
    zoomInButton: root.querySelector('[data-hook="drawing-zoom-in"]'),
    zoomOutButton: root.querySelector('[data-hook="drawing-zoom-out"]'),
    fitButton: root.querySelector('[data-hook="drawing-fit"]'),
    isDimensionEditingAvailable: () => Boolean(drawing.preview?.editable_plan_available)
      && !isDrawingPreviewStale(drawing, state.data.model)
      && !drawing.trackedRun.submitting,
    onStatus(message, tone = 'info') {
      drawing.summary = message;
      if (tone === 'error') {
        drawing.errorMessage = message;
      }
      syncSummary();
    },
    sendDimensionUpdate(payload) {
      updateDimension({
        dimId: payload.dimId,
        valueMm: payload.valueMm,
        historyOp: payload.historyOp || 'edit',
      });
    },
    getConfigToml() {
      return state.data.model.configText || '';
    },
    onDrawingStateChange({ dimensions }) {
      if (destroyed || state.data.drawing !== drawing) return;
      viewerStore.state.dimensions.history = dimensions.history;
      viewerStore.state.dimensions.index = dimensions.index;
      publishRendererHistory();
      syncHistory();
    },
  });

  root.dataset.drawingWorkspaceMounted = 'true';
  mountedDrawingWorkspaces.set(state, syncAll);
  syncAll();

  return {
    syncFromShell() {
      syncAll();
    },
    destroy() {
      destroyed = true;
      delete root.dataset.drawingWorkspaceMounted;
      if (mountedDrawingWorkspaces.get(state) === syncAll) mountedDrawingWorkspaces.delete(state);
      drawingRenderer?.destroy?.();
      root.removeEventListener('input', handleDraftInput);
      root.removeEventListener('click', handleClick);
      root.removeEventListener('change', handleChange);
    },
  };
}
