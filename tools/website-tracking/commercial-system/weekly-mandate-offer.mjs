/** Offline weekly counts over a separately reviewed mandate and offer ledger extract. */
import {createHash} from 'node:crypto';
import {parseStrictJSON} from '../evidence-json.mjs';

const REVIEW_FIELDS = [
  'schema', 'scope', 'source_ref', 'approval_ref', 'ledger_sha256', 'complete',
  'coverage_from_utc', 'coverage_to_utc', 'evidence_as_of_utc', 'reviewed_at_utc', 'valid_until_utc',
];
const ROW_FIELDS = [
  'outcome_id', 'stage', 'source_kind', 'source_evidence_ref', 'occurred_at_utc',
  'recorded_at_utc', 'is_test', 'adjusts_outcome_id',
];
const METRIC_BY_STAGE = new Map([
  ['mandate_signed', 'signed_mandates_in_window'],
  ['offer_submitted', 'submitted_offers_in_window'],
]);
const DAY = 86_400_000_000n;
const DUBAI_OFFSET = 14_400_000_000n;
const MAX_ROWS = 10_000;
const MAX_LEDGER_BYTES = 8 * 1024 * 1024;
const MAX_REVIEW_BYTES = 16 * 1024;
const COUNT_BASIS = {unit: 'authorized_ledger_occurrence', denominator: null, currency: null};

const sha256 = bytes => createHash('sha256').update(bytes).digest('hex');
const opaqueRef = value => typeof value === 'string' && /^[a-zA-Z0-9][a-zA-Z0-9:_-]{0,100}$/.test(value);
const digest = value => typeof value === 'string' && /^[a-f0-9]{64}$/.test(value);
const outcomeId = value => typeof value === 'string' &&
  /^[a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{12}$/.test(value);
const exact = (value, keys) => value !== null && typeof value === 'object' && !Array.isArray(value) &&
  Object.keys(value).length === keys.length && keys.every(key => Object.hasOwn(value, key));

class OutcomeEvidenceError extends Error {}
function require(condition, code) {
  if (!condition) throw new OutcomeEvidenceError(code);
}

function instant(value, allowOffset = false) {
  const match = typeof value === 'string' &&
    /^(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2})(?:\.(\d+))?(Z|[+-]\d{2}:\d{2})$/.exec(value);
  const error = 'MANDATE_OFFER_TIMESTAMP_INVALID';
  require(match, error);
  const [, wall, fraction = '', zone] = match;
  require(allowOffset ? /^0*$/.test(fraction.slice(6)) : zone === 'Z' && fraction.length <= 6, error);
  const hours = zone === 'Z' ? 0 : Number(zone.slice(1, 3));
  const minutes = zone === 'Z' ? 0 : Number(zone.slice(4));
  const offset = (zone[0] === '-' ? -1 : 1) * (hours * 60 + minutes);
  const millis = Date.parse(value);
  require(minutes < 60 && Math.abs(offset) <= 14 * 60 && Number.isFinite(millis) &&
    new Date(millis + offset * 60_000).toISOString().slice(0, 19) === wall, error);
  return BigInt(millis) * 1000n + BigInt(fraction.padEnd(6, '0').slice(3, 6));
}

function countOutcomes(rows, from, to, evidenceAsOf) {
  require(Array.isArray(rows) && rows.length <= MAX_ROWS, 'MANDATE_OFFER_LEDGER_ROWS_INVALID');
  const counts = {signed_mandates_in_window: 0, submitted_offers_in_window: 0};
  const outcomes = new Map();
  const occurrences = new Set();
  for (const row of rows) {
    require(exact(row, ROW_FIELDS) && outcomeId(row.outcome_id) && opaqueRef(row.source_evidence_ref) &&
      typeof row.is_test === 'boolean', 'MANDATE_OFFER_OUTCOME_FIELDS_INVALID');
    const metric = METRIC_BY_STAGE.get(row.stage);
    require(metric && row.source_kind === 'authorized_ledger', 'MANDATE_OFFER_STAGE_OR_SOURCE_INVALID');
    require(row.adjusts_outcome_id === null, 'MANDATE_OFFER_ADJUSTMENT_REVIEW_REQUIRED');
    const occurred = instant(row.occurred_at_utc);
    const recorded = instant(row.recorded_at_utc);
    require(occurred <= recorded && recorded <= evidenceAsOf, 'MANDATE_OFFER_OUTCOME_CLOCK_CONFLICT');
    const rowKey = JSON.stringify(ROW_FIELDS.map(field => row[field]));
    if (outcomes.has(row.outcome_id)) {
      require(outcomes.get(row.outcome_id) === rowKey, 'MANDATE_OFFER_OUTCOME_ID_CONFLICT');
      continue;
    }
    outcomes.set(row.outcome_id, rowKey);
    require(!occurrences.has(row.source_evidence_ref), 'MANDATE_OFFER_EVIDENCE_REFERENCE_REUSED');
    occurrences.add(row.source_evidence_ref);
    if (!row.is_test && from <= occurred && occurred < to) counts[metric]++;
  }
  return {counts, outcomeIds: outcomes.keys()};
}

function readJson(bytes) {
  return parseStrictJSON(new TextDecoder('utf-8', {fatal: true, ignoreBOM: true}).decode(bytes));
}

function calculate(window, {ledgerBytes, reviewBytes, approvedReviewSha256, now_utc}, onBusinessOutcomeIds) {
  require(Buffer.isBuffer(reviewBytes) && reviewBytes.length <= MAX_REVIEW_BYTES,
    'MANDATE_OFFER_REVIEW_REQUIRED');
  const reviewSnapshot = Buffer.from(reviewBytes);
  const review = readJson(reviewSnapshot);
  require(exact(review, REVIEW_FIELDS) && review.schema === 'bsre-weekly-mandate-offer-review-v1' &&
    ['business', 'fixture'].includes(review.scope) && opaqueRef(review.source_ref) &&
    opaqueRef(review.approval_ref) && digest(review.ledger_sha256), 'MANDATE_OFFER_REVIEW_REQUIRED');
  const fixture = review.scope === 'fixture';
  require(fixture || (digest(approvedReviewSha256) && sha256(reviewSnapshot) === approvedReviewSha256),
    'MANDATE_OFFER_OWNER_APPROVAL_REQUIRED');

  const from = instant(review.coverage_from_utc);
  const to = instant(review.coverage_to_utc);
  require(window?.timezone === 'Asia/Dubai' && window.end_exclusive === true && to - from === 7n * DAY &&
    (from + DUBAI_OFFSET) % DAY === 0n && from === instant(window.from, true) &&
    to === instant(window.to, true), 'MANDATE_OFFER_WEEK_COVERAGE_REQUIRED');
  const evidenceAsOf = instant(review.evidence_as_of_utc);
  const reviewed = instant(review.reviewed_at_utc);
  const expires = instant(review.valid_until_utc);
  const now = instant(now_utc);
  require(review.complete === true && to <= evidenceAsOf && evidenceAsOf <= reviewed &&
    reviewed <= now && now < expires, 'MANDATE_OFFER_COVERAGE_INCOMPLETE_OR_STALE');
  require(Buffer.isBuffer(ledgerBytes) && ledgerBytes.length <= MAX_LEDGER_BYTES,
    'MANDATE_OFFER_LEDGER_BYTES_REQUIRED');
  const ledgerSnapshot = Buffer.from(ledgerBytes);
  require(sha256(ledgerSnapshot) === review.ledger_sha256, 'MANDATE_OFFER_LEDGER_HASH_MISMATCH');

  const {counts, outcomeIds} = countOutcomes(readJson(ledgerSnapshot), from, to, evidenceAsOf);
  if (!fixture) onBusinessOutcomeIds?.(outcomeIds);
  return {
    status: fixture ? 'SYNTHETIC_FIXTURE_ONLY' : 'CALCULATED_OFFLINE_REVIEWED_EXTRACT',
    hold: null,
    metrics: fixture ? unknownMetrics() : counts,
    ...(fixture ? {fixture_counts: counts} : {}),
    ...COUNT_BASIS,
    evidence: {...review, source_truth_independently_verified: false},
  };
}

const unknownMetrics = () => ({signed_mandates_in_window: null, submitted_offers_in_window: null});
const unknown = hold => ({status: 'UNKNOWN', hold, metrics: unknownMetrics(), ...COUNT_BASIS, evidence: null});

/**
 * Compose over an existing commercial report without changing any base fields.
 * The caller obtains the genuine review digest independently from the owner.
 */
export function withWeeklyMandateOfferReport(base, options, onBusinessOutcomeIds) {
  let outcomes;
  if (base?.status !== 'CALCULATED_OFFLINE_NOT_RECONCILED_WITH_PROVIDER') {
    outcomes = unknown('COMMERCIAL_WINDOW_UNAVAILABLE');
  } else {
    try {
      outcomes = options == null ? unknown('MANDATE_OFFER_COVERAGE_UNAVAILABLE')
        : calculate(base.window, options, onBusinessOutcomeIds);
    } catch (error) {
      outcomes = unknown(error instanceof OutcomeEvidenceError ? error.message : 'MANDATE_OFFER_EXTRACT_INVALID');
    }
  }
  return {...base, weekly_mandates_and_offers: outcomes};
}
