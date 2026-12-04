/** Synthetic authorized-close records for commercial report verification. */
import {createHash} from 'node:crypto';
import {reportInstantMicros} from './report.mjs';

const json = value => Buffer.from(JSON.stringify(value));
const digest = bytes => createHash('sha256').update(bytes).digest('hex');

export function reviewedClosingFixture(rows, review) {
  const ledgerBytes = json(rows);
  const reviewBytes = json({...review, ledger_sha256: digest(ledgerBytes)});
  return {ledgerBytes, reviewBytes, approvedReviewSha256: digest(reviewBytes)};
}

export function closingLedgerFixture({from, to, transactions},
  {asOf, reviewedAt, expires, schema = 'bsre-monthly-closing-ledger-review-v1'}) {
  const bounds = [reportInstantMicros(from), reportInstantMicros(to)];
  const rows = transactions.filter(row => {
    const instant = reportInstantMicros(row.closed_at);
    return bounds[0] <= instant && instant < bounds[1];
  }).map((row, index) => {
    const fraction = /\.\d+/.exec(row.closed_at)?.[0]?.slice(0, 7) ?? '';
    const instant = new Date(row.closed_at).toISOString().slice(0, 19) + fraction + 'Z';
    const id = String(index + 1).padStart(12, '0');
    return {outcome_id: `00000000-0000-4000-8000-${id}`, transaction_ref: row.transaction_ref,
      stage: 'transaction_closed', source_kind: 'authorized_ledger', source_evidence_ref: `fixture-private-closing-${id}`,
      occurred_at_utc: instant, recorded_at_utc: instant, is_test: false, adjusts_outcome_id: null};
  });
  return reviewedClosingFixture(rows, {
    schema,
    approval_ref: 'fixture-close-ledger-approval', source_ref: 'fixture-authorized-closure-register',
    complete: true, coverage_from_utc: from, coverage_to_utc: to, evidence_as_of_utc: asOf,
    reviewed_at_utc: reviewedAt, valid_until_utc: expires,
  });
}

