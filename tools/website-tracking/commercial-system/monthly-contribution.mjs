/** Strict Finance entry point for collected contribution in one Dubai calendar month. */
import {reconcileCollectionPostings} from './collection-postings.mjs';
import {assessMonthlyClosingLedger} from './monthly-closing-ledger.mjs';
import {commercialReportBySegment, commercialReportFromHistoryBySegment, reportDubaiMonth} from './report.mjs';
import {assessMonthlyCollectionSettlement} from './weekly-settlement.mjs';

const held = (reason, details = {}) => ({
  status: 'BLOCKED', blockers: [reason], metrics: null, network_calls: 0, production_writes: 0, ...details,
});

const holdCloseWeight = row => ({...row, allocated_transaction_weight_in_window_ppm: null});

function holdUnreviewedCloses(report) {
  const segment = report.segment_report;
  return {
    ...report,
    totals: {...report.totals, transactions_closed_in_window: null},
    campaigns: report.campaigns.map(holdCloseWeight),
    segment_report: segment.segments == null ? segment : {
      ...segment,
      segments: segment.segments.map(row => ({
        ...holdCloseWeight(row),
        by_source_class: Object.fromEntries(Object.entries(row.by_source_class).map(([key, totals]) =>
          [key, holdCloseWeight(totals)])),
        by_attribution_source: row.by_attribution_source.map(holdCloseWeight),
      })),
    },
  };
}

export async function monthlyCommercialContribution(input, policy, options = {}) {
  let month;
  try {
    month = reportDubaiMonth(input).month;
  } catch {
    return held('MONTHLY_DUBAI_CALENDAR_MONTH_REQUIRED');
  }
  if (month === null) return held('MONTHLY_DUBAI_CALENDAR_MONTH_REQUIRED');
  const {now_utc, postingCrosswalk, approvedPostingCrosswalkHash, classification,
    settlement, history, closingLedger} = options ?? {};
  let postings;
  try {
    postings = reconcileCollectionPostings(input, postingCrosswalk, approvedPostingCrosswalkHash);
  } catch {
    return held('MONTHLY_POSTING_RECONCILIATION_REQUIRED', {month});
  }
  const proof = assessMonthlyCollectionSettlement(postings.input, settlement, now_utc);
  if (proof.status === 'HOLD') {
    return held('MONTHLY_COLLECTION_SETTLEMENT_REQUIRED', {month, collection_settlement: proof});
  }
  const closings = assessMonthlyClosingLedger(postings.input, closingLedger, now_utc, proof.evidence_as_of_utc);
  try {
    const report = history == null ? commercialReportBySegment(postings.input, policy, classification, {now_utc})
      : await commercialReportFromHistoryBySegment(structuredClone(postings.input), structuredClone(policy),
        {...structuredClone(history), now_utc}, structuredClone(classification));
    const metrics = report.status !== 'BLOCKED' && closings.status === 'HOLD'
      ? holdUnreviewedCloses(report) : report;
    return {...metrics, month, collection_settlement: proof, transaction_close: closings,
      collection_posting_counts: report.status === 'BLOCKED' ? null : postings.counts};
  } catch {
    return held('MONTHLY_FINANCE_INPUT_INVALID', {month});
  }
}
