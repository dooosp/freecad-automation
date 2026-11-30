import { createHash } from 'node:crypto';
import { readFileSync } from 'node:fs';

const tableBytes = readFileSync(new URL('../../../scripts/standards/ks_tables.json', import.meta.url));
const table = JSON.parse(tableBytes);
const verifiedBytes = readFileSync(new URL('./verified-fit-scope.json', import.meta.url));
const verified = JSON.parse(verifiedBytes);
const directFits = new Set(verified.verified_bundled_classes);
export const fitVerificationReceipt = Object.freeze({
  sha256: createHash('sha256').update(verifiedBytes).digest('hex'), size_bytes: verifiedBytes.length,
});
export const fitTableReceipt = Object.freeze({
  sha256: createHash('sha256').update(tableBytes).digest('hex'), size_bytes: tableBytes.length,
});
const decimal = /^([+-]?)(\d+(?:\.\d*)?|\.\d+)(?:[eE]([+-]?\d+))?$/;
const magnitude = '(?:\\d+(?:\\.\\d*)?|\\.\\d+)(?:[eE][+-]?\\d+)?';
const symmetric = new RegExp('^(?:±|\\+/-)\\s*(' + magnitude + ')$');
const deviations = new RegExp('^([+-]' + magnitude + ')\\s*/\\s*([+-]' + magnitude + ')$');
const fit = /^(?:(?:KS\s*B\s*0401|ISO\s*286(?:-[12])?)\s+)?(?:(hole|shaft)\s+)?([a-z]\d{1,2})(?:\s*\/\s*([a-z]\d{1,2}))?(?:\s+(hole|shaft))?$/i;
// The independent inspection reviewer accepts at most 128 decimal positions on either side.
const positions = 128;

function normalized(coefficient, scale) {
  if (coefficient === 0n) return { coefficient, scale: 0 };
  while (scale > 0 && coefficient % 10n === 0n) {
    coefficient /= 10n;
    scale--;
  }
  const digits = (coefficient < 0n ? -coefficient : coefficient).toString().length;
  if (scale > positions || digits - scale > positions) return null;
  return { coefficient, scale };
}

function parseDecimal(value) {
  if (typeof value !== 'string' && typeof value !== 'number') return null;
  const text = String(value).trim();
  if (text.length > positions * 2) return null;
  const match = text.match(decimal);
  if (!match) return null;
  const exponent = Number(match[3] || 0);
  if (!Number.isSafeInteger(exponent) || Math.abs(exponent) > positions * 2) return null;
  const [integer, fraction = ''] = match[2].split('.');
  const scale = fraction.length - exponent;
  const coefficient = BigInt(match[1] + (integer || '0') + fraction);
  return scale < 0 ? normalized(coefficient * 10n ** BigInt(-scale), 0) : normalized(coefficient, scale);
}

function align(value, scale) {
  return value.coefficient * 10n ** BigInt(scale - value.scale);
}

function sum(a, b) {
  const scale = Math.max(a.scale, b.scale);
  return normalized(align(a, scale) + align(b, scale), scale);
}

function compare(a, b) {
  const scale = Math.max(a.scale, b.scale);
  return align(a, scale) - align(b, scale);
}

function format(value) {
  const { coefficient, scale } = value;
  if (!scale) return coefficient.toString();
  const digits = (coefficient < 0n ? -coefficient : coefficient).toString().padStart(scale + 1, '0');
  return (coefficient < 0n ? '-' : '') + digits.slice(0, -scale) + '.' + digits.slice(-scale);
}

export function sameNominalMillimetres(left, right) {
  const a = parseDecimal(left), b = parseDecimal(right);
  return Boolean(a && b && compare(a, b) === 0n);
}

export function fitCallout(tolerance) {
  return typeof tolerance === 'string' ? tolerance.trim().match(fit) : null;
}

function fitDeviations(nominal, match) {
  const [, prefix, first, second, suffix] = match;
  const role = (prefix || suffix)?.toLowerCase();
  if (prefix && suffix && prefix.toLowerCase() !== suffix.toLowerCase()) return { reason: 'ambiguous_fit' };
  const fits = second ? [first, second] : [first];
  const kind = code => code[0] === code[0].toUpperCase() ? 'hole' : 'shaft';
  if (second && (!role || kind(first) === kind(second))) return { reason: 'ambiguous_fit' };
  if (!fits.every(code => directFits.has(code) || Object.hasOwn(verified.verified_hole_upper_um_in_band_order, code))) {
    return { reason: 'unsupported_fit' };
  }
  const selected = fits.find(code => !role || role === kind(code));
  if (!selected) return { reason: 'ambiguous_fit' };
  const [, letter, grade] = selected.match(/^([a-z])(\d+)$/i);
  const [minimum, maximum] = verified.nominal_mm;
  if (compare(nominal, parseDecimal(minimum)) < 0n || compare(nominal, parseDecimal(maximum)) > 0n) {
    return { reason: 'fit_diameter_outside_table' };
  }
  const index = verified.band_upper_mm.findIndex(high => compare(nominal, parseDecimal(high)) <= 0n);
  const hole = kind(selected) === 'hole';
  const row = (hole ? table.hole_fits : table.shaft_fits)[letter];
  const verifiedUpper = verified.verified_hole_upper_um_in_band_order[selected]?.[index];
  const deviation = verifiedUpper ?? row?.[grade]?.[index];
  const width = table.it_grades[grade]?.[index];
  if (!Number.isInteger(deviation) || !Number.isInteger(width)) return { reason: 'unsupported_fit' };
  const upperGiven = verifiedUpper !== undefined || (!hole && row._type === 'upper');
  const lower = upperGiven ? deviation - width : deviation;
  return [normalized(BigInt(lower), 3), normalized(BigInt(lower + width), 3)];
}

function exactInches(value) {
  // Dividing a decimal millimetre value by 25.4 multiplies it by 5/127.
  const numerator = value.coefficient * 5n;
  return numerator % 127n === 0n ? normalized(numerator / 127n, value.scale) : null;
}

export function parseInspectionTolerance({ targetMm, tolerance, unit = 'mm' }) {
  if (!['mm', 'in', 'inch'].includes(unit)) return { reason: 'unsupported_unit' };
  if (tolerance == null || tolerance === '') return { reason: 'missing_explicit_tolerance' };
  if (typeof tolerance !== 'string') return { reason: 'unsupported_tolerance' };
  let text = tolerance.trim().replaceAll('−', '-');
  if (!text) return { reason: 'missing_explicit_tolerance' };
  const nominal = parseDecimal(targetMm);
  if (!nominal) return { reason: 'invalid_nominal' };
  const explicitUnit = text.match(/\s*(mm|inch|in)$/i);
  if (explicitUnit) text = text.slice(0, explicitUnit.index).trim();
  const pm = text.match(symmetric);
  const pair = text.match(deviations);
  let offsets;
  if (pm) {
    offsets = [parseDecimal('-' + pm[1]), parseDecimal(pm[1])];
  } else if (pair) {
    offsets = [parseDecimal(pair[2]), parseDecimal(pair[1])];
  } else {
    const callout = !explicitUnit && fitCallout(text);
    if (!callout) return { reason: 'unsupported_tolerance' };
    offsets = fitDeviations(nominal, callout);
    if (offsets.reason) return offsets;
  }
  if (!offsets.every(Boolean) || compare(offsets[0], offsets[1]) > 0n) return { reason: 'invalid_deviations' };
  if (explicitUnit && explicitUnit[1].toLowerCase() !== 'mm') {
    offsets = offsets.map(offset => normalized(offset.coefficient * 254n, offset.scale + 1));
    if (!offsets.every(Boolean)) return { reason: 'limits_outside_decimal_range' };
  }
  const bounds = offsets.map(offset => sum(nominal, offset));
  if (!bounds.every(Boolean)) return { reason: 'limits_outside_decimal_range' };
  const converted = unit === 'mm' ? bounds : bounds.map(exactInches);
  const exact = converted.every(Boolean);
  const [lower, upper] = (exact ? converted : bounds).map(format);
  if ([lower, upper].some(v => v.length > positions * 2)) return { reason: 'limits_outside_decimal_range' };
  return { lower, upper, unit: exact ? unit : 'mm' };
}
