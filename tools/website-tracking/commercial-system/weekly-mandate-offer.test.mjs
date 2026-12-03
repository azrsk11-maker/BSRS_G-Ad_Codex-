/** All review references, amounts and outcomes in these tests are synthetic. */
import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import test from 'node:test';
import {commercialReport} from './report.mjs';
import {withWeeklyMandateOfferReport} from './weekly-mandate-offer.mjs';

const from = '2026-11-22T20:00:00Z';
const to = '2026-11-29T20:00:00Z';
const now = '2026-11-30T12:00:00Z';
const missing = {signed_mandates_in_window: null, submitted_offers_in_window: null};
const zero = {signed_mandates_in_window: 0, submitted_offers_in_window: 0};
const sha = bytes => createHash('sha256').update(bytes).digest('hex');
const json = value => Buffer.from(JSON.stringify(value), 'utf8');
const source = {verified: true, source_ref: 'SYNTHETIC-FINANCE-EXPORT'};
const policy = {
  approved: true, approval_ref: 'SYNTHETIC-FINANCE-DECISION', currency: 'AED', timezone: 'Asia/Dubai',
  commission_basis: 'gross_cash_including_vat', refunds_basis: 'net_of_vat',
  cost_basis: 'separate_not_already_netted', media_basis: 'actual_ads_cost_excluding_vat',
  allocation_model: 'explicit_transaction_weights_ppm',
};

function baseReport() {
  return commercialReport({
    source_ref: source.source_ref,
    verified_export: true,
    from: '2026-11-23T00:00:00+04:00',
    to: '2026-11-30T00:00:00+04:00',
    complete: {spend: true, transactions: true, collections: true, qualifications: true, opportunities: true},
    spend: [{...source, campaign_key: 'BSRE-C0001', date: '2026-11-24', amount_minor: 1000}],
    transactions: [{
      ...source, transaction_ref: 'synthetic-close', closed_at: '2026-11-24T17:00:00Z',
      allocations: [{campaign_key: 'BSRE-C0001', weight_ppm: 1_000_000}],
    }],
    collections: [{
      ...source, record_id: 'synthetic-cash', transaction_ref: 'synthetic-close',
      collected_at: '2026-11-25T17:00:00Z', gross_commission_minor: 6000, vat_minor: 1000,
      refund_minor: 0, pass_through_minor: 0, agent_payout_minor: 1000, referral_payout_minor: 0,
      direct_cost_minor: 0, nonmedia_acquisition_minor: 0,
    }],
    qualifications: [],
    opportunities: [],
  }, policy);
}

function row(n, stage = 'mandate_signed', fields = {}) {
  return {
    outcome_id: `00000000-0000-4000-8000-${String(n).padStart(12, '0')}`,
    stage, source_kind: 'authorized_ledger', source_evidence_ref: `synthetic-event-${n}`,
    occurred_at_utc: '2026-11-24T15:30:00Z', recorded_at_utc: '2026-11-24T16:30:00Z',
    is_test: false, adjusts_outcome_id: null, ...fields,
  };
}

function input(rows, reviewOverrides = {}, options = {}) {
  const ledgerBytes = json(rows);
  const reviewBytes = json({
    schema: 'bsre-weekly-mandate-offer-review-v1', scope: 'business', complete: true,
    source_ref: 'SYNTHETIC-SOURCE', approval_ref: 'SYNTHETIC-OWNER-REVIEW',
    ledger_sha256: sha(ledgerBytes), coverage_from_utc: from, coverage_to_utc: to,
    evidence_as_of_utc: '2026-11-30T11:00:00Z', reviewed_at_utc: '2026-11-30T11:30:00Z',
    valid_until_utc: '2026-12-01T12:00:00Z', ...reviewOverrides,
  });
  return {ledgerBytes, reviewBytes, approvedReviewSha256: sha(reviewBytes), now_utc: now, ...options};
}

function calculate(options, base = baseReport()) {
  return withWeeklyMandateOfferReport(base, options).weekly_mandates_and_offers;
}

function held(result, reason) {
  assert.equal(result.status, 'UNKNOWN');
  assert.equal(result.hold, reason);
  assert.deepEqual(result.metrics, missing);
  assert.equal(result.evidence, null);
}

test('a pinned mandate extract with duplicate stage keys leaves both counts unknown', () => {
  const options = input([row(1)]);
  options.ledgerBytes = Buffer.from(options.ledgerBytes.toString('utf8')
    .replace('"stage":"mandate_signed"', '"stage":"offer_submitted","stage":"mandate_signed"'));
  const review = JSON.parse(options.reviewBytes.toString('utf8'));
  options.reviewBytes = json({...review, ledger_sha256: sha(options.ledgerBytes)});
  options.approvedReviewSha256 = sha(options.reviewBytes);
  held(calculate(options), 'MANDATE_OFFER_EXTRACT_INVALID');
});

test('counts each genuine-shaped event once by occurrence in the Dubai week while preserving Finance', () => {
  const mandate = row(1, 'mandate_signed', {occurred_at_utc: from});
  const repeated = Object.fromEntries(Object.entries(mandate).reverse());
  const offer = row(2, 'offer_submitted', {
    occurred_at_utc: '2026-11-29T19:59:59.999999Z', recorded_at_utc: '2026-11-30T09:00:00Z',
  });
  const rows = [
    mandate, repeated, offer, row(3, 'mandate_signed', {is_test: true}),
    row(4, 'offer_submitted', {occurred_at_utc: to, recorded_at_utc: to}),
    row(5, 'mandate_signed', {occurred_at_utc: '2026-11-22T19:59:59.999999Z'}),
  ];
  const base = baseReport();
  assert.equal(base.totals.transactions_closed_in_window, 1);
  assert.equal(base.totals.transactions_with_cash_receipts_in_window, 1);
  assert.equal(base.totals.collected_net_revenue_minor, 5000);

  const {weekly_mandates_and_offers: result, ...retained} = withWeeklyMandateOfferReport(base, input(rows));
  assert.deepEqual(retained, base);
  assert.equal(result.status, 'CALCULATED_OFFLINE_REVIEWED_EXTRACT');
  assert.deepEqual(result.metrics, {signed_mandates_in_window: 1, submitted_offers_in_window: 1});
  assert.equal(result.evidence.source_truth_independently_verified, false);
  assert.equal(result.currency, null);
  assert.equal(result.denominator, null);
  assert.doesNotMatch(JSON.stringify(result), /synthetic-event-|00000000-0000/);
});

test('complete reviewed empty and TEST-only extracts may establish zero', () => {
  for (const rows of [[], [row(1, 'offer_submitted', {is_test: true})]]) {
    assert.deepEqual(calculate(input(rows)).metrics, zero);
  }
});

test('fixture scope keeps business numerators null even when it has an approval digest', () => {
  const result = calculate(input([row(1), row(2, 'offer_submitted')], {scope: 'fixture'}));
  assert.equal(result.status, 'SYNTHETIC_FIXTURE_ONLY');
  assert.deepEqual(result.metrics, missing);
  assert.deepEqual(result.fixture_counts, {signed_mandates_in_window: 1, submitted_offers_in_window: 1});
});

test('business review bytes require a separately supplied exact owner digest', () => {
  const options = input([row(1)]);
  held(calculate({...options, approvedReviewSha256: undefined}), 'MANDATE_OFFER_OWNER_APPROVAL_REQUIRED');
  const changed = json({...JSON.parse(options.reviewBytes), approval_ref: 'DIFFERENT-APPROVAL'});
  held(calculate({...options, reviewBytes: changed}), 'MANDATE_OFFER_OWNER_APPROVAL_REQUIRED');
  const fixture = input([row(1)], {scope: 'fixture'});
  const relabelled = json({...JSON.parse(fixture.reviewBytes), scope: 'business'});
  held(calculate({...fixture, reviewBytes: relabelled}), 'MANDATE_OFFER_OWNER_APPROVAL_REQUIRED');
});

test('blocked Finance returns unknown without evaluating evidence and missing input does not mean zero', () => {
  const unvisited = new Proxy({}, {get() { throw new Error('evidence should not be accessed'); }});
  const base = {status: 'BLOCKED', metrics: null};
  held(calculate(unvisited, base), 'COMMERCIAL_WINDOW_UNAVAILABLE');
  held(calculate(undefined), 'MANDATE_OFFER_COVERAGE_UNAVAILABLE');
});

test('a changed or oversized ledger stays held', () => {
  const options = input([row(1)]);
  held(calculate({...options, ledgerBytes: json([row(2)])}), 'MANDATE_OFFER_LEDGER_HASH_MISMATCH');
  held(calculate({...options, ledgerBytes: Buffer.alloc(8 * 1024 * 1024 + 1)}),
    'MANDATE_OFFER_LEDGER_BYTES_REQUIRED');
  held(calculate(input(new Array(10001).fill(null))), 'MANDATE_OFFER_LEDGER_ROWS_INVALID');
});

test('exact, complete Dubai week and a fresh post-window source are required', () => {
  held(calculate(input([], {coverage_from_utc: '2026-11-23T20:00:00Z'})),
    'MANDATE_OFFER_WEEK_COVERAGE_REQUIRED');
  const base = baseReport();
  base.window = {...base.window, from: '2026-11-23T99:00:00+04:00'};
  held(calculate(input([]), base), 'MANDATE_OFFER_TIMESTAMP_INVALID');
  for (const change of [
    {complete: false}, {evidence_as_of_utc: '2026-11-29T19:59:59.999999Z'},
    {reviewed_at_utc: '2026-11-30T12:00:00.000001Z'}, {valid_until_utc: now},
  ]) {
    held(calculate(input([], change)), 'MANDATE_OFFER_COVERAGE_INCOMPLETE_OR_STALE');
  }
});

test('outcome ID conflicts and occurrence aliases both hold the report', () => {
  held(calculate(input([row(1), row(1, 'offer_submitted')])), 'MANDATE_OFFER_OUTCOME_ID_CONFLICT');
  held(calculate(input([row(1), row(2, 'mandate_signed', {source_evidence_ref: 'synthetic-event-1'})])),
    'MANDATE_OFFER_EVIDENCE_REFERENCE_REUSED');
});

test('EOI, SPA, booking and non-ledger evidence cannot substitute for the two confirmed stages', () => {
  for (const unsupported of ['eoi_submitted', 'spa_signed', 'viewing_booked', 'lead_created']) {
    held(calculate(input([row(1, unsupported)])), 'MANDATE_OFFER_STAGE_OR_SOURCE_INVALID');
  }
  held(calculate(input([row(1, 'offer_submitted', {source_kind: 'web_intake'})])),
    'MANDATE_OFFER_STAGE_OR_SOURCE_INVALID');
});

test('unresolved adjustments and inconsistent occurrence/recording clocks hold', () => {
  held(calculate(input([row(1), row(2, 'offer_submitted', {adjusts_outcome_id: row(1).outcome_id})])),
    'MANDATE_OFFER_ADJUSTMENT_REVIEW_REQUIRED');
  for (const recorded_at_utc of ['2026-11-24T15:29:59.999999Z', '2026-11-30T11:00:00.000001Z']) {
    held(calculate(input([row(1, 'offer_submitted', {recorded_at_utc})])), 'MANDATE_OFFER_OUTCOME_CLOCK_CONFLICT');
  }
});

test('calendar-normalized timestamps, unknown fields and malformed data are held', () => {
  held(calculate(input([row(1, 'offer_submitted', {occurred_at_utc: '2026-02-30T15:30:00Z'})])),
    'MANDATE_OFFER_TIMESTAMP_INVALID');
  held(calculate(input([row(1, 'offer_submitted', {unreviewed_field: 'SYNTHETIC'})])),
    'MANDATE_OFFER_OUTCOME_FIELDS_INVALID');
  held(calculate({...input([]), reviewBytes: Buffer.from([255])}), 'MANDATE_OFFER_EXTRACT_INVALID');
});
