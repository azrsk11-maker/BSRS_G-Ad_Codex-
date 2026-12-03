/** Verify a reviewed Finance settlement extract before calculating weekly cash results. */
import {createHash} from 'node:crypto';
import {parseStrictJSON} from '../evidence-json.mjs';
import {reportDubaiMonth, reportInstantMicros, reportWindow} from './report.mjs';
import {segmentFinanceInputHash} from './segments.mjs';

const REVIEW_FIELDS = [
  'schema', 'approval_ref', 'source_ref', 'complete', 'coverage_from_utc', 'coverage_to_utc',
  'evidence_as_of_utc', 'reviewed_at_utc', 'valid_until_utc', 'evidence_sha256',
];
const EVIDENCE_FIELDS = [
  'posting_ref', 'posting_sha256', 'transaction_ref', 'kind', 'evidence_ref', 'evidence_at_utc',
  'settled_gross_commission_minor',
];
const ADJUSTMENT_FIELDS = [
  'refund_minor', 'pass_through_minor', 'agent_payout_minor', 'referral_payout_minor',
  'direct_cost_minor', 'nonmedia_acquisition_minor',
];
const MAX_REVIEW_BYTES = 16 * 1024;
const MAX_EVIDENCE_BYTES = 8 * 1024 * 1024;
const MAX_ROWS = 10_000;
const WEEK_MS = 7 * 86_400_000;
const sha256 = bytes => createHash('sha256').update(bytes).digest('hex');
const digest = value => typeof value === 'string' && /^[a-f0-9]{64}$/.test(value);
const opaque = value => typeof value === 'string' && /^[a-zA-Z][a-zA-Z0-9:_-]{0,100}$/.test(value);
const exact = (value, fields) => value !== null && typeof value === 'object' && !Array.isArray(value) &&
  Object.keys(value).length === fields.length && fields.every(field => Object.hasOwn(value, field));

class SettlementEvidenceError extends Error {}
function require(condition, code) {
  if (!condition) throw new SettlementEvidenceError(code);
}

function utc(value) {
  require(typeof value === 'string' && value.endsWith('Z'), 'SETTLEMENT_UTC_REQUIRED');
  return reportInstantMicros(value);
}

function snapshot(value, limit) {
  require(Buffer.isBuffer(value) && value.length <= limit, 'SETTLEMENT_EXTRACT_BYTES_REQUIRED');
  return Buffer.from(value);
}

function readJson(bytes) {
  return parseStrictJSON(new TextDecoder('utf-8', {fatal: true, ignoreBOM: true}).decode(bytes));
}

/** Match reviewed evidence against exactly the selected canonical posting lines. */
export function matchCollectionSettlementPostings(collections, evidenceBytes, evidenceSha256, include) {
  const source = snapshot(evidenceBytes, MAX_EVIDENCE_BYTES);
  require(sha256(source) === evidenceSha256, 'SETTLEMENT_EXTRACT_HASH_MISMATCH');
  const evidence = readJson(source);
  require(Array.isArray(evidence) && evidence.length <= MAX_ROWS, 'SETTLEMENT_EXTRACT_ROWS_INVALID');
  const selectedPostings = new Map();
  for (const posting of collections) {
    const instant = reportInstantMicros(posting.collected_at);
    if (!include(posting, instant)) continue;
    require(!selectedPostings.has(posting.record_id), 'SETTLEMENT_POSTING_REPEATED');
    selectedPostings.set(posting.record_id, {posting, instant});
  }
  const seenEvidence = new Set();
  const firstReceipts = new Map();
  const counts = {commission_receipts: 0, adjustment_postings: 0};
  for (const line of evidence) {
    require(exact(line, EVIDENCE_FIELDS) && opaque(line.posting_ref) &&
      opaque(line.transaction_ref) && opaque(line.evidence_ref) &&
      digest(line.posting_sha256) && Number.isSafeInteger(line.settled_gross_commission_minor),
    'SETTLEMENT_LINE_INVALID');
    const entry = selectedPostings.get(line.posting_ref);
    require(entry && entry.posting.transaction_ref === line.transaction_ref &&
      segmentFinanceInputHash(entry.posting) === line.posting_sha256 &&
      entry.instant === utc(line.evidence_at_utc), 'SETTLEMENT_LINE_POSTING_MISMATCH');
    require(!seenEvidence.has(line.evidence_ref), 'SETTLEMENT_EVIDENCE_LINE_REUSED');
    const gross = entry.posting.gross_commission_minor;
    if (line.kind === 'SETTLED_COMMISSION_RECEIPT') {
      require(line.settled_gross_commission_minor > 0 &&
        gross === line.settled_gross_commission_minor, 'SETTLED_COMMISSION_AMOUNT_MISMATCH');
      counts.commission_receipts++;
      const first = firstReceipts.get(line.transaction_ref);
      if (first === undefined || entry.instant < first) firstReceipts.set(line.transaction_ref, entry.instant);
    } else {
      require(line.kind === 'POSTED_REFUND_OR_COST_ADJUSTMENT' && gross === 0 &&
        line.settled_gross_commission_minor === 0 && ADJUSTMENT_FIELDS.some(field => entry.posting[field] > 0),
      'POSTED_ADJUSTMENT_REQUIRED');
      counts.adjustment_postings++;
    }
    selectedPostings.delete(line.posting_ref);
    seenEvidence.add(line.evidence_ref);
  }
  require(selectedPostings.size === 0, 'SETTLEMENT_POSTINGS_INCOMPLETE');
  return {counts, firstReceipts};
}

function verify(input, {reviewBytes, approvedReviewSha256, evidenceBytes}, nowUtc, monthly) {
  const reviewed = snapshot(reviewBytes, MAX_REVIEW_BYTES);
  const reviewSha256 = sha256(reviewed);
  require(reviewSha256 === approvedReviewSha256, 'SETTLEMENT_APPROVAL_HASH_MISMATCH');
  const review = readJson(reviewed);
  const schema = monthly ? 'bsre-monthly-finance-settlement-review-v1' : 'bsre-weekly-finance-settlement-review-v1';
  require(exact(review, REVIEW_FIELDS) && review.schema === schema &&
    opaque(review.approval_ref) && opaque(review.source_ref) && digest(review.evidence_sha256),
  'SETTLEMENT_REVIEW_INVALID');
  const bounds = monthly ? reportDubaiMonth(input) : reportWindow(input);
  const from = utc(review.coverage_from_utc);
  const to = utc(review.coverage_to_utc);
  const validPeriod = monthly ? bounds.month !== null : bounds.to - bounds.from === WEEK_MS;
  require(validPeriod && from === BigInt(bounds.from) * 1000n && to === BigInt(bounds.to) * 1000n,
    monthly ? 'SETTLEMENT_MONTH_MISMATCH' : 'SETTLEMENT_WEEK_MISMATCH');
  const asOf = utc(review.evidence_as_of_utc);
  const reviewedAt = utc(review.reviewed_at_utc);
  const now = utc(nowUtc);
  require(review.complete === true && to <= asOf && asOf <= reviewedAt &&
    reviewedAt <= now && now < utc(review.valid_until_utc), 'SETTLEMENT_REVIEW_INCOMPLETE_OR_STALE');

  const {counts} = matchCollectionSettlementPostings(input.collections, evidenceBytes, review.evidence_sha256,
    (_posting, instant) => from <= instant && instant < to);
  return {
    status: 'MATCHED_REVIEWED_SETTLEMENT',
    ...counts,
    review_sha256: reviewSha256,
    evidence_sha256: review.evidence_sha256,
    evidence_as_of_utc: review.evidence_as_of_utc,
    source_truth_independently_verified: false,
  };
}

function assessCollectionSettlement(canonicalInput, options, nowUtc, monthly) {
  if (options == null) return {status: 'HOLD', hold: 'SETTLEMENT_REVIEW_REQUIRED'};
  try {
    return verify(canonicalInput, options, nowUtc, monthly);
  } catch (error) {
    const reason = error instanceof SettlementEvidenceError ? error.message : 'SETTLEMENT_EXTRACT_INVALID';
    const period = monthly ? 'MONTH' : 'WEEK';
    return {status: 'HOLD', hold: reason === 'SETTLEMENT_POSTINGS_INCOMPLETE' ?
      `SETTLEMENT_${period}_POSTINGS_INCOMPLETE` : reason};
  }
}

/** The trusted operator independently establishes Finance approval and actual evidence custody. */
export function assessWeeklyCollectionSettlement(canonicalInput, options, nowUtc) {
  return assessCollectionSettlement(canonicalInput, options, nowUtc, false);
}

export function assessMonthlyCollectionSettlement(canonicalInput, options, nowUtc) {
  return assessCollectionSettlement(canonicalInput, options, nowUtc, true);
}
