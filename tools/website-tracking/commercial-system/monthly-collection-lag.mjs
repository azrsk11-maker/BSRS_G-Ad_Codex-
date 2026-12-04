/** Describe the first settled receipt for a complete Dubai calendar-month close cohort. */
import {createHash} from 'node:crypto';
import {parseStrictJSON} from '../evidence-json.mjs';
import {reconcileCollectionPostings} from './collection-postings.mjs';
import {closeCohort, CohortEvidenceError, reconcileClosingLedger} from './monthly-closing-ledger.mjs';
import {reportDubaiMonth, reportInstantMicros} from './report.mjs';
import {matchCollectionSettlementPostings} from './weekly-settlement.mjs';

const REVIEW_FIELDS = [
  'schema', 'approval_ref', 'source_ref', 'complete_cohort_history', 'finance_input_sha256',
  'posting_crosswalk_sha256', 'evidence_sha256', 'coverage_from_utc', 'coverage_to_utc',
  'evidence_as_of_utc', 'reviewed_at_utc', 'valid_until_utc',
];
const AUTHORIZED_REVIEW = 'bsre-monthly-collection-lag-review-v2';
const MAX_REVIEW_BYTES = 16 * 1024;
const sha256 = bytes => createHash('sha256').update(bytes).digest('hex');
const digest = value => typeof value === 'string' && /^[a-f0-9]{64}$/.test(value);
const opaque = value => typeof value === 'string' && /^[a-zA-Z][a-zA-Z0-9:_-]{0,100}$/.test(value);
const exact = (value, fields) => value !== null && typeof value === 'object' && !Array.isArray(value) &&
  Object.keys(value).length === fields.length && fields.every(field => Object.hasOwn(value, field));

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

function calendarMonth(input) {
  const {from, to, month} = reportDubaiMonth(input);
  require(month !== null, 'COLLECTION_LAG_CALENDAR_MONTH_REQUIRED');
  return {month, from: BigInt(from) * 1000n, to: BigInt(to) * 1000n};
}

function reviewedHistory(bytes, approvalSha256, crosswalkHash, financeInputHash, bounds, nowUtc) {
  require(Buffer.isBuffer(bytes) && bytes.length <= MAX_REVIEW_BYTES, 'COLLECTION_LAG_REVIEW_REQUIRED');
  const snapshot = Buffer.from(bytes);
  const reviewSha256 = sha256(snapshot);
  require(reviewSha256 === approvalSha256, 'COLLECTION_LAG_REVIEW_HASH_MISMATCH');
  const review = readJson(snapshot);
  const authorized = review?.schema === AUTHORIZED_REVIEW;
  const fields = authorized ? [...REVIEW_FIELDS, 'closing_review_sha256'] : REVIEW_FIELDS;
  require(exact(review, fields) && (authorized ? digest(review.closing_review_sha256) :
    review.schema === 'bsre-monthly-collection-lag-review-v1') &&
    opaque(review.approval_ref) && opaque(review.source_ref) &&
    digest(review.finance_input_sha256) && digest(review.posting_crosswalk_sha256) &&
    digest(review.evidence_sha256), 'COLLECTION_LAG_REVIEW_INVALID');
  require(review.posting_crosswalk_sha256 === crosswalkHash &&
    review.finance_input_sha256 === financeInputHash, 'COLLECTION_LAG_SOURCE_HASH_MISMATCH');
  require(utc(review.coverage_from_utc) === bounds.from && utc(review.coverage_to_utc) === bounds.to,
    'COLLECTION_LAG_COHORT_SCOPE_MISMATCH');
  const asOf = utc(review.evidence_as_of_utc);
  const reviewedAt = utc(review.reviewed_at_utc);
  const now = utc(nowUtc);
  require(review.complete_cohort_history === true && bounds.to <= asOf && asOf <= reviewedAt &&
    reviewedAt <= now && now < utc(review.valid_until_utc), 'COLLECTION_LAG_HISTORY_INCOMPLETE_OR_STALE');
  return {review, reviewSha256, asOf};
}

function metrics(cohort, firstReceipts) {
  const durations = [];
  let beforeClose = 0;
  for (const [ref, close] of cohort) {
    const first = firstReceipts.get(ref);
    if (first === undefined) continue;
    if (first < close) beforeClose++;
    else durations.push(first - close);
  }
  durations.sort((left, right) => left < right ? -1 : left > right ? 1 : 0);
  let lag = {minimum: null, median: null, maximum: null};
  if (durations.length > 0) {
    const center = Math.floor(durations.length / 2);
    const middlePair = durations[center] + durations[Math.floor((durations.length - 1) / 2)];
    const median = String(middlePair / 2n) + (middlePair % 2n === 0n ? '' : '.5');
    lag = {minimum: String(durations[0]), median, maximum: String(durations.at(-1))};
  }
  return {
    closed_transactions: cohort.size,
    transactions_with_settled_receipt: firstReceipts.size,
    transactions_without_settled_receipt: cohort.size - firstReceipts.size,
    preclose_first_receipts: beforeClose,
    on_or_after_close_first_receipts: durations.length,
    lag_microseconds: lag,
  };
}

/** Run a reviewed close cohort with settlement history. V1 remains available for archived replays. */
export function monthlyCollectionLag(input, options = {}) {
  try {
    const {postingCrosswalk, approvedPostingCrosswalkHash, reviewBytes,
      approvedReviewSha256, evidenceBytes, closingLedger, now_utc} = options;
    const bounds = calendarMonth(input);
    const {review, reviewSha256, asOf} = reviewedHistory(reviewBytes, approvedReviewSha256,
      approvedPostingCrosswalkHash, postingCrosswalk?.finance_input_sha256, bounds, now_utc);
    const canonical = reconcileCollectionPostings(input, postingCrosswalk, approvedPostingCrosswalkHash).input;
    const {transactions, cohort} = closeCohort(canonical, bounds);
    require(review.schema === AUTHORIZED_REVIEW || closingLedger === undefined,
      'COLLECTION_LAG_CLOSE_REVIEW_BINDING_REQUIRED');
    const closing = review.schema === AUTHORIZED_REVIEW
      ? reconcileClosingLedger(closingLedger ?? {},
        {boundReviewHash: review.closing_review_sha256, bounds, asOf, nowUtc: now_utc}, cohort)
      : null;
    const {firstReceipts} = matchCollectionSettlementPostings(canonical.collections, evidenceBytes,
      review.evidence_sha256, (posting, instant) => {
        require(transactions.has(posting.transaction_ref), 'COLLECTION_LAG_POSTING_WITHOUT_TRANSACTION');
        if (!cohort.has(posting.transaction_ref)) return false;
        require(instant <= asOf, 'COLLECTION_LAG_POSTING_AFTER_AS_OF');
        return true;
      });
    return {
      status: 'CALCULATED_OFFLINE_REVIEWED_COHORT',
      month: bounds.month,
      metrics: metrics(cohort, firstReceipts),
      evidence: {
        review_sha256: reviewSha256,
        evidence_sha256: review.evidence_sha256,
        evidence_as_of_utc: review.evidence_as_of_utc,
        ...(closing ? {closing_ledger: closing} : {}),
        source_truth_independently_verified: false,
      },
      network_calls: 0,
      production_writes: 0,
    };
  } catch (error) {
    return {
      status: 'HOLD',
      hold: error instanceof CohortEvidenceError ? error.message : 'COLLECTION_LAG_FINANCE_EVIDENCE_INVALID',
      metrics: null,
      network_calls: 0,
      production_writes: 0,
    };
  }
}
