/** All postings and settlement references in these tests are fabricated. */
import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import test from 'node:test';
import {closingLedgerFixture, reviewedClosingFixture} from './closing-ledger.fixture.mjs';
import {crosswalkFixture, financeFixture, policy, reconcileFixture} from './collection-postings.fixture.mjs';
import {collectionPostingCrosswalkHash} from './collection-postings.mjs';
import {segmentFinanceInputHash} from './segments.mjs';
import {weeklyCommercialReport, weeklyCommercialReportWithSettlement} from './weekly-report.mjs';

const from = '2026-10-31T20:00:00Z';
const to = '2026-11-07T20:00:00Z';
const now = '2026-11-10T20:00:00Z';
const receipt = 'SETTLED_COMMISSION_RECEIPT';
const adjustment = 'POSTED_REFUND_OR_COST_ADJUSTMENT';
const json = value => Buffer.from(JSON.stringify(value));
const sha256 = bytes => createHash('sha256').update(bytes).digest('hex');

function evidenceRow(posting, fields = {}) {
  const fraction = /\.\d+/.exec(posting.collected_at)?.[0] ?? '';
  const utcSeconds = new Date(posting.collected_at).toISOString().slice(0, 19);
  return {
    posting_ref: posting.record_id,
    posting_sha256: segmentFinanceInputHash(posting),
    transaction_ref: posting.transaction_ref,
    kind: posting.gross_commission_minor > 0 ? receipt : adjustment,
    evidence_ref: `fixture-only-settlement-${posting.record_id}`,
    evidence_at_utc: `${utcSeconds}${fraction}Z`,
    settled_gross_commission_minor: posting.gross_commission_minor,
    ...fields,
  };
}

function prepared(refundMinor = 4000) {
  const input = {...financeFixture('november'), from, to};
  const refund = input.collections.find(row => row.record_id === 'synthetic-export-refund-d');
  refund.collected_at = '2026-11-07T23:59:59.999999+04:00';
  refund.refund_minor = refundMinor;
  input.collections.find(row => row.record_id === 'synthetic-export-c').collected_at = to;
  const postingCrosswalk = crosswalkFixture(input);
  const canonicalRows = reconcileFixture(input, postingCrosswalk).input.collections;
  const inWeek = canonicalRows.filter(row => Date.parse(from) <= Date.parse(row.collected_at) && Date.parse(row.collected_at) < Date.parse(to));
  const evidence = inWeek.map(row => evidenceRow(row));
  const options = {now_utc: now, postingCrosswalk, approvedPostingCrosswalkHash: collectionPostingCrosswalkHash(postingCrosswalk)};
  return {input, options, evidence};
}

function settlement(input, rows, fields = {}) {
  const evidenceBytes = json(rows);
  const reviewBytes = json({
    schema: 'bsre-weekly-finance-settlement-review-v1',
    approval_ref: 'fixture-only-finance-review', source_ref: 'fixture-only-settlement-export', complete: true,
    coverage_from_utc: input.from, coverage_to_utc: input.to, evidence_as_of_utc: '2026-11-09T13:00:00Z',
    reviewed_at_utc: '2026-11-09T18:00:00Z', valid_until_utc: '2026-12-01T20:00:00Z',
    evidence_sha256: sha256(evidenceBytes), ...fields,
  });
  return {reviewBytes, approvedReviewSha256: sha256(reviewBytes), evidenceBytes};
}

function closingPacket(input) {
  return closingLedgerFixture(input, {
    schema: 'bsre-weekly-closing-ledger-review-v1', asOf: '2026-11-09T13:00:00Z',
    reviewedAt: '2026-11-09T18:00:00Z', expires: '2026-12-01T20:00:00Z',
  });
}

function withUnpaidClose() {
  const {input, options, evidence} = prepared();
  input.transactions[1].closed_at = '2026-11-01T00:00:00+04:00';
  input.transactions.push({...input.transactions[1], transaction_ref: 'fixture-next-week-close', closed_at: to});
  input.qualifications.push({record_id: 'fixture-qualified-record', person_ref: 'fixture-private-person',
    qualified_at: from, campaign_key: 'BSRE-C0001', source_class: 'ads', first_ever_confirmed: true,
    verified: true, history_verified: true, source_ref: 'fixture-qualified-source'});
  const postingCrosswalk = crosswalkFixture(input);
  return {input, options: {...options, postingCrosswalk, approvedPostingCrosswalkHash: collectionPostingCrosswalkHash(postingCrosswalk),
    settlement: settlement(input, evidence)}};
}

function assertBlocked(result) {
  assert.equal(result.status, 'BLOCKED');
  assert.ok(result.blockers.includes('WEEKLY_COLLECTION_SETTLEMENT_REQUIRED'));
  assert.equal(result.totals?.collected_net_revenue_minor, undefined);
  assert.equal(result.totals?.transactions_with_cash_receipts_in_window, undefined);
}

test('matches only in-week canonical receipts and adjustments and preserves the legacy totals', async () => {
  const {input, options, evidence} = prepared();
  const legacy = await weeklyCommercialReport(input, policy, options);
  assert.ok(!Object.hasOwn(legacy, 'collection_settlement'));
  assert.equal(legacy.totals.collected_net_revenue_minor, 186000);
  assert.equal(legacy.totals.transactions_with_cash_receipts_in_window, 1);

  const {collection_settlement: proof, ...verified} = await weeklyCommercialReport(input, policy, {
    ...options, settlement: settlement(input, evidence.toReversed()),
  });
  assert.equal(proof.status, 'MATCHED_REVIEWED_SETTLEMENT');
  assert.equal(proof.commission_receipts, 2);
  assert.equal(proof.adjustment_postings, 1);
  assert.deepEqual(verified, legacy);
  const result = JSON.stringify(proof);
  for (const row of evidence) assert.ok(!result.includes(row.evidence_ref));
});

test('the explicit strict entry point requires settlement proof even for a valid legacy report', async () => {
  const {input, options} = prepared();
  const legacy = await weeklyCommercialReport(input, policy, options);
  assert.equal(legacy.status, 'CALCULATED_OFFLINE_NOT_RECONCILED_WITH_PROVIDER');
  assert.ok(!Object.hasOwn(legacy, 'collection_settlement'));
  assertBlocked(await weeklyCommercialReportWithSettlement(input, policy, options));
});

test('strict weekly cash stays available while an unreviewed contractual close count holds', async () => {
  const {input, options, evidence} = prepared();
  const result = await weeklyCommercialReportWithSettlement(input, policy, {
    ...options, settlement: settlement(input, evidence),
  });
  assert.equal(result.collection_settlement.status, 'MATCHED_REVIEWED_SETTLEMENT');
  assert.equal(result.totals.transactions_closed_in_window, null);
  assert.equal(result.transaction_close.status, 'HOLD');
  assert.equal(result.totals.collected_net_revenue_minor, 186000);
  assert.equal(result.totals.transactions_with_cash_receipts_in_window, 1);
  assert.ok(result.campaigns.every(row => row.allocated_transaction_weight_in_window_ppm === null));
});

test('strict reporting keeps an approved unpaid close separate from a prior close with current cash', async () => {
  const {input, options} = withUnpaidClose();
  const packet = closingPacket(input);
  const [close] = JSON.parse(packet.ledgerBytes);
  close.recorded_at_utc = '2026-11-09T13:00:00Z';
  const testClose = {...close, outcome_id: '00000000-0000-4000-8000-000000000009',
    transaction_ref: 'fixture-test-only-close', source_evidence_ref: 'fixture-test-only-evidence', is_test: true};
  const closingLedger = reviewedClosingFixture([close, {...close}, testClose], JSON.parse(packet.reviewBytes));
  const result = await weeklyCommercialReportWithSettlement(input, policy, {...options, closingLedger});

  assert.equal(result.transaction_close.status, 'MATCHED_REVIEWED_CLOSINGS');
  assert.equal(result.transaction_close.evidence_as_of_utc, result.collection_settlement.evidence_as_of_utc);
  assert.equal(result.totals.transactions_closed_in_window, 1);
  assert.equal(result.totals.transactions_with_cash_receipts_in_window, 1);
  assert.equal(result.totals.first_ever_qualified_people, 1);
  assert.equal(result.totals.collected_net_revenue_minor, 186000);
  assert.equal(result.campaigns.find(row => row.campaign_key === 'OTHER_SOURCE').allocated_transaction_weight_in_window_ppm, 1000000);
  assert.ok(!JSON.stringify(result).includes(close.source_evidence_ref));
  assert.ok(!JSON.stringify(result).includes(close.outcome_id));
});

test('a complete reviewed empty week can report zero closes alongside prior-transaction cash', async () => {
  const {input, options, evidence} = prepared();
  const result = await weeklyCommercialReportWithSettlement(input, policy, {
    ...options, settlement: settlement(input, evidence), closingLedger: closingPacket(input),
  });
  assert.equal(result.transaction_close.status, 'MATCHED_REVIEWED_CLOSINGS');
  assert.equal(result.totals.transactions_closed_in_window, 0);
  assert.equal(result.totals.transactions_with_cash_receipts_in_window, 1);
  assert.equal(result.totals.collected_net_revenue_minor, 186000);
});

test('strict weekly close holds for wrong scope, cutoff, cohort or authority while collecting cash', async t => {
  const {input, options} = withUnpaidClose();
  const packet = closingPacket(input);
  const [row] = JSON.parse(packet.ledgerBytes);
  const review = JSON.parse(packet.reviewBytes);
  const cases = [
    ['monthly schema', reviewedClosingFixture([row], {...review, schema: 'bsre-monthly-closing-ledger-review-v1'})],
    ['wrong week', reviewedClosingFixture([row], {...review, coverage_to_utc: '2026-11-08T20:00:00Z'})],
    ['different cutoff', reviewedClosingFixture([row], {...review, evidence_as_of_utc: '2026-11-09T13:00:00.000001Z'})],
    ['late recording', reviewedClosingFixture([{...row, recorded_at_utc: '2026-11-09T13:00:00.000001Z'}], review)],
    ['same-count different close', reviewedClosingFixture([{...row, transaction_ref: 'fixture-unmatched-close'}], review)],
    ['missing approval', {...packet, approvedReviewSha256: undefined}],
  ];
  for (const [label, closingLedger] of cases) {
    await t.test(label, async () => {
      const result = await weeklyCommercialReportWithSettlement(input, policy, {...options, closingLedger});
      assert.equal(result.transaction_close.status, 'HOLD');
      assert.equal(result.totals.transactions_closed_in_window, null);
      assert.equal(result.totals.transactions_with_cash_receipts_in_window, 1);
      assert.equal(result.totals.first_ever_qualified_people, 1);
      assert.equal(result.totals.collected_net_revenue_minor, 186000);
    });
  }
});

test('reusing an immutable ID in an approved mandate and close holds both outcomes without holding cash', async () => {
  const {input, options} = withUnpaidClose();
  const closingLedger = closingPacket(input);
  const [close] = JSON.parse(closingLedger.ledgerBytes);
  const ledgerBytes = json([{outcome_id: close.outcome_id, stage: 'mandate_signed', source_kind: 'authorized_ledger',
    source_evidence_ref: 'fixture-mandate-proof', occurred_at_utc: from, recorded_at_utc: from,
    is_test: false, adjusts_outcome_id: null}]);
  const mandateReview = JSON.parse(closingLedger.reviewBytes);
  mandateReview.schema = 'bsre-weekly-mandate-offer-review-v1';
  mandateReview.scope = 'business';
  mandateReview.ledger_sha256 = sha256(ledgerBytes);
  const reviewBytes = json(mandateReview);
  const result = await weeklyCommercialReportWithSettlement(input, policy, {
    ...options, closingLedger, mandatesAndOffers: {ledgerBytes, reviewBytes, approvedReviewSha256: sha256(reviewBytes)},
  });
  assert.equal(result.transaction_close.hold, 'WEEKLY_OUTCOME_ID_CONFLICT');
  assert.equal(result.weekly_mandates_and_offers.hold, 'WEEKLY_OUTCOME_ID_CONFLICT');
  assert.equal(result.totals.transactions_closed_in_window, null);
  assert.equal(result.totals.collected_net_revenue_minor, 186000);
  assert.ok(!JSON.stringify(result).includes(close.outcome_id));
});

test('holds a payable-only projection that the legacy calculation counted as collected cash', async () => {
  const input = {...financeFixture('november'), from: '2026-11-21T20:00:00Z', to: '2026-11-28T20:00:00Z'};
  const payable = {
    ...input.collections[0], record_id: 'synthetic-payable-invoice', source_ref: 'SYNTHETIC-UNSETTLED-PAYABLE-INVOICE',
    transaction_ref: 'synthetic-contract-without-payment', collected_at: '2026-11-25T12:00:00+04:00',
    gross_commission_minor: 100000, vat_minor: 0, pass_through_minor: 0, agent_payout_minor: 0,
    referral_payout_minor: 0, direct_cost_minor: 0, nonmedia_acquisition_minor: 0,
  };
  input.collections.push(payable);
  const postingCrosswalk = crosswalkFixture(input);
  postingCrosswalk.entries.push({record_id: payable.record_id, posting_ref: 'synthetic-posted-payable'});
  const options = {now_utc: '2026-11-30T12:00:00Z', postingCrosswalk, approvedPostingCrosswalkHash: collectionPostingCrosswalkHash(postingCrosswalk)};
  const legacy = await weeklyCommercialReport(input, policy, options);
  assert.equal(legacy.totals.transactions_closed_in_window, 1);
  assert.equal(legacy.totals.transactions_with_cash_receipts_in_window, 1);
  assert.equal(legacy.totals.collected_net_revenue_minor, 100000);

  const canonical = reconcileFixture(input, postingCrosswalk).input.collections.find(row => row.record_id === 'synthetic-posted-payable');
  const invoice = evidenceRow(canonical, {kind: 'PAYABLE_INVOICE'});
  const proof = settlement(input, [invoice], {evidence_as_of_utc: options.now_utc, reviewed_at_utc: options.now_utc});
  assertBlocked(await weeklyCommercialReport(input, policy, {...options, settlement: proof}));
});

test('a complete reviewed empty period can preserve a close with zero cash', async () => {
  const input = {...financeFixture('november'), from: '2026-11-21T20:00:00Z', to: '2026-11-28T20:00:00Z'};
  const postingCrosswalk = crosswalkFixture(input);
  const now_utc = '2026-11-30T12:00:00Z';
  const review = settlement(input, [], {evidence_as_of_utc: now_utc, reviewed_at_utc: now_utc});
  const result = await weeklyCommercialReport(input, policy, {
    now_utc, postingCrosswalk, approvedPostingCrosswalkHash: collectionPostingCrosswalkHash(postingCrosswalk), settlement: review,
  });
  assert.equal(result.collection_settlement.status, 'MATCHED_REVIEWED_SETTLEMENT');
  assert.equal(result.collection_settlement.commission_receipts, 0);
  assert.equal(result.collection_settlement.adjustment_postings, 0);
  assert.equal(result.totals.transactions_closed_in_window, 1);
  assert.equal(result.totals.transactions_with_cash_receipts_in_window, 0);
  assert.equal(result.totals.collected_net_revenue_minor, 0);
});

test('an empty adjustment posting cannot satisfy strict settlement review', async () => {
  const {input, options, evidence} = prepared(0);
  assertBlocked(await weeklyCommercialReport(input, policy, {...options, settlement: settlement(input, evidence)}));
});

test('blocks cash reporting for malformed or unreviewed settlement proof', async t => {
  const {input, options, evidence} = prepared();
  const valid = settlement(input, evidence);
  const cases = {
    'missing strict review': {},
    'missing approval digest': {...valid, approvedReviewSha256: undefined},
    'altered review bytes': {...valid, reviewBytes: Buffer.concat([valid.reviewBytes, Buffer.from(' ')])},
    'altered evidence bytes': {...valid, evidenceBytes: Buffer.concat([valid.evidenceBytes, Buffer.from(' ')])},
    'incomplete coverage': settlement(input, evidence, {complete: false}),
    'wrong coverage': settlement(input, evidence, {coverage_to_utc: '2026-11-08T20:00:00Z'}),
    'stale approval': settlement(input, evidence, {valid_until_utc: now}),
    'future approval': settlement(input, evidence, {reviewed_at_utc: '2026-11-11T13:00:00Z'}),
    'future evidence cutoff': settlement(input, evidence, {evidence_as_of_utc: '2026-11-11T13:00:00Z'}),
  };
  for (const [name, proof] of Object.entries(cases)) {
    await t.test(name, async () => assertBlocked(await weeklyCommercialReport(input, policy, {...options, settlement: proof})));
  }
});

test('blocks a mismatch between reviewed settlement rows and the exact canonical postings', async t => {
  const {input, options, evidence} = prepared();
  const [first, second] = evidence.filter(row => row.kind === receipt);
  const refund = evidence.find(row => row.kind === adjustment);
  const replace = fields => [{...first, ...fields}, second, refund];
  const cases = {
    'missing positive posting': [second, refund],
    'missing adjustment posting': [first, refund],
    'duplicate posting identity': [...evidence, {...first}],
    'one proof reference reused for two canonical postings': replace({evidence_ref: second.evidence_ref}),
    'a payable row marked as an adjustment': replace({kind: adjustment, settled_gross_commission_minor: 0}),
    'unrecognized settlement kind': replace({kind: 'OTHER_FINANCE_POSTING'}),
    'wrong canonical row hash': replace({posting_sha256: 'a'.repeat(64)}),
    'wrong transaction': replace({transaction_ref: 'synthetic-contract-without-payment'}),
    'wrong gross settlement amount': replace({settled_gross_commission_minor: first.settled_gross_commission_minor - 1}),
    'wrong receipt timestamp by one microsecond': replace({evidence_at_utc: '2026-10-31T20:00:00.000001Z'}),
    'future receipt timestamp': replace({evidence_at_utc: '2026-11-11T13:00:00Z'}),
  };
  for (const [name, rows] of Object.entries(cases)) {
    await t.test(name, async () => {
      assertBlocked(await weeklyCommercialReport(input, policy, {...options, settlement: settlement(input, rows)}));
    });
  }
});
