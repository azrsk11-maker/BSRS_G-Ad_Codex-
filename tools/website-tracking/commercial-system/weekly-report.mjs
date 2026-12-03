/** Offline composition for one complete Dubai trading week. */
import {createHash} from 'node:crypto';
import {parseStrictJSON} from '../evidence-json.mjs';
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

function attachOutcomes(base, postingCounts, {viewingOptions, mandateOptions, enquiryOptions} = {}) {
  // Each composer supplies IDs only after completing validation of its business extract.
  let viewingIds;
  let conflict = false;
  const withViewings = withWeeklyViewingReport({...base, collection_posting_counts: postingCounts}, viewingOptions,
    ids => { viewingIds = new Set(ids); });
  const joined = withWeeklyMandateOfferReport(withViewings, mandateOptions, ids => {
    if (viewingIds === undefined) return;
    for (const id of ids) {
      if (viewingIds.has(id)) {
        conflict = true;
        break;
      }
    }
  });
  if (conflict) {
    joined.weekly_viewings = holdOutcomeConflict(joined.weekly_viewings);
    joined.weekly_mandates_and_offers = holdOutcomeConflict(joined.weekly_mandates_and_offers);
  }
  return enquiryOptions === undefined ? joined : withWeeklyEnquiryReport(joined, enquiryOptions);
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

/** The trusted caller supplies only approved private projections and independent review hashes. */
export async function weeklyCommercialReport(input, policy, options = {}) {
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
    const evidence = outcomeInputs(options, now_utc);
    const calculationOptions = {now_utc, history: structuredClone(history), classification: structuredClone(classification)};
    const base = await calculate(snapshotFinance(postings.input), structuredClone(policy), calculationOptions);
    const report = attachOutcomes(base, base.status === 'BLOCKED' ? null : postings.counts, evidence);
    return settlement === null ? report : {...report, collection_settlement: settlement};
  } catch {
    return held('WEEKLY_FINANCE_INPUT_INVALID', reportEnquiries);
  }
}

/** Require the independently approved settlement extract for actual Finance reporting. */
export function weeklyCommercialReportWithSettlement(input, policy, options = {}) {
  return weeklyCommercialReport(input, policy, {...options, settlement: options?.settlement ?? null});
}
