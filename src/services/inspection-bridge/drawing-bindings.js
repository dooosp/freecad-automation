import {
  currentTraceability, hasPcbRuntimeContext, isFrontPlateLinearRequirement, isPcbDimensionRequirement,
  isStandoffHeightRequirement, runtimePcbDimensionRequirements, runtimePlateThicknessRequirements,
  runtimeStandoffHeightRequirements,
} from '../drawing/current-traceability.js';
import { sameNominalMillimetres } from './tolerance-parser.js';

const nameKey = value => typeof value === 'string' ? value.normalize('NFKC').toLowerCase()
  .replace(/\bstand[-\s]off\b/g, 'standoff').replace(/[^\p{L}\p{N}]+/gu, ' ').trim() : '';
const unique = list => list.length === 1 ? list[0] : null;

function featureMembers(value) {
  if (typeof value !== 'string') return null;
  const members = value.split(',').map(id => id.trim()).sort();
  return members.every(Boolean) && new Set(members).size === members.length ? members : null;
}

function sameFeatures(left, right) {
  const a = featureMembers(left), b = featureMembers(right);
  return a && b && a.length === b.length && a.every((id, i) => id === b[i]);
}

export function matchingIntent(critical, dimensions) {
  const name = nameKey(critical.name);
  return unique(dimensions.filter(d => d.id === critical.id.trim()
    || (name && (name === nameKey(d.id) || name === nameKey(d.label)))));
}

export function drawingBindingResolver({ trace, catalog, intent, svg, dimensionMap, labels }) {
  const dimensions = intent.required_dimensions;
  if (!dimensionMap || !Array.isArray(trace.dimensions) || !Array.isArray(dimensionMap.plan_dimensions)) return () => null;
  const measured = new Map([
    ...runtimePlateThicknessRequirements(dimensions, trace, dimensionMap, svg),
    ...runtimeStandoffHeightRequirements(dimensions, trace, dimensionMap, svg),
    ...runtimePcbDimensionRequirements(dimensions, trace, dimensionMap, svg),
  ]);
  const verified = currentTraceability(trace, dimensionMap, svg, new Map()).links;
  const pcb = hasPcbRuntimeContext(intent, dimensionMap, trace);
  const featureIds = catalog.features.map(f => f.feature_id);
  function matchOther(requirement) {
    // A failed specialized measurement must never fall through to a looser text/ID match.
    if ((pcb && isPcbDimensionRequirement(requirement)) || isStandoffHeightRequirement(requirement)
        || isFrontPlateLinearRequirement(requirement)) return null;
    const entry = unique(dimensionMap.plan_dimensions.filter(d => d.dim_id === requirement.id));
    const link = unique(verified.filter(d => d.dim_id === requirement.id));
    const evidence = link?.evidence, runtime = entry?.runtime_binding;
    if (!entry || !link || !evidence?.measurement || !evidence.model_object_id
        || runtime?.source !== 'freecad_runtime' || runtime.status !== 'resolved'
        || evidence.source !== runtime.source || evidence.status !== runtime.status
        || evidence.model_object_id !== runtime.model_object_id || evidence.measurement !== runtime.measurement
        || !sameNominalMillimetres(runtime.measured_mm, evidence.model_value_mm)) return null;
    return { entry, link };
  }
  return (requirement, nominal) => {
    if (!requirement || !sameNominalMillimetres(nominal, requirement.value_mm)) return null;
    const match = measured.get(requirement.id) || matchOther(requirement);
    if (!match) return null;
    const { entry, link } = match;
    if (trace.links.filter(row => row?.dim_id === entry.dim_id).length !== 1
        || dimensionMap.plan_dimensions.filter(row => row?.dim_id === entry.dim_id).length !== 1) return null;
    const recorded = unique(trace.dimensions.filter(d => d.dim_id === entry.dim_id));
    const label = unique(labels.filter(s => s.dimension_id === entry.dim_id && s.view === requirement.view));
    if (!label || !recorded || !link.feature_id || link.source !== 'freecad_runtime'
        || link.status !== 'rendered' || link.rendered !== true || entry.status !== 'rendered' || entry.rendered !== true
        || recorded.status !== 'rendered' || recorded.rendered !== true || recorded.view !== requirement.view
        || entry.view !== requirement.view || entry.style !== requirement.dimension_type
        || !sameFeatures(recorded.feature, entry.feature) || !sameFeatures(entry.feature, requirement.feature)
        || !sameFeatures(entry.feature, link.feature_id) || (label.feature_id && !sameFeatures(label.feature_id, link.feature_id))
        || !sameNominalMillimetres(entry.value_mm, nominal) || !sameNominalMillimetres(recorded.value_mm, nominal)
        || !sameNominalMillimetres(link.evidence?.model_value_mm, nominal)) return null;
    const members = featureMembers(link.feature_id);
    if (!members.every(id => id && featureIds.filter(feature => feature === id).length === 1)) return null;
    return { ...label, feature_id: label.feature_id || link.feature_id };
  };
}
