/** Observed acquisition payback for a Finance-reviewed monthly cohort. */
import {createHash} from 'node:crypto';
import {parseStrictJSON} from '../evidence-json.mjs';
import {reportInstantMicros} from './report.mjs';

const REVIEW_FIELDS = [
  'schema', 'approval_ref', 'finance_policy_approval_ref', 'cohort_ref', 'cohort_month',
  'coverage_from_dubai', 'coverage_through_dubai', 'complete_acquisition_costs',
  'complete_collected_contribution', 'contribution_basis', 'acquisition_sha256', 'contribution_sha256',
  'evidence_as_of_utc', 'reviewed_at_utc', 'valid_until_utc',
];
const ROW_FIELDS = ['posting_ref', 'cohort_ref', 'effective_date', 'kind', 'amount_minor'];
const ACQUISITION_KINDS = new Map([
  ['MEDIA_OUTLAY', {field: 'media', sign: 1n}],
  ['MEDIA_CREDIT', {field: 'media', sign: -1n}],
  ['NONMEDIA_OUTLAY', {field: 'nonmedia', sign: 1n}],
  ['NONMEDIA_CREDIT', {field: 'nonmedia', sign: -1n}],
]);
const CONTRIBUTION_KINDS = new Set(['SETTLED_CONTRIBUTION', 'SETTLED_CONTRIBUTION_ADJUSTMENT']);
const MAX_REVIEW_BYTES = 16 * 1024;
const MAX_EXTRACT_BYTES = 8 * 1024 * 1024;
const MAX_ROWS = 10_000;
const DAY_MS = 86_400_000;
const DUBAI_OFFSET_MS = 4 * 3_600_000;
const MAX_SAFE = BigInt(Number.MAX_SAFE_INTEGER);
const sha256 = bytes => createHash('sha256').update(bytes).digest('hex');
const digest = value => typeof value === 'string' && /^[a-f0-9]{64}$/.test(value);
const opaque = value => typeof value === 'string' && /^[a-zA-Z][a-zA-Z0-9:_-]{0,100}$/.test(value);
const exact = (value, fields) => value !== null && typeof value === 'object' && !Array.isArray(value) &&
  Object.keys(value).length === fields.length && fields.every(field => Object.hasOwn(value, field));

class PaybackEvidenceError extends Error {}
function require(condition, code) {
  if (!condition) throw new PaybackEvidenceError(code);
}

function readBoundJson(value, limit, expectedDigest) {
  require(Buffer.isBuffer(value) && value.length <= limit, 'PAYBACK_EVIDENCE_BYTES_REQUIRED');
  const bytes = Buffer.from(value);
  require(sha256(bytes) === expectedDigest, 'PAYBACK_EVIDENCE_HASH_MISMATCH');
  return parseStrictJSON(new TextDecoder('utf-8', {fatal: true, ignoreBOM: true}).decode(bytes));
}

function utc(value) {
  require(typeof value === 'string' && value.endsWith('Z'), 'PAYBACK_UTC_REQUIRED');
  return reportInstantMicros(value);
}

function dubaiMidnight(value) {
  require(typeof value === 'string' && /^\d{4}-\d{2}-\d{2}$/.test(value), 'PAYBACK_DUBAI_DATE_REQUIRED');
  return Number(reportInstantMicros(value + 'T00:00:00+04:00') / 1000n);
}

function validateReview(review, nowUtc) {
  require(exact(review, REVIEW_FIELDS) && review.schema === 'bsre-monthly-cohort-payback-review-v1' &&
    opaque(review.approval_ref) && opaque(review.finance_policy_approval_ref) && opaque(review.cohort_ref) &&
    typeof review.cohort_month === 'string' && /^\d{4}-\d{2}$/.test(review.cohort_month) &&
    digest(review.acquisition_sha256) && digest(review.contribution_sha256), 'PAYBACK_REVIEW_INVALID');
  require(review.contribution_basis === 'settled_contribution_before_acquisition' &&
    review.complete_acquisition_costs === true && review.complete_collected_contribution === true,
  'PAYBACK_COMPLETE_INDEPENDENT_SOURCES_REQUIRED');
  const from = dubaiMidnight(review.coverage_from_dubai);
  const through = dubaiMidnight(review.coverage_through_dubai);
  const cohortStart = dubaiMidnight(review.cohort_month + '-01');
  const nextMonth = new Date(cohortStart + DUBAI_OFFSET_MS);
  nextMonth.setUTCMonth(nextMonth.getUTCMonth() + 1);
  require(from <= cohortStart && through + DAY_MS >= nextMonth.getTime() - DUBAI_OFFSET_MS,
    'PAYBACK_COMPLETE_COHORT_MONTH_REQUIRED');

  const asOf = utc(review.evidence_as_of_utc);
  const reviewedAt = utc(review.reviewed_at_utc);
  const now = utc(nowUtc);
  require(BigInt(through + DAY_MS) * 1000n <= asOf && asOf <= reviewedAt &&
    reviewedAt <= now && now < utc(review.valid_until_utc), 'PAYBACK_REVIEW_INCOMPLETE_OR_STALE');
  return {from, through};
}

function readRows(bytes, expectedDigest) {
  const rows = readBoundJson(bytes, MAX_EXTRACT_BYTES, expectedDigest);
  require(Array.isArray(rows) && rows.length <= MAX_ROWS, 'PAYBACK_EVIDENCE_ROWS_INVALID');
  return rows;
}

function addRows(days, postings, rows, source, cohortRef, {from, through}) {
  for (const row of rows) {
    require(exact(row, ROW_FIELDS) && opaque(row.posting_ref) && row.cohort_ref === cohortRef &&
      Number.isSafeInteger(row.amount_minor) && row.amount_minor !== 0 && Math.abs(row.amount_minor) <= 1e12,
    'PAYBACK_POSTING_INVALID');
    const day = dubaiMidnight(row.effective_date);
    require(from <= day && day <= through, 'PAYBACK_POSTING_OUTSIDE_REVIEWED_DAYS');
    const prior = postings.get(row.posting_ref);
    if (prior !== undefined) {
      require(prior.source === source && ROW_FIELDS.every(field => prior.row[field] === row[field]),
        'PAYBACK_POSTING_CONFLICT');
      continue;
    }
    const totals = days.get(day) ?? {media: 0n, nonmedia: 0n, contribution: 0n};
    if (source === 'acquisition') {
      const kind = ACQUISITION_KINDS.get(row.kind);
      require(kind && row.amount_minor > 0, 'PAYBACK_ACQUISITION_POSTING_INVALID');
      totals[kind.field] += BigInt(row.amount_minor) * kind.sign;
    } else {
      require(CONTRIBUTION_KINDS.has(row.kind), 'PAYBACK_SETTLED_CONTRIBUTION_REQUIRED');
      totals.contribution += BigInt(row.amount_minor);
    }
    days.set(day, totals);
    postings.set(row.posting_ref, {row, source});
  }
}

function minorUnits(value) {
  require(-MAX_SAFE <= value && value <= MAX_SAFE, 'PAYBACK_AGGREGATE_OVERFLOW');
  return Number(value);
}

function dubaiDate(midnight) {
  return midnight === null ? null : new Date(midnight + DUBAI_OFFSET_MS).toISOString().slice(0, 10);
}

function summarize(days) {
  let media = 0n;
  let nonmedia = 0n;
  let contribution = 0n;
  let firstOutlay = null;
  let firstBreakeven = null;
  let coveredSince = null;
  for (const day of [...days.keys()].sort((left, right) => left - right)) {
    const totals = days.get(day);
    media += totals.media;
    nonmedia += totals.nonmedia;
    contribution += totals.contribution;
    require(media >= 0n && nonmedia >= 0n, 'PAYBACK_ACQUISITION_CREDIT_WITHOUT_OUTLAY');
    const outlay = media + nonmedia;
    if (outlay > 0n) firstOutlay ??= day;
    if (outlay > 0n && contribution >= outlay) {
      firstBreakeven ??= day;
      coveredSince ??= day;
    } else {
      coveredSince = null;
    }
  }
  const netOutlay = media + nonmedia;
  const coverageStatus = netOutlay === 0n ? 'NO_NET_ACQUISITION_OUTLAY'
    : coveredSince === null ? 'NOT_COVERED_AS_OF' : 'COVERED_AS_OF';
  return {
    media_outlay_minor: minorUnits(media),
    nonmedia_outlay_minor: minorUnits(nonmedia),
    net_acquisition_outlay_minor: minorUnits(netOutlay),
    settled_contribution_minor: minorUnits(contribution),
    balance_minor: minorUnits(contribution - netOutlay),
    first_observed_breakeven_date: dubaiDate(firstBreakeven),
    covered_since_date: dubaiDate(coveredSince),
    days_from_first_outlay_to_coverage: coveredSince === null ? null : (coveredSince - firstOutlay) / DAY_MS,
    coverage_status: coverageStatus,
  };
}

/** Computes observed payback once Finance independently attests the complete cohort evidence. */
export function monthlyCohortPayback(options = {}) {
  try {
    const {reviewBytes, approvedReviewSha256, acquisitionBytes, contributionBytes, now_utc} = options;
    const review = readBoundJson(reviewBytes, MAX_REVIEW_BYTES, approvedReviewSha256);
    const bounds = validateReview(review, now_utc);
    const days = new Map();
    const postings = new Map();
    addRows(days, postings, readRows(acquisitionBytes, review.acquisition_sha256), 'acquisition', review.cohort_ref, bounds);
    addRows(days, postings, readRows(contributionBytes, review.contribution_sha256), 'contribution', review.cohort_ref, bounds);
    return {
      status: 'CALCULATED_OFFLINE_REVIEWED_COHORT',
      cohort_month: review.cohort_month,
      coverage_through_dubai: review.coverage_through_dubai,
      metrics: summarize(days),
      evidence: {
        review_sha256: approvedReviewSha256,
        acquisition_sha256: review.acquisition_sha256,
        contribution_sha256: review.contribution_sha256,
        evidence_as_of_utc: review.evidence_as_of_utc,
        source_truth_independently_verified: false,
      },
      network_calls: 0,
      production_writes: 0,
    };
  } catch (error) {
    return {
      status: 'HOLD',
      hold: error instanceof PaybackEvidenceError ? error.message : 'PAYBACK_FINANCE_EVIDENCE_INVALID',
      metrics: null,
      network_calls: 0,
      production_writes: 0,
    };
  }
}
