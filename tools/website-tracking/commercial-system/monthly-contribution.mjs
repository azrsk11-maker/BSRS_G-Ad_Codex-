/** Strict Finance entry point for collected contribution in one Dubai calendar month. */
import {reconcileCollectionPostings} from './collection-postings.mjs';
import {assessMonthlyClosingLedger, withClosingEvidence} from './closing-ledger.mjs';
import {commercialReportBySegment, commercialReportFromHistoryBySegment, reportDubaiMonth} from './report.mjs';
import {assessMonthlyCollectionSettlement} from './weekly-settlement.mjs';

const held = (reason, details = {}) => ({
  status: 'BLOCKED', blockers: [reason], metrics: null, network_calls: 0, production_writes: 0, ...details,
});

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
    return {...withClosingEvidence(report, closings), month, collection_settlement: proof,
      collection_posting_counts: report.status === 'BLOCKED' ? null : postings.counts};
  } catch {
    return held('MONTHLY_FINANCE_INPUT_INVALID', {month});
  }
}
