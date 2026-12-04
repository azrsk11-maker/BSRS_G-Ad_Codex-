/** Match approved closing evidence to one complete Dubai reporting period. */
import {createHash} from 'node:crypto';
import {parseStrictJSON} from '../evidence-json.mjs';
import {reportDubaiMonth, reportInstantMicros, reportWindow} from './report.mjs';
import {segmentFinanceInputHash} from './segments.mjs';

const CLOSE_REVIEW_FIELDS = [
  'schema', 'approval_ref', 'source_ref', 'complete', 'ledger_sha256', 'coverage_from_utc',
  'coverage_to_utc', 'evidence_as_of_utc', 'reviewed_at_utc', 'valid_until_utc',
];
const CLOSE_ROW_FIELDS = [
  'outcome_id', 'transaction_ref', 'stage', 'source_kind', 'source_evidence_ref',
  'occurred_at_utc', 'recorded_at_utc', 'is_test', 'adjusts_outcome_id',
];
const MAX_REVIEW_BYTES = 16 * 1024;
const MAX_CLOSE_LEDGER_BYTES = 8 * 1024 * 1024;
const MAX_TRANSACTIONS = 10_000;
const WEEK_MS = 7 * 86_400_000;
const MONTH_REVIEW = 'bsre-monthly-closing-ledger-review-v1';
const WEEK_REVIEW = 'bsre-weekly-closing-ledger-review-v1';
const sha256 = bytes => createHash('sha256').update(bytes).digest('hex');
const digest = value => typeof value === 'string' && /^[a-f0-9]{64}$/.test(value);
const opaque = value => typeof value === 'string' && /^[a-zA-Z][a-zA-Z0-9:_-]{0,100}$/.test(value);
const ledgerRef = value => typeof value === 'string' && /^[a-zA-Z0-9][a-zA-Z0-9:_-]{0,100}$/.test(value);
const outcomeId = value => typeof value === 'string' &&
  /^[a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{12}$/.test(value);
const exact = (value, fields) => value !== null && typeof value === 'object' && !Array.isArray(value) &&
  Object.keys(value).length === fields.length && fields.every(field => Object.hasOwn(value, field));

export class CohortEvidenceError extends Error {}
function require(condition, code) {
  if (!condition) throw new CohortEvidenceError(code);
}

function utc(value) {
  require(typeof value === 'string' && value.endsWith('Z'), 'COLLECTION_LAG_UTC_REQUIRED');
  return reportInstantMicros(value);
}

function readJson(bytes) {
  return parseStrictJSON(new TextDecoder('utf-8', {fatal: true, ignoreBOM: true}).decode(bytes));
}

function evidenceInstant(value) {
  require(typeof value === 'string' && /T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?Z$/.test(value),
    'COLLECTION_LAG_CLOSE_LEDGER_CLOCK_INVALID');
  return reportInstantMicros(value);
}

export function reconcileClosingLedger({ledgerBytes, reviewBytes, approvedReviewSha256} = {},
  {boundReviewHash, bounds, asOf, nowUtc, reviewSchema = MONTH_REVIEW}, cohort, onOutcomeIds) {
  require(Buffer.isBuffer(reviewBytes) && reviewBytes.length <= MAX_REVIEW_BYTES &&
    Buffer.isBuffer(ledgerBytes) && ledgerBytes.length <= MAX_CLOSE_LEDGER_BYTES,
  'COLLECTION_LAG_CLOSE_LEDGER_REQUIRED');
  const reviewSnapshot = Buffer.from(reviewBytes);
  const reviewHash = sha256(reviewSnapshot);
  require(reviewHash === approvedReviewSha256 && (boundReviewHash === undefined || reviewHash === boundReviewHash),
    'COLLECTION_LAG_CLOSE_REVIEW_HASH_MISMATCH');
  const closure = readJson(reviewSnapshot);
  require(exact(closure, CLOSE_REVIEW_FIELDS) && closure.schema === reviewSchema &&
    ledgerRef(closure.approval_ref) && ledgerRef(closure.source_ref) && digest(closure.ledger_sha256),
  'COLLECTION_LAG_CLOSE_REVIEW_INVALID');
  require(utc(closure.coverage_from_utc) === bounds.from && utc(closure.coverage_to_utc) === bounds.to,
    reviewSchema === MONTH_REVIEW ? 'COLLECTION_LAG_CLOSE_REVIEW_MONTH_MISMATCH' : 'WEEKLY_CLOSE_REVIEW_WEEK_MISMATCH');
  const reviewedAt = utc(closure.reviewed_at_utc);
  const now = utc(nowUtc);
  require(closure.complete === true && utc(closure.evidence_as_of_utc) === asOf &&
    asOf <= reviewedAt && reviewedAt <= now && now < utc(closure.valid_until_utc),
  'COLLECTION_LAG_CLOSE_REVIEW_INCOMPLETE_OR_STALE');

  const ledgerSnapshot = Buffer.from(ledgerBytes);
  const ledgerHash = sha256(ledgerSnapshot);
  require(ledgerHash === closure.ledger_sha256, 'COLLECTION_LAG_CLOSE_LEDGER_HASH_MISMATCH');
  const ledger = readJson(ledgerSnapshot);
  require(Array.isArray(ledger) && ledger.length <= MAX_TRANSACTIONS, 'COLLECTION_LAG_CLOSE_LEDGER_INVALID');
  const outcomes = new Map();
  const occurrences = new Set();
  const matched = new Set();
  for (const row of ledger) {
    require(exact(row, CLOSE_ROW_FIELDS) && outcomeId(row.outcome_id) && opaque(row.transaction_ref) &&
      ledgerRef(row.source_evidence_ref) && row.stage === 'transaction_closed' &&
      row.source_kind === 'authorized_ledger' && typeof row.is_test === 'boolean' &&
      row.adjusts_outcome_id === null, 'COLLECTION_LAG_CLOSE_ROW_INVALID');
    const closed = evidenceInstant(row.occurred_at_utc);
    const recorded = evidenceInstant(row.recorded_at_utc);
    require(bounds.from <= closed && closed < bounds.to && closed <= recorded && recorded <= asOf,
      'COLLECTION_LAG_CLOSE_LEDGER_CLOCK_INVALID');
    const identity = JSON.stringify(CLOSE_ROW_FIELDS.map(key => row[key]));
    if (outcomes.has(row.outcome_id)) {
      require(outcomes.get(row.outcome_id) === identity, 'COLLECTION_LAG_CLOSE_LEDGER_CONFLICT');
      continue;
    }
    require(!occurrences.has(row.source_evidence_ref), 'COLLECTION_LAG_CLOSE_LEDGER_CONFLICT');
    outcomes.set(row.outcome_id, identity);
    occurrences.add(row.source_evidence_ref);
    if (row.is_test) continue;
    require(!matched.has(row.transaction_ref) && cohort.get(row.transaction_ref) === closed,
      'COLLECTION_LAG_CLOSE_LEDGER_COHORT_MISMATCH');
    matched.add(row.transaction_ref);
  }
  require(matched.size === cohort.size, 'COLLECTION_LAG_CLOSE_LEDGER_COHORT_MISMATCH');
  onOutcomeIds?.(outcomes.keys());
  return {review_sha256: reviewHash, ledger_sha256: ledgerHash};
}

export function closeCohort(input, {from, to}) {
  require(input.complete?.transactions === true && Array.isArray(input.transactions) &&
    input.transactions.length <= MAX_TRANSACTIONS, 'COLLECTION_LAG_COMPLETE_CLOSINGS_REQUIRED');
  const transactions = new Map();
  const cohort = new Map();
  for (const row of input.transactions) {
    require(row?.verified === true && opaque(row.transaction_ref) && opaque(row.source_ref),
      'COLLECTION_LAG_TRANSACTION_INVALID');
    const closedAt = reportInstantMicros(row.closed_at);
    const previous = transactions.get(row.transaction_ref);
    require(previous === undefined || segmentFinanceInputHash(previous) === segmentFinanceInputHash(row),
      'COLLECTION_LAG_TRANSACTION_CONFLICT');
    transactions.set(row.transaction_ref, row);
    if (from <= closedAt && closedAt < to) cohort.set(row.transaction_ref, closedAt);
  }
  return {transactions, cohort};
}

function assessClosingLedger(input, packet, nowUtc, evidenceAsOfUtc, reviewSchema, onOutcomeIds) {
  if (packet == null) return {status: 'HOLD', count: null, hold: 'COLLECTION_LAG_CLOSE_LEDGER_REQUIRED'};
  try {
    const monthly = reviewSchema === MONTH_REVIEW;
    const {from, to, month} = monthly ? reportDubaiMonth(input) : reportWindow(input);
    require(monthly ? month !== null : to - from === WEEK_MS,
      monthly ? 'COLLECTION_LAG_CALENDAR_MONTH_REQUIRED' : 'COMPLETE_DUBAI_WEEK_REQUIRED');
    const bounds = {from: BigInt(from) * 1000n, to: BigInt(to) * 1000n};
    const asOf = utc(evidenceAsOfUtc);
    require(bounds.to <= asOf, 'COLLECTION_LAG_CLOSE_REVIEW_INCOMPLETE_OR_STALE');
    const {cohort} = closeCohort(input, bounds);
    const evidence = reconcileClosingLedger(packet, {bounds, asOf, nowUtc, reviewSchema}, cohort, onOutcomeIds);
    return {status: 'MATCHED_REVIEWED_CLOSINGS', count: cohort.size, evidence_as_of_utc: evidenceAsOfUtc, ...evidence};
  } catch (error) {
    return {status: 'HOLD', count: null,
      hold: error instanceof CohortEvidenceError ? error.message : 'COLLECTION_LAG_CLOSE_LEDGER_INVALID'};
  }
}

export function assessMonthlyClosingLedger(input, packet, nowUtc, evidenceAsOfUtc) {
  return assessClosingLedger(input, packet, nowUtc, evidenceAsOfUtc, MONTH_REVIEW);
}

export function assessWeeklyClosingLedger(input, packet, nowUtc, evidenceAsOfUtc, onOutcomeIds) {
  return assessClosingLedger(input, packet, nowUtc, evidenceAsOfUtc, WEEK_REVIEW, onOutcomeIds);
}

const holdCloseWeight = row => ({...row, allocated_transaction_weight_in_window_ppm: null});

export function withClosingEvidence(report, proof) {
  if (report.status === 'BLOCKED') return report;
  if (proof.status === 'MATCHED_REVIEWED_CLOSINGS') return {...report, transaction_close: proof};
  const segment = report.segment_report;
  return {
    ...report,
    transaction_close: proof,
    totals: {...report.totals, transactions_closed_in_window: null},
    campaigns: report.campaigns.map(holdCloseWeight),
    ...(segment?.segments == null ? {} : {segment_report: {
      ...segment,
      segments: segment.segments.map(row => ({
        ...holdCloseWeight(row),
        by_source_class: Object.fromEntries(Object.entries(row.by_source_class).map(([key, totals]) =>
          [key, holdCloseWeight(totals)])),
        by_attribution_source: row.by_attribution_source.map(holdCloseWeight),
      })),
    }}),
  };
}
