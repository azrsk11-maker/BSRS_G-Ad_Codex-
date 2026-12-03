/** Prepare review-only spending proposals and existing owner decisions for the monthly report. */
import {createHash} from 'node:crypto';
import {parseStrictJSON} from '../evidence-json.mjs';
import {reportInstantMicros} from './report.mjs';

const ACCOUNT = '573-038-4686';
const REVIEW_FIELDS = [
  'schema', 'account_id', 'report_month', 'planning_month', 'approval_ref', 'observed_at_utc',
  'reviewed_at_utc', 'valid_until_utc', 'envelope', 'candidates', 'decisions',
];
const ENVELOPE_FIELDS = [
  'approved_monthly_media_minor', 'committed_monthly_media_minor', 'reserved_media_minor',
  'available_cash_headroom_minor', 'spare_daily_enquiries',
];
const CANDIDATE_FIELDS = [
  'campaign_key', 'cohort_stage', 'incremental_media_minor', 'incremental_cash_exposure_minor',
  'max_additional_daily_enquiries', 'conservative_additional_qualified',
  'conservative_post_acquisition_contribution_minor', 'overlap_group',
  'release_evidence_sha256', 'marginal_evidence_sha256', 'release_gates_passed',
];
const PROPOSAL_FIELDS = [
  'campaign_key', 'incremental_media_minor', 'incremental_cash_exposure_minor',
  'max_additional_daily_enquiries', 'conservative_additional_qualified',
  'conservative_post_acquisition_contribution_minor',
];
const DECISION_FIELDS = ['issue_number', 'disposition', 'topic'];
const TOPICS = new Set(['FINANCE_POLICY', 'SPENDING_ENVELOPE', 'CAMPAIGN_RELEASE', 'ACQUISITION_ALLOCATION',
  'STAFFING_CAPACITY', 'OTHER_OWNER_JUDGMENT']);
const DISPOSITIONS = new Set(['OWNER_DECISION_REQUIRED', 'STAFF_ACTION', 'RESOLVED']);
const MONTH = /^\d{4}-(?:0[1-9]|1[0-2])$/;
const MAX_REVIEW_BYTES = 128 * 1024;
const MAX_CANDIDATES = 100;
const MAX_DECISIONS = 100;
const DUBAI_OFFSET_MS = 4 * 3_600_000;
const sha256 = bytes => createHash('sha256').update(bytes).digest('hex');
const opaque = value => typeof value === 'string' && /^[a-zA-Z][a-zA-Z0-9:_-]{0,100}$/.test(value);
const digest = value => typeof value === 'string' && /^[a-f0-9]{64}$/.test(value);
const natural = value => Number.isSafeInteger(value) && value >= 0;
const isMonth = value => typeof value === 'string' && MONTH.test(value);
const fields = (object, keys) => Object.fromEntries(keys.map(key => [key, object[key]]));
const exact = (value, keys) => value !== null && typeof value === 'object' && !Array.isArray(value) &&
  Object.keys(value).length === keys.length && keys.every(key => Object.hasOwn(value, key));

class OperatingReviewError extends Error {}
function require(condition, reason) {
  if (!condition) throw new OperatingReviewError(reason);
}

function utc(value) {
  require(typeof value === 'string' && value.endsWith('Z'), 'OPERATING_REVIEW_UTC_REQUIRED');
  return reportInstantMicros(value);
}

function holdProposals(hold) {
  return {status: 'HELD', hold, rows: null, held_candidates: null, ads_changes_authorized: false};
}

function holdReview(hold) {
  return {marginal_spending_opportunities: holdProposals(hold), owner_decisions: {status: 'HELD', hold, rows: null}};
}

/** Bound the packet before another section can yield to its caller or history process. */
export function snapshotOperatingReview(packet) {
  const bytes = packet?.reviewBytes;
  return {
    reviewBytes: Buffer.isBuffer(bytes) && bytes.length <= MAX_REVIEW_BYTES ? Buffer.from(bytes) : null,
    approvedReviewSha256: packet?.approvedReviewSha256,
  };
}

function verifyReview({reviewBytes, approvedReviewSha256}, {month, now_utc}) {
  require(Buffer.isBuffer(reviewBytes) && reviewBytes.length <= MAX_REVIEW_BYTES && digest(approvedReviewSha256),
    'OPERATING_REVIEW_APPROVAL_REQUIRED');
  require(sha256(reviewBytes) === approvedReviewSha256, 'OPERATING_REVIEW_HASH_MISMATCH');
  const review = parseStrictJSON(new TextDecoder('utf-8', {fatal: true, ignoreBOM: true}).decode(reviewBytes));
  require(exact(review, REVIEW_FIELDS) && review.schema === 'bsre-monthly-operating-review-v1' &&
    review.account_id === ACCOUNT && opaque(review.approval_ref), 'OPERATING_REVIEW_FIELDS_INVALID');
  const now = utc(now_utc);
  const observed = utc(review.observed_at_utc);
  const reviewed = utc(review.reviewed_at_utc);
  const observedMonth = new Date(Date.parse(review.observed_at_utc) + DUBAI_OFFSET_MS).toISOString().slice(0, 7);
  const nowMonth = new Date(Date.parse(now_utc) + DUBAI_OFFSET_MS).toISOString().slice(0, 7);
  require(isMonth(month) && review.report_month === month && isMonth(review.planning_month) &&
    month < review.planning_month && month < observedMonth && nowMonth <= review.planning_month,
  'OPERATING_REVIEW_MONTH_MISMATCH');
  require(observed <= reviewed && reviewed <= now && now < utc(review.valid_until_utc),
    'OPERATING_REVIEW_STALE_OR_FUTURE');
  return review;
}

function decisions(review) {
  require(Array.isArray(review.decisions) && review.decisions.length <= MAX_DECISIONS,
    'OPERATING_DECISIONS_INVALID');
  const seen = new Set();
  const rows = [];
  for (const record of review.decisions) {
    require(exact(record, DECISION_FIELDS) && natural(record.issue_number) && record.issue_number > 0 &&
      DISPOSITIONS.has(record.disposition) && TOPICS.has(record.topic) && !seen.has(record.issue_number),
    'OPERATING_DECISION_INVALID');
    seen.add(record.issue_number);
    if (record.disposition === 'OWNER_DECISION_REQUIRED') rows.push(fields(record, ['issue_number', 'topic']));
  }
  return {status: 'REVIEWED_OWNER_DECISIONS', rows};
}

function candidateHold(row, headroom, admittedOverlaps) {
  if (!row.release_gates_passed) return 'RELEASE_GATES_HELD';
  if (row.cohort_stage !== 'MATURE') return 'MATURE_COHORT_REQUIRED';
  if (row.conservative_additional_qualified <= 0 || row.conservative_post_acquisition_contribution_minor <= 0) {
    return 'POSITIVE_MARGINAL_CASE_REQUIRED';
  }
  if (admittedOverlaps.has(row.overlap_group)) return 'OVERLAPPING_OPPORTUNITY';
  if (row.incremental_media_minor > headroom.media) return 'MEDIA_HEADROOM_EXCEEDED';
  if (row.incremental_cash_exposure_minor > headroom.cash) return 'CASH_HEADROOM_EXCEEDED';
  if (row.max_additional_daily_enquiries > headroom.enquiries) return 'RESPONSE_CAPACITY_EXCEEDED';
  return null;
}

function proposals(review) {
  const envelope = review.envelope;
  require(exact(envelope, ENVELOPE_FIELDS) && ENVELOPE_FIELDS.every(field => natural(envelope[field])),
    'OPERATING_SPEND_ENVELOPE_INVALID');
  require(Array.isArray(review.candidates) && review.candidates.length <= MAX_CANDIDATES,
    'OPERATING_CANDIDATES_INVALID');
  const headroom = {
    media: Math.max(0, envelope.approved_monthly_media_minor - envelope.committed_monthly_media_minor -
      envelope.reserved_media_minor),
    cash: envelope.available_cash_headroom_minor,
    enquiries: envelope.spare_daily_enquiries,
  };
  const seen = new Set();
  const admittedOverlaps = new Set();
  const rows = [];
  const heldCandidates = [];
  for (const row of review.candidates) {
    require(exact(row, CANDIDATE_FIELDS) && typeof row.campaign_key === 'string' &&
      /^BSRE-C\d{4}$/.test(row.campaign_key) && !seen.has(row.campaign_key) &&
      ['MATURE', 'LEARNING'].includes(row.cohort_stage) && natural(row.incremental_media_minor) &&
      row.incremental_media_minor > 0 && natural(row.incremental_cash_exposure_minor) &&
      row.incremental_cash_exposure_minor >= row.incremental_media_minor &&
      natural(row.max_additional_daily_enquiries) && row.max_additional_daily_enquiries > 0 &&
      natural(row.conservative_additional_qualified) && Number.isSafeInteger(row.conservative_post_acquisition_contribution_minor) &&
      opaque(row.overlap_group) && digest(row.release_evidence_sha256) && digest(row.marginal_evidence_sha256) &&
      typeof row.release_gates_passed === 'boolean', 'OPERATING_CANDIDATE_FIELDS_INVALID');
    seen.add(row.campaign_key);
    const hold = candidateHold(row, headroom, admittedOverlaps);
    if (hold !== null) {
      heldCandidates.push({campaign_key: row.campaign_key, hold});
      continue;
    }
    rows.push(fields(row, PROPOSAL_FIELDS));
    admittedOverlaps.add(row.overlap_group);
    headroom.media -= row.incremental_media_minor;
    headroom.cash -= row.incremental_cash_exposure_minor;
    headroom.enquiries -= row.max_additional_daily_enquiries;
  }
  return {
    status: 'REVIEWED_PROPOSALS_ONLY', planning_month: review.planning_month, rows, held_candidates: heldCandidates,
    remaining_headroom: {media_minor: headroom.media, cash_minor: headroom.cash, daily_enquiries: headroom.enquiries},
    ads_changes_authorized: false,
  };
}

const reason = error => error instanceof OperatingReviewError ? error.message : 'OPERATING_REVIEW_INVALID';

/** The approval digest binds a review packet, independently obtained from its authorized custodian. */
export function monthlyOperatingReview(packet, context = {}) {
  let review;
  try {
    review = verifyReview(snapshotOperatingReview(packet), context);
  } catch (error) {
    return holdReview(reason(error));
  }
  let ownerDecisions;
  try {
    ownerDecisions = decisions(review);
  } catch (error) {
    ownerDecisions = {status: 'HELD', hold: reason(error), rows: null};
  }
  let opportunities = holdProposals('OPERATING_CONTRIBUTION_EVIDENCE_REQUIRED');
  if (context.contributionReady === true) {
    try {
      opportunities = proposals(review);
    } catch (error) {
      opportunities = holdProposals(reason(error));
    }
  }
  return {marginal_spending_opportunities: opportunities, owner_decisions: ownerDecisions};
}
