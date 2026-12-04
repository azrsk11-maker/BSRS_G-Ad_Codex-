/** All allocations, geography classifications and settlement evidence are fabricated. */
import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import test from 'node:test';
import {financeFixture, policy, reconcileFixture} from './collection-postings.fixture.mjs';
import {collectionPostingCrosswalkHash} from './collection-postings.mjs';
import {closingLedgerFixture} from './monthly-closing-ledger.fixture.mjs';
import {monthlyCommercialContribution} from './monthly-contribution.mjs';
import {commercialReportBySegment} from './report.mjs';
import {segmentClassificationHash, segmentFinanceInputHash} from './segments.mjs';

const from = '2026-10-31T20:00:00Z';
const to = '2026-11-30T20:00:00Z';
const now_utc = '2026-12-03T12:00:00Z';
const v1 = 'bsre-commercial-segment-classification-v1';
const v2 = 'bsre-commercial-segment-classification-v2';
const buyer = 'residential_purchase';
const owner = 'owner_mandate_acquisition';
const json = value => Buffer.from(JSON.stringify(value));
const sha256 = bytes => createHash('sha256').update(bytes).digest('hex');
const financeSeed = financeFixture('november');

function transaction(ref, allocations) {
  return {...financeSeed.transactions[0], transaction_ref: `fixture-only-transaction-${ref}`,
    closed_at: '2026-11-01T00:00:00+04:00', allocations};
}

function posting(ref, record, fields) {
  return {
    ...financeSeed.collections[0], record_id: `fixture-only-export-${ref}`, transaction_ref: record.transaction_ref,
    collected_at: '2026-11-02T12:00:00+04:00', gross_commission_minor: 0, vat_minor: 0, refund_minor: 0,
    pass_through_minor: 0, agent_payout_minor: 0, referral_payout_minor: 0, direct_cost_minor: 0,
    nonmedia_acquisition_minor: 0, ...fields,
  };
}

function ads(campaign_key, weight_ppm = 1000000) {
  return {campaign_key, weight_ppm};
}

function allocation(record, index, segment, geography) {
  const {campaign_key, source_class = 'ads'} = record.allocations[index];
  return {entity: {kind: 'transaction_allocation', transaction_ref: record.transaction_ref, campaign_key, source_class},
    segment, evidence_ref: `fixture-only-geo-evidence-${record.transaction_ref}-${index}`, ...geography};
}

function fixture() {
  const split = transaction('split', [ads('BSRE-C0001', 600000), ads('BSRE-C0002', 400000)]);
  const sameTuple = transaction('same-tuple', [ads('BSRE-C0003')]);
  const differentAudience = transaction('different-audience', [ads('BSRE-C0004')]);
  const outsideUae = transaction('outside-uae', [ads('BSRE-C0005')]);
  const unknown = transaction('unknown', [{campaign_key: null, source_class: 'unknown', weight_ppm: 1000000}]);
  const closeOnly = transaction('close-only', [ads('BSRE-C0006')]);
  const input = {...structuredClone(financeSeed), from, to, spend: [],
    transactions: [split, sameTuple, differentAudience, outsideUae, unknown, closeOnly],
    collections: [
      posting('split-receipt', split, {gross_commission_minor: 10501, vat_minor: 501, agent_payout_minor: 2000, referral_payout_minor: 1000}),
      posting('split-refund', split, {refund_minor: 1001}),
      posting('same-tuple', sameTuple, {gross_commission_minor: 1100, vat_minor: 100, direct_cost_minor: 200}),
      posting('different-audience', differentAudience, {gross_commission_minor: 700, direct_cost_minor: 100}),
      posting('outside-uae', outsideUae, {gross_commission_minor: 500, direct_cost_minor: 100}),
      posting('unknown-refund', unknown, {refund_minor: 101}),
    ]};
  const rows = [
    allocation(split, 0, buyer, {property_emirate: 'dubai', audience_origin: 'GB'}),
    allocation(split, 1, owner, {property_emirate: 'dubai', audience_origin: 'DE'}),
    allocation(sameTuple, 0, buyer, {property_emirate: 'dubai', audience_origin: 'GB'}),
    allocation(differentAudience, 0, buyer, {property_emirate: 'dubai', audience_origin: 'DE'}),
    allocation(outsideUae, 0, buyer, {property_emirate: 'outside_uae', audience_origin: 'GB'}),
    allocation(unknown, 0, buyer, {property_emirate: 'unknown', audience_origin: 'UNKNOWN'}),
    allocation(closeOnly, 0, buyer),
  ];
  return {input, rows};
}

function approved(input, rows, schema = v2) {
  const classification = {
    schema, verified_export: true, source_ref: 'fixture-only-classification', finance_source_ref: input.source_ref,
    finance_policy_approval_ref: policy.approval_ref, finance_input_sha256: segmentFinanceInputHash(input),
    from: input.from, to: input.to, reviewed_at_utc: '2026-12-02T12:00:00Z', valid_until_utc: '2026-12-04T20:00:00Z', rows,
  };
  const approvedPolicy = {...policy, segment_classification: {approved: true, approval_ref: 'fixture-only-approval',
    classification_sha256: segmentClassificationHash(classification)}};
  return {classification, approvedPolicy};
}

function run(input, rows, schema) {
  const {classification, approvedPolicy} = approved(input, rows, schema);
  return commercialReportBySegment(input, approvedPolicy, classification, {now_utc});
}

function geographyRow(segment, property_emirate, audience_origin, collected_net_revenue_minor, contribution_before_acquisition_minor) {
  return {segment, property_emirate, audience_origin, collected_net_revenue_minor, contribution_before_acquisition_minor};
}

const expectedRows = [
  geographyRow(owner, 'dubai', 'DE', 3600, 2400),
  geographyRow(buyer, 'dubai', 'DE', 700, 600),
  geographyRow(buyer, 'dubai', 'GB', 6399, 4399),
  geographyRow(buyer, 'outside_uae', 'GB', 500, 400),
  geographyRow(buyer, 'unknown', 'UNKNOWN', -101, -101),
];
const expectedTotals = {collected_net_revenue_minor: 11098, contribution_before_acquisition_minor: 7698};

function assertGeography(result) {
  const geography = result.segment_report.collected_contribution_geography;
  assert.equal(geography.status, 'CALCULATED_OFFLINE_REVIEWED_CLASSIFICATION');
  assert.deepEqual(geography.totals, expectedTotals);
  const key = row => JSON.stringify([row.segment, row.property_emirate, row.audience_origin]);
  assert.deepEqual(geography.rows.toSorted((left, right) => key(left).localeCompare(key(right))), expectedRows);
  assert.equal(result.totals.collected_net_revenue_minor, expectedTotals.collected_net_revenue_minor);
  assert.equal(result.totals.contribution_before_acquisition_minor, expectedTotals.contribution_before_acquisition_minor);
}

test('groups by all three keys and preserves weighted rounding, negative refunds and explicit unknowns', () => {
  const {input, rows} = fixture();
  const result = run(input, rows.toReversed());
  assertGeography(result);
  const raw = JSON.stringify(result.segment_report.collected_contribution_geography);
  for (const row of rows) {
    assert.ok(!raw.includes(row.entity.transaction_ref));
    assert.ok(!raw.includes(row.evidence_ref));
  }
  for (const row of input.collections) assert.ok(!raw.includes(row.record_id));
});

test('v1 keeps its existing shape and base segment economics', () => {
  const {input, rows} = fixture();
  const legacy = run(input, rows.map(({property_emirate, audience_origin, ...row}) => row), v1);
  const current = run(input, rows);
  assert.ok(!Object.hasOwn(legacy.segment_report, 'collected_contribution_geography'));
  assert.deepEqual(current.segment_report.segments, legacy.segment_report.segments);
  assert.deepEqual(current.totals, legacy.totals);
});

test('invalid or incomplete collection geography holds only the geography section', async t => {
  const {input, rows} = fixture();
  const valid = run(input, rows);
  const {property_emirate, audience_origin, ...bare} = rows[0];
  const cases = {
    'missing property emirate': {...bare, audience_origin},
    'missing audience origin': {...bare, property_emirate},
    'noncanonical emirate': {...rows[0], property_emirate: 'Abu Dhabi'},
    'different properties on splits of one transaction': {...rows[0], property_emirate: 'abu_dhabi'},
    'country alias': {...rows[0], audience_origin: 'UK'},
    'unknown code reserved for uncertainty': {...rows[0], audience_origin: 'ZZ'},
    'noncanonical country case': {...rows[0], audience_origin: 'gb'},
  };
  for (const [name, first] of Object.entries(cases)) {
    await t.test(name, () => {
      const result = run(input, [first, ...rows.slice(1)]);
      assert.equal(result.segment_report.collected_contribution_geography.status, 'HELD');
      assert.equal(result.segment_report.collected_contribution_geography.rows, null);
      assert.deepEqual(result.segment_report.segments, valid.segment_report.segments);
      assert.deepEqual(result.totals, valid.totals);
    });
  }
});

function monthlyFixture() {
  const {input, rows} = fixture();
  const postingCrosswalk = {
    schema: 'bsre-finance-posting-crosswalk-v1', finance_input_sha256: segmentFinanceInputHash(input),
    entries: input.collections.map(({record_id}) => ({record_id, posting_ref: `fixture-only-posting-${record_id}`})),
  };
  const approvedPostingCrosswalkHash = collectionPostingCrosswalkHash(postingCrosswalk);
  const canonical = reconcileFixture(input, postingCrosswalk).input;
  const {approvedPolicy, classification} = approved(canonical, rows);
  const evidenceBytes = json(canonical.collections.map((row, index) => ({
    posting_ref: row.record_id, posting_sha256: segmentFinanceInputHash(row), transaction_ref: row.transaction_ref,
    kind: row.gross_commission_minor ? 'SETTLED_COMMISSION_RECEIPT' : 'POSTED_REFUND_OR_COST_ADJUSTMENT',
    evidence_ref: `fixture-only-settlement-evidence-${index}`, evidence_at_utc: '2026-11-02T08:00:00Z',
    settled_gross_commission_minor: row.gross_commission_minor,
  })));
  const reviewBytes = json({
    schema: 'bsre-monthly-finance-settlement-review-v1', approval_ref: 'fixture-only-settlement-approval',
    source_ref: 'fixture-only-settlement-source', complete: true, coverage_from_utc: from, coverage_to_utc: to,
    evidence_as_of_utc: '2026-12-01T20:00:00Z', reviewed_at_utc: '2026-12-02T12:00:00Z',
    valid_until_utc: '2026-12-04T20:00:00Z', evidence_sha256: sha256(evidenceBytes),
  });
  return {input, approvedPolicy, options: {now_utc, postingCrosswalk, approvedPostingCrosswalkHash, classification},
    settlement: {reviewBytes, evidenceBytes, approvedReviewSha256: sha256(reviewBytes)}};
}

test('monthly contribution requires independent settlement proof before presenting cash totals', async () => {
  const {input, approvedPolicy, options, settlement} = monthlyFixture();
  const missing = await monthlyCommercialContribution(input, approvedPolicy, options);
  assert.equal(missing.status, 'BLOCKED');
  assert.equal(missing.totals?.collected_net_revenue_minor, undefined);
  const altered = {...settlement, evidenceBytes: Buffer.concat([settlement.evidenceBytes, Buffer.from(' ')])};
  const invalid = await monthlyCommercialContribution(input, approvedPolicy, {...options, settlement: altered});
  assert.equal(invalid.status, 'BLOCKED');
  assert.equal(invalid.totals?.collected_net_revenue_minor, undefined);

  const result = await monthlyCommercialContribution(input, approvedPolicy, {...options, settlement});
  assertGeography(result);
  assert.equal(result.totals.transactions_closed_in_window, null);
  assert.equal(result.transaction_close.status, 'HOLD');
  for (const row of result.campaigns) assert.equal(row.allocated_transaction_weight_in_window_ppm, null);
  for (const row of result.segment_report.segments) {
    assert.equal(row.allocated_transaction_weight_in_window_ppm, null);
    for (const source of [...Object.values(row.by_source_class), ...row.by_attribution_source]) {
      assert.equal(source.allocated_transaction_weight_in_window_ppm, null);
    }
  }
  const closingLedger = closingLedgerFixture(input, {
    asOf: '2026-12-01T20:00:00Z', reviewedAt: '2026-12-02T12:00:00Z', expires: '2026-12-04T20:00:00Z',
  });
  const supported = await monthlyCommercialContribution(input, approvedPolicy, {...options, settlement, closingLedger});
  assert.equal(supported.transaction_close.status, 'MATCHED_REVIEWED_CLOSINGS');
  assert.equal(supported.totals.transactions_closed_in_window, 6);
  assert.equal(supported.campaigns.find(row => row.campaign_key === 'BSRE-C0001').allocated_transaction_weight_in_window_ppm,
    600000);
  assert.deepEqual(supported.segment_report.collected_contribution_geography, result.segment_report.collected_contribution_geography);
});
