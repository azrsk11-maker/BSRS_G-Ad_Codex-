/** These joined reports use fabricated finance postings and outcome evidence. */
import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import test from 'node:test';
import {crosswalkFixture, financeFixture, policy, reconcileFixture} from './collection-postings.fixture.mjs';
import {collectionPostingCrosswalkHash} from './collection-postings.mjs';
import {commercialReport, commercialReportBySegment} from './report.mjs';
import {weeklyCommercialReport} from './weekly-report.mjs';

const from = '2026-10-31T20:00:00Z';
const to = '2026-11-07T20:00:00Z';
const now = '2026-11-10T20:00:00Z';
const sha256 = bytes => createHash('sha256').update(bytes).digest('hex');
const json = document => Buffer.from(JSON.stringify(document));
const id = n => '00000000-0000-4000-8000-' + String(n).padStart(12, '0');

function evidence(schema, rows, fixture, extra = {}) {
  const ledgerBytes = json(rows);
  const reviewBytes = json({
    schema, scope: fixture ? 'fixture' : 'business', source_ref: 'synthetic-ledger', approval_ref: 'synthetic-approval',
    ledger_sha256: sha256(ledgerBytes), coverage_from_utc: from, coverage_to_utc: to,
    evidence_as_of_utc: '2026-11-09T13:00:00Z', reviewed_at_utc: '2026-11-09T18:00:00Z',
    valid_until_utc: '2026-11-11T20:00:00Z', ...extra,
  });
  return {ledgerBytes, reviewBytes, approvedReviewSha256: sha256(reviewBytes)};
}

function prepared(fixture = false, mandateId = id(3)) {
  const input = {...financeFixture('november'), from, to};
  const postingCrosswalk = crosswalkFixture(input);
  const booking = {
    outcome_id: id(1), viewing_id: 'synthetic-appointment', canonical_lead_id: 'synthetic-lead',
    stage: 'viewing_booked', occurred_at_utc: from, recorded_at_utc: from,
    is_test: false, source_kind: 'booking_provider', source_evidence_reference: 'synthetic-booking',
    adjusts_outcome_id: null,
  };
  const attendance = {
    ...booking, outcome_id: id(2), stage: 'viewing_attended', occurred_at_utc: '2026-11-02T12:00:00Z',
    recorded_at_utc: '2026-11-02T13:00:00Z', source_kind: 'authorized_ledger',
    source_evidence_reference: 'synthetic-attendance',
  };
  const mandate = {
    outcome_id: mandateId, stage: 'mandate_signed', source_kind: 'authorized_ledger',
    source_evidence_ref: 'synthetic-mandate', occurred_at_utc: from, recorded_at_utc: from,
    is_test: false, adjusts_outcome_id: null,
  };
  return {input, options: {
    now_utc: now, postingCrosswalk, approvedPostingCrosswalkHash: collectionPostingCrosswalkHash(postingCrosswalk),
    viewings: evidence('bsre-weekly-viewing-review-v1', [booking, attendance], fixture),
    mandatesAndOffers: evidence('bsre-weekly-mandate-offer-review-v1',
      [mandate, {...mandate, outcome_id: id(4), stage: 'offer_submitted', source_evidence_ref: 'synthetic-offer',
        recorded_at_utc: '2026-11-09T12:00:00Z'}], fixture, {complete: true}),
  }};
}

test('uses canonical finance postings and joins all four reviewed outcome counts in one week', async () => {
  const {input, options} = prepared();
  const original = structuredClone(input);
  const reconciled = reconcileFixture(input);
  const base = commercialReport(reconciled.input, policy);
  const {collection_posting_counts, weekly_viewings, weekly_mandates_and_offers, ...joined} =
    await weeklyCommercialReport(input, policy, options);
  assert.deepEqual(joined, base);
  assert.equal(base.totals.collected_net_revenue_minor, 190000);
  assert.deepEqual(collection_posting_counts, reconciled.counts);
  assert.deepEqual(weekly_viewings.metrics, {viewings_booked_in_window: 1, viewings_attended_in_window: 1});
  assert.deepEqual(weekly_mandates_and_offers.metrics, {signed_mandates_in_window: 1, submitted_offers_in_window: 1});
  assert.deepEqual(input, original);
});

test('one immutable outcome ID in two approved projections holds both outcome sections', async () => {
  const {input, options} = prepared(false, id(1));
  const result = await weeklyCommercialReport(input, policy, options);
  assert.equal(result.totals.collected_net_revenue_minor, 190000);
  assert.deepEqual(result.collection_posting_counts, reconcileFixture(input).counts);
  for (const section of [result.weekly_viewings, result.weekly_mandates_and_offers]) {
    assert.equal(section.status, 'UNKNOWN');
    assert.equal(section.hold, 'WEEKLY_OUTCOME_ID_CONFLICT');
    assert.deepEqual(Object.values(section.metrics), [null, null]);
    assert.equal(section.evidence, null);
  }
  assert.equal(JSON.stringify(result).includes(id(1)), false);
});

test('a forged viewing approval or changed review holds only the viewing counts even with an overlapping ID', async () => {
  const {input, options} = prepared(false, id(1));
  options.viewings.reviewBytes = json({...JSON.parse(options.viewings.reviewBytes), approval_ref: 'changed-review'});
  const result = await weeklyCommercialReport(input, policy, options);
  assert.equal(result.weekly_viewings.status, 'UNKNOWN');
  assert.deepEqual(result.weekly_viewings.metrics,
    {viewings_booked_in_window: null, viewings_attended_in_window: null});
  assert.equal(result.weekly_mandates_and_offers.metrics.submitted_offers_in_window, 1);
  assert.equal(result.totals.collected_net_revenue_minor, 190000);
});

test('approved viewing evidence with an invalid appointment cannot affect valid mandate counts', async () => {
  const {input, options} = prepared(false, id(1));
  const [, attendance] = JSON.parse(options.viewings.ledgerBytes);
  options.viewings = evidence('bsre-weekly-viewing-review-v1', [{...attendance, outcome_id: id(1)}], false);
  const result = await weeklyCommercialReport(input, policy, options);
  assert.equal(result.weekly_viewings.hold, 'VIEWING_BOOKING_BEFORE_TERMINATION_REQUIRED');
  assert.deepEqual(result.weekly_mandates_and_offers.metrics, {signed_mandates_in_window: 1, submitted_offers_in_window: 1});
});

test('fixture or missing mandate evidence leaves independently validated business viewings available', async () => {
  const {input, options} = prepared(false, id(1));
  const fixtureMandates = prepared(true, id(1)).options.mandatesAndOffers;
  for (const [mandatesAndOffers, status] of [[fixtureMandates, 'SYNTHETIC_FIXTURE_ONLY'], [undefined, 'UNKNOWN']]) {
    const result = await weeklyCommercialReport(input, policy, {...options, mandatesAndOffers});
    assert.deepEqual(result.weekly_viewings.metrics, {viewings_booked_in_window: 1, viewings_attended_in_window: 1});
    assert.equal(result.weekly_mandates_and_offers.status, status);
    assert.deepEqual(result.weekly_mandates_and_offers.metrics,
      {signed_mandates_in_window: null, submitted_offers_in_window: null});
  }
});

test('later edits to the review pin, ledger buffer or clock cannot change the submitted week', async () => {
  const {input, options} = prepared();
  const actualViewingPin = options.viewings.approvedReviewSha256;
  options.viewings.approvedReviewSha256 = 'f'.repeat(64);
  const pending = weeklyCommercialReport(input, policy, options);
  options.viewings.approvedReviewSha256 = actualViewingPin;
  options.mandatesAndOffers.ledgerBytes.fill(0);
  options.now_utc = '2100-01-01T00:00:00Z';
  const result = await pending;
  assert.equal(result.weekly_viewings.status, 'UNKNOWN');
  assert.deepEqual(result.weekly_mandates_and_offers.metrics, {signed_mandates_in_window: 1, submitted_offers_in_window: 1});
});

test('fixture counts stay outside business outcome numerators', async () => {
  const {input, options} = prepared(true);
  delete options.viewings.approvedReviewSha256;
  delete options.mandatesAndOffers.approvedReviewSha256;
  const result = await weeklyCommercialReport(input, policy, options);
  for (const section of [result.weekly_viewings, result.weekly_mandates_and_offers]) {
    assert.equal(section.status, 'SYNTHETIC_FIXTURE_ONLY');
    assert.deepEqual(Object.values(section.metrics), [null, null]);
    assert.deepEqual(Object.values(section.fixture_counts), [1, 1]);
  }
});

test('missing posting approval keeps the base calculation and all dependent outcomes held', async () => {
  const {input, options} = prepared();
  options.approvedPostingCrosswalkHash = undefined;
  const result = await weeklyCommercialReport(input, policy, options);
  assert.deepEqual(result.blockers, ['WEEKLY_POSTING_RECONCILIATION_REQUIRED']);
  assert.equal(result.metrics, null);
  assert.equal(result.collection_posting_counts, null);
  assert.equal(result.weekly_viewings.status, 'UNKNOWN');
  assert.equal(result.weekly_mandates_and_offers.status, 'UNKNOWN');
});

test('partial, open and non-Dubai weeks hold before any history audit', async () => {
  const {input, options} = prepared();
  const rejected = [
    [{...input, to: '2026-11-06T20:00:00Z'}, options],
    [input, {...options, now_utc: '2026-11-07T19:59:59Z'}],
    [{...input, from: '2026-10-31T21:00:00Z', to: '2026-11-07T21:00:00Z'}, options],
  ];
  for (const [weeklyInput, weeklyOptions] of rejected) {
    const result = await weeklyCommercialReport(weeklyInput, policy, {...weeklyOptions, history: {}});
    assert.deepEqual(result.blockers, ['COMPLETE_DUBAI_WEEK_REQUIRED']);
  }
});

test('the finance history option preserves history audit exclusivity and segment handling', async () => {
  const {input, options} = prepared();
  const classification = {};
  const segmented = commercialReportBySegment(reconcileFixture(input).input, policy, classification, {now_utc: now});
  const result = await weeklyCommercialReport(input, policy, {...options, classification});
  assert.deepEqual(result.segment_report, segmented.segment_report);
  assert.equal(result.totals.collected_net_revenue_minor, segmented.totals.collected_net_revenue_minor);

  const rejected = await weeklyCommercialReport(input, policy, {...options, history: {}});
  assert.deepEqual(rejected.blockers, ['WEEKLY_FINANCE_INPUT_INVALID']);
  assert.equal(rejected.weekly_viewings.status, 'UNKNOWN');
});
