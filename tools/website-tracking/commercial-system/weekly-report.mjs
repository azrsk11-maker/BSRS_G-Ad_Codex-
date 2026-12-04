/** Offline composition for one complete Dubai trading week. */
import {createHash} from 'node:crypto';
import {parseStrictJSON} from '../evidence-json.mjs';
import {assessWeeklyClosingLedger, withClosingEvidence} from './closing-ledger.mjs';
import {reconcileCollectionPostings} from './collection-postings.mjs';
import {
  commercialReport,
  commercialReportBySegment,
  commercialReportFromHistory,
  commercialReportFromHistoryBySegment,
  reportWindow,
} from './report.mjs';
import {withWeeklyEnquiryReport} from './weekly-enquiries.mjs';
import {withWeeklyMandateOfferReport} from './weekly-mandate-offer.mjs';
import {assessWeeklyCollectionSettlement} from './weekly-settlement.mjs';
import {withWeeklyViewingReport} from './weekly-viewings.mjs';

const DAY_MS = 86_400_000;
const UTC = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?Z$/;
const MAX_REVIEW_BYTES = 16 * 1024;
const MAX_LEDGER_BYTES = 8 * 1024 * 1024;

function copyBytes(bytes, limit) {
  return Buffer.isBuffer(bytes) && bytes.length <= limit ? Buffer.from(bytes) : null;
}

function closedWeek(input, now) {
  const {from, to} = reportWindow(input);
  const observed = typeof now === 'string' && UTC.test(now) ? Date.parse(now) : NaN;
  return Number.isFinite(observed) && new Date(observed).toISOString().slice(0, 19) === now.slice(0, 19) &&
    to - from === 7 * DAY_MS && to <= observed;
}

function approvedViewingReview({reviewBytes, approvedReviewSha256}) {
  const snapshot = copyBytes(reviewBytes, MAX_REVIEW_BYTES);
  if (snapshot === null) return null;
  try {
    const review = parseStrictJSON(new TextDecoder('utf-8', {fatal: true, ignoreBOM: true}).decode(snapshot));
    if (review?.scope === 'fixture' || createHash('sha256').update(snapshot).digest('hex') === approvedReviewSha256) {
      return review;
    }
  } catch {
    return null;
  }
  return null;
}

function outcomeInputs({viewings, mandatesAndOffers, enquiries}, now_utc) {
  const viewingOptions = viewings == null ? undefined : {
    ledgerBytes: copyBytes(viewings.ledgerBytes, MAX_LEDGER_BYTES), review: approvedViewingReview(viewings), now_utc,
  };
  const mandateOptions = mandatesAndOffers == null ? undefined : {
    ledgerBytes: copyBytes(mandatesAndOffers.ledgerBytes, MAX_LEDGER_BYTES),
    reviewBytes: copyBytes(mandatesAndOffers.reviewBytes, MAX_REVIEW_BYTES),
    approvedReviewSha256: mandatesAndOffers.approvedReviewSha256, now_utc,
  };
  const enquiryOptions = enquiries == null ? enquiries : {
    acceptedBytes: copyBytes(enquiries.acceptedBytes, MAX_LEDGER_BYTES),
    classificationBytes: copyBytes(enquiries.classificationBytes, MAX_LEDGER_BYTES),
    reviewBytes: copyBytes(enquiries.reviewBytes, MAX_REVIEW_BYTES),
    approvedReviewSha256: enquiries.approvedReviewSha256, now_utc,
  };
  return {viewingOptions, mandateOptions, enquiryOptions};
}

function holdOutcomeConflict(section) {
  const metrics = Object.fromEntries(Object.keys(section.metrics).map(key => [key, null]));
  return {...section, status: 'UNKNOWN', hold: 'WEEKLY_OUTCOME_ID_CONFLICT', metrics, evidence: null};
}

function overlap(left, right) {
  if (left && right) {
    for (const id of left) if (right.has(id)) return true;
  }
  return false;
}

function attachOutcomes(base, postingCounts, {viewingOptions, mandateOptions, enquiryOptions} = {}, closings) {
  // Each composer supplies IDs only after completing validation of its business extract.
  let viewingIds;
  let mandateIds;
  const withViewings = withWeeklyViewingReport({...base, collection_posting_counts: postingCounts}, viewingOptions,
    ids => { viewingIds = new Set(ids); });
  const joined = withWeeklyMandateOfferReport(withViewings, mandateOptions, ids => {
    if (viewingIds || closings?.ids) mandateIds = new Set(ids);
  });
  const viewingMandateConflict = overlap(viewingIds, mandateIds);
  const viewingCloseConflict = overlap(viewingIds, closings?.ids);
  const mandateCloseConflict = overlap(mandateIds, closings?.ids);
  if (viewingMandateConflict || viewingCloseConflict) joined.weekly_viewings = holdOutcomeConflict(joined.weekly_viewings);
  if (viewingMandateConflict || mandateCloseConflict) joined.weekly_mandates_and_offers = holdOutcomeConflict(joined.weekly_mandates_and_offers);
  const report = enquiryOptions === undefined ? joined : withWeeklyEnquiryReport(joined, enquiryOptions);
  if (!closings) return report;
  const proof = viewingCloseConflict || mandateCloseConflict
    ? {status: 'HOLD', count: null, hold: 'WEEKLY_OUTCOME_ID_CONFLICT'} : closings.proof;
  return withClosingEvidence(report, proof);
}

function held(reason, reportEnquiries) {
  const base = {status: 'BLOCKED', blockers: [reason], metrics: null, network_calls: 0, production_writes: 0};
  return attachOutcomes(base, null, {enquiryOptions: reportEnquiries ? null : undefined});
}

function calculate(input, policy, {classification, history, now_utc}) {
  if (history != null) {
    const historyOptions = {...history, now_utc};
    return classification === undefined ? commercialReportFromHistory(input, policy, historyOptions)
      : commercialReportFromHistoryBySegment(input, policy, historyOptions, classification);
  }
  const options = {now_utc};
  return classification === undefined ? commercialReport(input, policy, options)
    : commercialReportBySegment(input, policy, classification, options);
}

function snapshotFinance(input) {
  // The executed history receipt is immutable and its identity is checked by report.mjs.
  const {qualification_audit, ...projection} = input;
  const snapshot = structuredClone(projection);
  if (Object.hasOwn(input, 'qualification_audit')) snapshot.qualification_audit = qualification_audit;
  return snapshot;
}

async function reportWeek(input, policy, options, strict) {
  options ??= {};
  const {now_utc, history, classification} = options;
  const reportEnquiries = options.enquiries !== undefined;
  try {
    if (!closedWeek(input, now_utc)) return held('COMPLETE_DUBAI_WEEK_REQUIRED', reportEnquiries);
  } catch {
    return held('COMPLETE_DUBAI_WEEK_REQUIRED', reportEnquiries);
  }
  let postings;
  try {
    postings = reconcileCollectionPostings(input, options.postingCrosswalk, options.approvedPostingCrosswalkHash);
  } catch {
    return held('WEEKLY_POSTING_RECONCILIATION_REQUIRED', reportEnquiries);
  }
  const settlement = options.settlement === undefined ? null :
    assessWeeklyCollectionSettlement(postings.input, options.settlement, now_utc);
  if (settlement?.status === 'HOLD') {
    return {...held('WEEKLY_COLLECTION_SETTLEMENT_REQUIRED', reportEnquiries), collection_settlement: settlement};
  }
  try {
    let closingIds;
    const closingProof = strict ? assessWeeklyClosingLedger(postings.input, options.closingLedger, now_utc,
      settlement.evidence_as_of_utc, ids => { closingIds = new Set(ids); }) : null;
    const evidence = outcomeInputs(options, now_utc);
    const calculationOptions = {now_utc, history: structuredClone(history), classification: structuredClone(classification)};
    const base = await calculate(snapshotFinance(postings.input), structuredClone(policy), calculationOptions);
    const report = attachOutcomes(base, base.status === 'BLOCKED' ? null : postings.counts, evidence,
      closingProof === null ? undefined : {proof: closingProof, ids: closingIds});
    return settlement === null ? report : {...report, collection_settlement: settlement};
  } catch {
    return held('WEEKLY_FINANCE_INPUT_INVALID', reportEnquiries);
  }
}

/** Historical report replay with its original Finance projection behavior. */
export function weeklyCommercialReport(input, policy, options = {}) {
  return reportWeek(input, policy, options, false);
}

/** Verify actual weekly cash and hold closes without a separate authorized close extract. */
export function weeklyCommercialReportWithSettlement(input, policy, options = {}) {
  return reportWeek(input, policy, {...options, settlement: options?.settlement ?? null}, true);
}
