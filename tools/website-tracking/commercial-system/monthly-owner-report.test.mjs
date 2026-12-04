/** Owner report integration with fabricated Finance evidence and separate synthetic cohorts. */
import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import test from 'node:test';
import {financeFixture, policy, reconcileFixture} from './collection-postings.fixture.mjs';
import {collectionPostingCrosswalkHash} from './collection-postings.mjs';
import {closingLedgerFixture, reviewedClosingFixture} from './monthly-closing-ledger.fixture.mjs';
import {monthlyOwnerReport} from './monthly-owner-report.mjs';
import {segmentClassificationHash, segmentFinanceInputHash} from './segments.mjs';

const november = {month: '2026-11', from: '2026-10-31T20:00:00Z', to: '2026-11-30T20:00:00Z'};
const october = {month: '2026-10', from: '2026-09-30T20:00:00Z', to: '2026-10-31T20:00:00Z'};
const now = '2026-12-05T12:00:00Z';
const ignoredChildClock = '2026-12-09T12:00:00Z';
const contributionAsOf = '2026-12-03T03:00:00Z';
const lagAsOf = '2026-12-02T06:00:00Z';
const paybackAsOf = '2026-12-02T20:00:00Z';
const reviewed = '2026-12-03T12:00:00Z';
const expires = '2026-12-07T12:00:00Z';
const sectionNames = ['acquisition_balance', 'attribution_gaps', 'collection_lag', 'contribution', 'payback'];
const seed = financeFixture('november');
const json = value => Buffer.from(JSON.stringify(value));
const sha256 = bytes => createHash('sha256').update(bytes).digest('hex');
const endpoint = (month, day) => `${month}-${day}T08:00:00Z`;

function trade(ref, closed_at, allocations) {
  return {...seed.transactions[0], transaction_ref: `fixture-private-trade-${ref}`, closed_at, allocations};
}

function posting(ref, transaction, collected_at, gross_commission_minor, direct_cost_minor = 0) {
  return {...seed.collections[0], record_id: `fixture-private-export-${ref}`, transaction_ref: transaction.transaction_ref,
    collected_at, gross_commission_minor, direct_cost_minor, vat_minor: 0, refund_minor: 0, pass_through_minor: 0,
    agent_payout_minor: 0, referral_payout_minor: 0, nonmedia_acquisition_minor: 0};
}

function finance({from, to}, transactions, collections, spend = []) {
  const input = {...structuredClone(seed), from, to, transactions, collections, spend};
  const postingCrosswalk = {schema: 'bsre-finance-posting-crosswalk-v1', finance_input_sha256: segmentFinanceInputHash(input),
    entries: collections.map(row => ({record_id: row.record_id, posting_ref: `fixture-private-posting-${row.record_id}`}))};
  return {input, canonical: reconcileFixture(input, postingCrosswalk).input, postingCrosswalk,
    approvedPostingCrosswalkHash: collectionPostingCrosswalkHash(postingCrosswalk)};
}

function reviewPacket(fields, payload) {
  const reviewBytes = json({approval_ref: 'fixture-review-approval',
    reviewed_at_utc: reviewed, valid_until_utc: expires, ...fields});
  return {reviewBytes, approvedReviewSha256: sha256(reviewBytes), now_utc: ignoredChildClock, ...payload};
}

function receiptEvidence(canonical) {
  return json(canonical.collections.map(row => ({
    posting_ref: row.record_id, posting_sha256: segmentFinanceInputHash(row), transaction_ref: row.transaction_ref,
    kind: 'SETTLED_COMMISSION_RECEIPT', evidence_ref: `fixture-private-receipt-${row.record_id}`,
    evidence_at_utc: row.collected_at, settled_gross_commission_minor: row.gross_commission_minor,
  })));
}

function allocation(transaction, index, segment, property_emirate, audience_origin) {
  const {campaign_key, source_class = 'ads'} = transaction.allocations[index];
  return {entity: {kind: 'transaction_allocation', transaction_ref: transaction.transaction_ref, campaign_key, source_class},
    segment, evidence_ref: `fixture-private-allocation-${transaction.transaction_ref}-${index}`, property_emirate, audience_origin};
}

function contributionPacket(period) {
  const {month, from, to} = period;
  const purchase = trade('purchase', `${month}-02T12:00:00+04:00`, [{campaign_key: 'BSRE-C0001', weight_ppm: 600000},
    {campaign_key: null, source_class: 'ads', weight_ppm: 400000}]);
  const rent = trade('rent', endpoint(month, '03'), [{campaign_key: null, source_class: 'other', weight_ppm: 1000000}]);
  const unknown = trade('unknown', endpoint(month, '04'), [{campaign_key: null, source_class: 'unknown', weight_ppm: 1000000}]);
  const segments = ['residential_purchase', 'residential_rental', 'owner_mandate_acquisition'];
  const spend = [3000, 1200, 600].map((amount_minor, index) => ({
    ...seed.spend[0], date: `${month}-01`, campaign_key: `BSRE-C000${index + 1}`, amount_minor,
  }));
  const {input, canonical, postingCrosswalk, approvedPostingCrosswalkHash} = finance(period, [purchase, rent, unknown], [
    posting('purchase', purchase, endpoint(month, '12'), 10000, 2000),
    posting('rent', rent, endpoint(month, '13'), 2000, 200),
    posting('unknown', unknown, endpoint(month, '14'), 500),
  ], spend);
  const classification = {
    schema: 'bsre-commercial-segment-classification-v2', verified_export: true, source_ref: 'fixture-segment-export',
    finance_source_ref: input.source_ref, finance_policy_approval_ref: policy.approval_ref,
    finance_input_sha256: segmentFinanceInputHash(canonical), from, to, reviewed_at_utc: reviewed, valid_until_utc: expires,
    rows: [
      ...spend.map(({campaign_key, date}, i) => ({entity: {kind: 'spend', campaign_key, date}, segment: segments[i],
        evidence_ref: `fixture-private-spend-${i}`})),
      allocation(purchase, 0, segments[0], 'dubai', 'GB'), allocation(purchase, 1, segments[2], 'dubai', 'AE'),
      allocation(rent, 0, segments[1], 'abu_dhabi', 'AE'), allocation(unknown, 0, 'commercial_lease', 'unknown', 'UNKNOWN'),
    ],
  };
  const segment_classification = {approved: true, approval_ref: 'fixture-classification-approval',
    classification_sha256: segmentClassificationHash(classification)};
  const evidenceBytes = receiptEvidence(canonical);
  const settlement = reviewPacket({schema: 'bsre-monthly-finance-settlement-review-v1', source_ref: 'fixture-settlement-source', complete: true,
    coverage_from_utc: from, coverage_to_utc: to, evidence_as_of_utc: contributionAsOf, evidence_sha256: sha256(evidenceBytes)}, {evidenceBytes});
  const closingLedger = closingLedgerFixture(input, {asOf: contributionAsOf, reviewedAt: reviewed, expires});
  return {input, policy: {...policy, segment_classification},
    options: {now_utc: ignoredChildClock, postingCrosswalk, approvedPostingCrosswalkHash, classification, settlement, closingLedger}};
}

function lagPacket(period, reviewFields = {}) {
  const {month, from, to} = period;
  const closed = trade('lag-settled', endpoint(month, '05'), [{campaign_key: null, source_class: 'other', weight_ppm: 1000000}]);
  const waiting = trade('lag-waiting', endpoint(month, '11'), closed.allocations);
  const received = posting('lag', closed, `${month}-05T08:00:00.000003Z`, 3200);
  const {input, canonical, postingCrosswalk, approvedPostingCrosswalkHash} = finance(period, [closed, waiting], [received]);
  const evidenceBytes = receiptEvidence(canonical);
  const closingLedger = closingLedgerFixture(input, {asOf: lagAsOf, reviewedAt: reviewed, expires});
  const options = reviewPacket({schema: 'bsre-monthly-collection-lag-review-v2', source_ref: 'fixture-lag-source', complete_cohort_history: true,
    finance_input_sha256: segmentFinanceInputHash(input), posting_crosswalk_sha256: approvedPostingCrosswalkHash,
    coverage_from_utc: from, coverage_to_utc: to, evidence_as_of_utc: lagAsOf, evidence_sha256: sha256(evidenceBytes),
    closing_review_sha256: closingLedger.approvedReviewSha256,
    ...reviewFields}, {postingCrosswalk, approvedPostingCrosswalkHash, evidenceBytes, closingLedger});
  return {input, options};
}

function paybackPacket({month}) {
  const cohort_ref = `fixture-private-payback-${month}`;
  const row = (ref, day, kind, amount_minor) => ({posting_ref: `fixture-private-payback-${ref}`, cohort_ref,
    effective_date: `${month}-${day}`, kind, amount_minor});
  const acquisitionBytes = json([row('media', '01', 'MEDIA_OUTLAY', 7000), row('fee', '01', 'NONMEDIA_OUTLAY', 2000)]);
  const contributionBytes = json([row('earned', '11', 'SETTLED_CONTRIBUTION', 15000),
    row('refund', '12', 'SETTLED_CONTRIBUTION_ADJUSTMENT', -2000)]);
  return reviewPacket({schema: 'bsre-monthly-cohort-payback-review-v1', finance_policy_approval_ref: policy.approval_ref,
    cohort_month: month, cohort_ref, coverage_from_dubai: `${month}-01`, coverage_through_dubai: '2026-12-02',
    complete_acquisition_costs: true, complete_collected_contribution: true, contribution_basis: 'settled_contribution_before_acquisition',
    acquisition_sha256: sha256(acquisitionBytes), contribution_sha256: sha256(contributionBytes), evidence_as_of_utc: paybackAsOf},
  {acquisitionBytes, contributionBytes});
}

function reportInput(period = november) {
  return {month: period.month, now_utc: now, contribution: contributionPacket(period), collectionLag: lagPacket(period), payback: paybackPacket(period)};
}

function assertHeld(section) {
  assert.equal(section.status, 'HELD');
  assert.equal(section.metrics, null);
}

function counts(spend, cashWeight, contribution) {
  return {media_spend_minor: spend, allocated_cash_receipt_transaction_weight_ppm: cashWeight,
    allocated_contribution_before_acquisition_minor: contribution, first_ever_qualified_people: null};
}

test('an owner report with only a Finance close projection holds collection lag', async () => {
  const input = reportInput();
  const {closingLedger, ...options} = input.collectionLag.options;
  const {closing_review_sha256, ...v1} = JSON.parse(options.reviewBytes);
  v1.schema = 'bsre-monthly-collection-lag-review-v1';
  options.reviewBytes = json(v1);
  options.approvedReviewSha256 = sha256(options.reviewBytes);
  input.collectionLag.options = options;

  const result = await monthlyOwnerReport(input);
  assert.equal(result.status, 'PARTIAL_OFFLINE');
  assert.equal(result.sections.collection_lag.hold, 'OWNER_REPORT_AUTHORIZED_CLOSE_LEDGER_REQUIRED');
  assertHeld(result.sections.collection_lag);
  assert.equal(result.sections.contribution.status, 'CALCULATED');
  assert.equal(result.sections.contribution.transaction_close.status, 'MATCHED_REVIEWED_CLOSINGS');
});

test('combines independently reviewed sections and keeps exact acquisition mix, attribution gaps and scopes', async () => {
  const result = await monthlyOwnerReport(reportInput());
  assert.equal(result.status, 'CALCULATED_OFFLINE_REVIEWED_CORE');
  assert.equal(result.month, november.month);
  assert.deepEqual(Object.keys(result.sections).sort(), sectionNames);
  const {contribution, collection_lag: lag, payback, acquisition_balance: balance, attribution_gaps: gaps} = result.sections;
  for (const section of Object.values(result.sections)) {
    assert.equal(section.status, 'CALCULATED');
    assert.equal(section.month, november.month);
  }

  assert.equal(contribution.scope, 'CALENDAR_MONTH_SETTLED_POSTINGS');
  assert.equal(contribution.evidence_as_of_utc, contributionAsOf);
  assert.equal(contribution.metrics.collected_net_revenue_minor, 12500);
  assert.equal(contribution.metrics.contribution_before_acquisition_minor, 10300);
  assert.equal(contribution.metrics.transactions_closed_in_window, 3);
  assert.equal(contribution.transaction_close.status, 'MATCHED_REVIEWED_CLOSINGS');
  assert.equal(contribution.geography.status, 'CALCULATED_OFFLINE_REVIEWED_CLASSIFICATION');
  assert.equal(lag.scope, 'CLOSE_MONTH_COHORT');
  assert.equal(lag.evidence_as_of_utc, lagAsOf);
  assert.equal(lag.metrics.closed_transactions, 2);
  assert.equal(lag.metrics.lag_microseconds.median, '3');
  assert.equal(payback.scope, 'ACQUISITION_MONTH_COHORT');
  assert.equal(payback.evidence_as_of_utc, paybackAsOf);
  assert.equal(payback.metrics.settled_contribution_minor, 13000);
  assert.equal(payback.metrics.balance_minor, 4000);

  assert.deepEqual(balance.groups, {buyer_demand: counts(3000, 600000, 4800), rental_demand: counts(1200, 2000000, 2300),
    listing_acquisition: counts(600, 400000, 3200)});
  assert.deepEqual(gaps.sources, {mapped_ads: counts(4800, 600000, 4800), ads_unmapped: counts(0, 400000, 3200),
    other_source: counts(0, 1000000, 1800), unknown_source: counts(0, 1000000, 500)});
  assert.ok(!JSON.stringify(result).includes('fixture-private-'));
  assert.equal(result.marginal_spending_opportunities, null);
  assert.equal(result.owner_decisions, null);
  assert.notEqual(result.budget_change_authorized, true);
});

test('missing Finance settlement preserves the independent lag and payback metrics', async () => {
  const input = reportInput();
  delete input.contribution.options.settlement;
  const {status, sections} = await monthlyOwnerReport(input);
  assert.equal(status, 'PARTIAL_OFFLINE');
  for (const name of ['contribution', 'acquisition_balance', 'attribution_gaps']) assertHeld(sections[name]);
  assert.equal(sections.collection_lag.metrics.lag_microseconds.median, '3');
  assert.equal(sections.payback.metrics.balance_minor, 4000);
});

test('the lag cohort cannot certify the separate contribution close count', async () => {
  const input = reportInput();
  delete input.contribution.options.closingLedger;
  const result = await monthlyOwnerReport(input);
  const {contribution, collection_lag, acquisition_balance, attribution_gaps} = result.sections;
  assert.equal(result.status, 'PARTIAL_OFFLINE');
  assert.equal(contribution.metrics.transactions_closed_in_window, null);
  assert.equal(contribution.transaction_close.hold, 'COLLECTION_LAG_CLOSE_LEDGER_REQUIRED');
  assert.ok(result.risks.includes('MONTHLY_CONTRIBUTION_CLOSE_LEDGER_HELD'));
  assert.equal(contribution.metrics.collected_net_revenue_minor, 12500);
  assert.equal(contribution.metrics.transactions_with_cash_receipts_in_window, 3);
  assert.equal(contribution.geography.status, 'CALCULATED_OFFLINE_REVIEWED_CLASSIFICATION');
  assert.equal(collection_lag.metrics.closed_transactions, 2);
  assert.equal(acquisition_balance.groups.buyer_demand.media_spend_minor, 3000);
  assert.equal(attribution_gaps.sources.other_source.allocated_contribution_before_acquisition_minor, 1800);
});

test('a same-month ledger with another cutoff or a same-size cohort mismatch holds only the close count', async () => {
  const input = reportInput();
  const {contribution, collectionLag} = input;
  contribution.options.closingLedger = collectionLag.options.closingLedger;
  const cutoffMismatch = await monthlyOwnerReport(input);
  assert.equal(cutoffMismatch.sections.contribution.metrics.transactions_closed_in_window, null);
  assert.equal(cutoffMismatch.sections.contribution.transaction_close.hold, 'COLLECTION_LAG_CLOSE_REVIEW_INCOMPLETE_OR_STALE');

  const matching = contributionPacket(november).options.closingLedger;
  const rows = JSON.parse(matching.ledgerBytes);
  rows[0].transaction_ref = 'fixture-private-unmatched-close';
  contribution.options.closingLedger = reviewedClosingFixture(rows, JSON.parse(matching.reviewBytes));
  const cohortMismatch = await monthlyOwnerReport(input);
  assert.equal(cohortMismatch.sections.contribution.metrics.transactions_closed_in_window, null);
  assert.equal(cohortMismatch.sections.contribution.transaction_close.hold, 'COLLECTION_LAG_CLOSE_LEDGER_COHORT_MISMATCH');
  assert.equal(cohortMismatch.sections.contribution.metrics.collected_net_revenue_minor, 12500);
  assert.equal(cohortMismatch.sections.collection_lag.metrics.closed_transactions, 2);
});

test('an approved complete empty contribution cohort reports zero closes', async () => {
  const {input, postingCrosswalk, approvedPostingCrosswalkHash} = finance(november, [], []);
  const evidenceBytes = json([]);
  const settlement = reviewPacket({schema: 'bsre-monthly-finance-settlement-review-v1',
    source_ref: 'fixture-empty-settlement', complete: true, coverage_from_utc: input.from, coverage_to_utc: input.to,
    evidence_as_of_utc: contributionAsOf, evidence_sha256: sha256(evidenceBytes)}, {evidenceBytes});
  const closingLedger = closingLedgerFixture(input, {asOf: contributionAsOf, reviewedAt: reviewed, expires});
  const result = await monthlyOwnerReport({month: november.month, now_utc: now,
    contribution: {input, policy, options: {postingCrosswalk, approvedPostingCrosswalkHash, settlement, closingLedger}}});
  assert.equal(result.sections.contribution.metrics.transactions_closed_in_window, 0);
  assert.equal(result.sections.contribution.transaction_close.status, 'MATCHED_REVIEWED_CLOSINGS');
  assert.equal(result.sections.contribution.metrics.collected_net_revenue_minor, 0);
});

test('a valid legacy classification retains monthly Finance while missing geography makes the result partial', async () => {
  const input = reportInput();
  const {options, policy: approvedPolicy} = input.contribution;
  options.classification.schema = 'bsre-commercial-segment-classification-v1';
  options.classification.rows = options.classification.rows.map(({property_emirate, audience_origin, ...row}) => row);
  approvedPolicy.segment_classification.classification_sha256 = segmentClassificationHash(options.classification);
  const {status, sections} = await monthlyOwnerReport(input);
  assert.equal(status, 'PARTIAL_OFFLINE');
  assert.equal(sections.contribution.status, 'CALCULATED');
  assert.equal(sections.contribution.metrics.collected_net_revenue_minor, 12500);
  assertHeld(sections.contribution.geography);
  assert.equal(sections.contribution.geography.rows, null);
  assert.equal(sections.contribution.geography.totals, null);
  for (const name of ['collection_lag', 'payback', 'acquisition_balance', 'attribution_gaps']) {
    assert.equal(sections[name].status, 'CALCULATED');
  }
});

test('uses the owner evaluation clock to hold a stale section even when its own clock would pass', async () => {
  const input = reportInput();
  input.collectionLag = lagPacket(november, {valid_until_utc: '2026-12-04T12:00:00Z'});
  input.collectionLag.options.now_utc = '2026-12-03T18:00:00Z';
  const {status, sections} = await monthlyOwnerReport(input);
  assert.equal(status, 'PARTIAL_OFFLINE');
  assertHeld(sections.collection_lag);
  assert.equal(sections.contribution.status, 'CALCULATED');
  assert.equal(sections.payback.status, 'CALCULATED');
});

test('a valid different month cannot populate sections of the requested report', async () => {
  const input = reportInput(october);
  assert.equal((await monthlyOwnerReport(input)).status, 'CALCULATED_OFFLINE_REVIEWED_CORE');

  const foreign = await monthlyOwnerReport({...input, month: november.month});
  assert.equal(foreign.status, 'HELD');
  for (const section of Object.values(foreign.sections)) assertHeld(section);

  const partial = await monthlyOwnerReport({...reportInput(), payback: input.payback});
  assert.equal(partial.status, 'PARTIAL_OFFLINE');
  assertHeld(partial.sections.payback);
  assert.equal(partial.sections.contribution.metrics.collected_net_revenue_minor, 12500);
  assert.equal(partial.sections.collection_lag.metrics.lag_microseconds.median, '3');
});

test('omitted packets or an invalid requested month leave the owner report held', async () => {
  for (const input of [{month: november.month, now_utc: now}, {...reportInput(), month: '2026-13'}]) {
    const result = await monthlyOwnerReport(input);
    assert.equal(result.status, 'HELD');
    assert.deepEqual(Object.keys(result.sections).sort(), sectionNames);
    for (const section of Object.values(result.sections)) assertHeld(section);
  }
});
