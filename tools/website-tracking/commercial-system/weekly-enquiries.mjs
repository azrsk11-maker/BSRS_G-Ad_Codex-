/** Offline commercial counts over exact, separately reviewed intake and classification extracts. */
import {createHash} from 'node:crypto';
import {parseStrictJSON} from '../evidence-json.mjs';
import {reportWindow} from './report.mjs';

const REVIEW_FIELDS = [
  'schema', 'scope', 'source_ref', 'approval_ref', 'accepted_sha256', 'classification_sha256', 'complete',
  'coverage_from_utc', 'coverage_to_utc', 'evidence_as_of_utc', 'reviewed_at_utc', 'valid_until_utc',
];
const ACCEPTED_FIELDS = ['case_key', 'accepted_event_key', 'accepted_at_utc', 'is_test'];
const CLASSIFIED_FIELDS = ['case_key', 'accepted_event_key', 'reason_code', 'evidence_ref'];
const GENUINE = ['GENUINE_QUALIFIED', 'GENUINE_NURTURE', 'GENUINE_NO_CURRENT_INVENTORY'];
const REASONS = [
  ...GENUINE, 'OWNER_MANDATE_POTENTIAL', 'AUTHORIZED_PARTNER', 'EMPLOYMENT_ENQUIRY',
  'VENDOR_SOLICITATION', 'WRONG_SERVICE_CONFIRMED', 'DUPLICATE_MERGED', 'SUSPECTED_SPAM_REVIEW',
  'UNREACHABLE_AFTER_DOCUMENTED_ATTEMPTS', 'HANDLING_FAILURE',
];
const MAX_ROWS = 10_000;
const MAX_REVIEW_BYTES = 16 * 1024;
const MAX_EXTRACT_BYTES = 8 * 1024 * 1024;
const UTC = /^(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2})(?:\.(\d{1,6}))?Z$/;
const WEEK_MS = 7 * 86_400_000;
const sha256 = bytes => createHash('sha256').update(bytes).digest('hex');
const opaque = value => typeof value === 'string' && /^[a-zA-Z0-9][a-zA-Z0-9:_-]{0,127}$/.test(value);
const digest = value => typeof value === 'string' && /^[a-f0-9]{64}$/.test(value);
const exact = (value, fields) => value !== null && typeof value === 'object' && !Array.isArray(value) &&
  Object.keys(value).length === fields.length && fields.every(field => Object.hasOwn(value, field));

class EnquiryEvidenceError extends Error {}
function require(condition, code) {
  if (!condition) throw new EnquiryEvidenceError(code);
}

function utcMicros(value) {
  const match = typeof value === 'string' && UTC.exec(value);
  require(match, 'ENQUIRY_TIMESTAMP_INVALID');
  const millis = Date.parse(value);
  require(Number.isFinite(millis) && new Date(millis).toISOString().slice(0, 19) === match[1],
    'ENQUIRY_TIMESTAMP_INVALID');
  const fraction = match[2] ?? '';
  return BigInt(millis) * 1000n + BigInt(fraction.padEnd(6, '0').slice(3));
}

function snapshot(bytes, limit) {
  require(Buffer.isBuffer(bytes) && bytes.length <= limit, 'ENQUIRY_EXTRACT_BYTES_REQUIRED');
  return Buffer.from(bytes);
}

function readJson(bytes) {
  return parseStrictJSON(new TextDecoder('utf-8', {fatal: true, ignoreBOM: true}).decode(bytes));
}

function extractRows(bytes, expectedDigest) {
  const pinned = snapshot(bytes, MAX_EXTRACT_BYTES);
  require(sha256(pinned) === expectedDigest, 'ENQUIRY_EXTRACT_HASH_MISMATCH');
  const rows = readJson(pinned);
  require(Array.isArray(rows) && rows.length <= MAX_ROWS, 'ENQUIRY_EXTRACT_ROWS_INVALID');
  return rows;
}

function uniqueRow(rows, row, fields) {
  const previous = rows.get(row.case_key);
  if (previous === undefined) {
    rows.set(row.case_key, row);
    return true;
  }
  require(fields.every(field => row[field] === previous[field]), 'ENQUIRY_CASE_ID_CONFLICT');
  return false;
}

function countEnquiries(acceptedRows, classificationRows, from, to) {
  const accepted = new Map();
  const eventKeys = new Set();
  let distinctEnquiries = 0;
  for (const row of acceptedRows) {
    require(exact(row, ACCEPTED_FIELDS) && opaque(row.case_key) &&
      opaque(row.accepted_event_key) && typeof row.is_test === 'boolean', 'ENQUIRY_ACCEPTED_FIELDS_INVALID');
    const when = utcMicros(row.accepted_at_utc);
    require(from <= when && when < to, 'ENQUIRY_ACCEPTED_OUTSIDE_WEEK');
    if (!uniqueRow(accepted, row, ACCEPTED_FIELDS)) continue;
    require(!eventKeys.has(row.accepted_event_key), 'ENQUIRY_ACCEPTED_EVENT_CONFLICT');
    eventKeys.add(row.accepted_event_key);
    if (!row.is_test) distinctEnquiries++;
  }

  const classifications = new Map();
  const reasonCounts = Object.fromEntries(REASONS.map(reason => [reason, 0]));
  for (const row of classificationRows) {
    require(exact(row, CLASSIFIED_FIELDS) && opaque(row.case_key) &&
      opaque(row.accepted_event_key) && opaque(row.evidence_ref) &&
      typeof row.reason_code === 'string' && Object.hasOwn(reasonCounts, row.reason_code),
    'ENQUIRY_CLASSIFICATION_FIELDS_INVALID');
    const receipt = accepted.get(row.case_key);
    require(receipt && !receipt.is_test && receipt.accepted_event_key === row.accepted_event_key,
      'ENQUIRY_CLASSIFICATION_RECEIPT_MISMATCH');
    if (uniqueRow(classifications, row, CLASSIFIED_FIELDS)) reasonCounts[row.reason_code]++;
  }
  require(classifications.size === distinctEnquiries, 'ENQUIRY_CLASSIFICATION_COVERAGE_INCOMPLETE');
  return {
    reasonCounts,
    metrics: {
      durably_accepted_enquiries: distinctEnquiries,
      genuine_reason_coded_enquiries: GENUINE.reduce((sum, reason) => sum + reasonCounts[reason], 0),
      employment_enquiries: reasonCounts.EMPLOYMENT_ENQUIRY,
    },
  };
}

const unknownMetrics = () => ({
  durably_accepted_enquiries: null, genuine_reason_coded_enquiries: null, employment_enquiries: null,
});
const unknownRate = () => ({numerator: null, denominator: null});
const unknown = hold => ({
  status: 'UNKNOWN', hold, metrics: unknownMetrics(), reason_counts: null, employment_rate: unknownRate(), evidence: null,
});

function calculate(window, {reviewBytes, approvedReviewSha256, acceptedBytes, classificationBytes, now_utc}) {
  const reviewSnapshot = snapshot(reviewBytes, MAX_REVIEW_BYTES);
  const review = readJson(reviewSnapshot);
  require(exact(review, REVIEW_FIELDS) && review.schema === 'bsre-weekly-enquiry-review-v1' &&
    ['business', 'fixture'].includes(review.scope) && opaque(review.source_ref) &&
    opaque(review.approval_ref) && digest(review.accepted_sha256) &&
    digest(review.classification_sha256), 'ENQUIRY_REVIEW_INVALID');
  const fixture = review.scope === 'fixture';
  const reviewDigest = sha256(reviewSnapshot);
  require(fixture || reviewDigest === approvedReviewSha256, 'ENQUIRY_OWNER_APPROVAL_REQUIRED');

  require(window?.timezone === 'Asia/Dubai' && window.end_exclusive === true, 'ENQUIRY_WEEK_REQUIRED');
  const bounds = reportWindow(window);
  const from = utcMicros(review.coverage_from_utc);
  const to = utcMicros(review.coverage_to_utc);
  require(bounds.to - bounds.from === WEEK_MS && from === BigInt(bounds.from) * 1000n &&
    to === BigInt(bounds.to) * 1000n, 'ENQUIRY_WEEK_REQUIRED');
  const asOf = utcMicros(review.evidence_as_of_utc);
  const reviewed = utcMicros(review.reviewed_at_utc);
  const now = utcMicros(now_utc);
  const expiry = utcMicros(review.valid_until_utc);
  require(review.complete === true && to <= asOf && asOf <= reviewed && reviewed <= now && now < expiry,
    'ENQUIRY_COVERAGE_INCOMPLETE_OR_STALE');

  const {metrics, reasonCounts} = countEnquiries(extractRows(acceptedBytes, review.accepted_sha256),
    extractRows(classificationBytes, review.classification_sha256), from, to);
  return {
    status: fixture ? 'SYNTHETIC_FIXTURE_ONLY' : 'CALCULATED_OFFLINE_REVIEWED_EXTRACT',
    hold: null,
    metrics: fixture ? unknownMetrics() : metrics,
    reason_counts: fixture ? null : reasonCounts,
    employment_rate: fixture ? unknownRate() : {
      numerator: metrics.employment_enquiries, denominator: metrics.durably_accepted_enquiries || null,
    },
    ...(fixture ? {fixture_counts: metrics, fixture_reason_counts: reasonCounts} : {}),
    evidence: {
      review_sha256: reviewDigest,
      accepted_sha256: review.accepted_sha256,
      classification_sha256: review.classification_sha256,
      evidence_as_of_utc: review.evidence_as_of_utc,
      source_truth_independently_verified: false,
    },
  };
}

export function withWeeklyEnquiryReport(base, options) {
  let enquiries;
  if (base?.status !== 'CALCULATED_OFFLINE_NOT_RECONCILED_WITH_PROVIDER') {
    enquiries = unknown('COMMERCIAL_WINDOW_UNAVAILABLE');
  } else {
    try {
      enquiries = options == null ? unknown('ENQUIRY_COVERAGE_UNAVAILABLE') : calculate(base.window, options);
    } catch (error) {
      enquiries = unknown(error instanceof EnquiryEvidenceError ? error.message : 'ENQUIRY_EXTRACT_INVALID');
    }
  }
  return {...base, weekly_enquiries: enquiries};
}
