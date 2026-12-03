/** Exercise observed payback using fabricated Finance review and posting records. */
import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import test from 'node:test';
import {monthlyCohortPayback} from './monthly-cohort-payback.mjs';

const cohort = 'fixture-only-november-cohort';
const now = '2026-12-12T12:00:00Z';
const json = value => Buffer.from(JSON.stringify(value));
const sha256 = bytes => createHash('sha256').update(bytes).digest('hex');

function posting(ref, effective_date, kind, amount_minor) {
  return {posting_ref: `fixture-only-posting-${ref}`, cohort_ref: cohort, effective_date, kind, amount_minor};
}

const acquisition = [
  posting('media', '2026-11-01', 'MEDIA_OUTLAY', 10000),
  posting('nonmedia-fee', '2026-11-01', 'NONMEDIA_OUTLAY', 2000),
  posting('media-credit', '2026-11-01', 'MEDIA_CREDIT', 1000),
  posting('nonmedia-credit', '2026-11-08', 'NONMEDIA_CREDIT', 1000),
];
const contribution = [
  posting('original-contribution', '2026-11-04', 'SETTLED_CONTRIBUTION', 15000),
  posting('same-day-refund', '2026-11-04', 'SETTLED_CONTRIBUTION_ADJUSTMENT', -6000),
  posting('initial-breakeven', '2026-11-09', 'SETTLED_CONTRIBUTION', 1000),
  posting('reopening-refund', '2026-11-11', 'SETTLED_CONTRIBUTION_ADJUSTMENT', -3000),
  posting('later-recovery', '2026-12-05', 'SETTLED_CONTRIBUTION', 3200),
];

function options(acquisitionRows = acquisition, contributionRows = contribution, fields = {}) {
  const acquisitionBytes = json(acquisitionRows);
  const contributionBytes = json(contributionRows);
  const reviewBytes = json({
    schema: 'bsre-monthly-cohort-payback-review-v1', approval_ref: 'fixture-only-approval',
    finance_policy_approval_ref: 'fixture-only-finance-policy', cohort_ref: cohort, cohort_month: '2026-11',
    coverage_from_dubai: '2026-11-01', coverage_through_dubai: '2026-12-10',
    complete_acquisition_costs: true, complete_collected_contribution: true,
    contribution_basis: 'settled_contribution_before_acquisition',
    acquisition_sha256: sha256(acquisitionBytes), contribution_sha256: sha256(contributionBytes),
    evidence_as_of_utc: '2026-12-10T20:00:00Z', reviewed_at_utc: '2026-12-11T18:00:00Z',
    valid_until_utc: '2026-12-13T20:00:00Z', ...fields,
  });
  return {reviewBytes, approvedReviewSha256: sha256(reviewBytes), acquisitionBytes, contributionBytes, now_utc: now};
}

function assertHold(result) {
  assert.equal(result.status, 'HOLD');
  assert.equal(result.metrics, null);
}

test('aggregates by day, deduplicates exact retries and starts a new coverage episode after a refund', () => {
  const input = options();
  const result = monthlyCohortPayback(input);
  assert.equal(result.status, 'CALCULATED_OFFLINE_REVIEWED_COHORT');
  assert.deepEqual(result.metrics, {
    media_outlay_minor: 9000,
    nonmedia_outlay_minor: 1000,
    net_acquisition_outlay_minor: 10000,
    settled_contribution_minor: 10200,
    balance_minor: 200,
    first_observed_breakeven_date: '2026-11-09',
    covered_since_date: '2026-12-05',
    days_from_first_outlay_to_coverage: 34,
    coverage_status: 'COVERED_AS_OF',
  });

  const replay = monthlyCohortPayback(options(
    [{...acquisition[0]}, ...acquisition.toReversed()], [{...contribution[0]}, ...contribution.toReversed()],
  ));
  assert.equal(replay.status, result.status);
  assert.deepEqual(replay.metrics, result.metrics);

  const raw = JSON.stringify(result);
  for (const row of [...acquisition, ...contribution]) assert.ok(!raw.includes(row.posting_ref));
});

test('a later refund can remove current coverage without erasing the first break-even date', () => {
  const result = monthlyCohortPayback(options(acquisition, contribution.slice(0, -1)));
  assert.equal(result.status, 'CALCULATED_OFFLINE_REVIEWED_COHORT');
  assert.deepEqual(result.metrics, {
    media_outlay_minor: 9000,
    nonmedia_outlay_minor: 1000,
    net_acquisition_outlay_minor: 10000,
    settled_contribution_minor: 7000,
    balance_minor: -3000,
    first_observed_breakeven_date: '2026-11-09',
    covered_since_date: null,
    days_from_first_outlay_to_coverage: null,
    coverage_status: 'NOT_COVERED_AS_OF',
  });
});

test('same-day credits can cancel all acquisition outlay without creating a payback date', () => {
  const outlays = [
    posting('zero-media', '2026-11-01', 'MEDIA_OUTLAY', 900),
    posting('zero-offset', '2026-11-01', 'MEDIA_CREDIT', 900),
  ];
  const settled = [posting('net-zero-contribution', '2026-11-01', 'SETTLED_CONTRIBUTION', 700)];
  const result = monthlyCohortPayback(options(outlays, settled));
  assert.equal(result.status, 'CALCULATED_OFFLINE_REVIEWED_COHORT');
  assert.deepEqual(result.metrics, {
    media_outlay_minor: 0, nonmedia_outlay_minor: 0, net_acquisition_outlay_minor: 0,
    settled_contribution_minor: 700, balance_minor: 700, first_observed_breakeven_date: null,
    covered_since_date: null, days_from_first_outlay_to_coverage: null, coverage_status: 'NO_NET_ACQUISITION_OUTLAY',
  });
});

test('days to coverage start when cumulative net outlay first becomes positive', () => {
  const outlays = [
    posting('cancelled-first-outlay', '2026-11-01', 'MEDIA_OUTLAY', 500),
    posting('cancelled-first-credit', '2026-11-01', 'MEDIA_CREDIT', 500),
    posting('positive-outlay', '2026-11-03', 'NONMEDIA_OUTLAY', 500),
  ];
  const settled = [posting('first-coverage', '2026-11-05', 'SETTLED_CONTRIBUTION', 500)];
  const result = monthlyCohortPayback(options(outlays, settled));
  assert.equal(result.status, 'CALCULATED_OFFLINE_REVIEWED_COHORT');
  assert.equal(result.metrics.first_observed_breakeven_date, '2026-11-05');
  assert.equal(result.metrics.covered_since_date, '2026-11-05');
  assert.equal(result.metrics.days_from_first_outlay_to_coverage, 2);
});

test('holds missing or altered approval, incomplete inputs and dates inconsistent with a closed cohort', async t => {
  const valid = options();
  const cases = {
    'missing independent approval': {...valid, approvedReviewSha256: undefined},
    'altered review bytes': {...valid, reviewBytes: Buffer.concat([valid.reviewBytes, Buffer.from(' ')])},
    'altered acquisition bytes': {...valid, acquisitionBytes: Buffer.concat([valid.acquisitionBytes, Buffer.from(' ')])},
    'altered contribution bytes': {...valid, contributionBytes: Buffer.concat([valid.contributionBytes, Buffer.from(' ')])},
    'no scoped Finance policy approval': options(undefined, undefined, {finance_policy_approval_ref: null}),
    'incomplete acquisition history': options(undefined, undefined, {complete_acquisition_costs: false}),
    'incomplete contribution history': options(undefined, undefined, {complete_collected_contribution: false}),
    'projected contribution basis': options(undefined, undefined, {contribution_basis: 'EXPECTED_COMMISSION'}),
    'coverage starts after cohort start': options(undefined, undefined, {coverage_from_dubai: '2026-11-02'}),
    'coverage stops before the cohort closes': options(undefined, undefined, {coverage_through_dubai: '2026-11-29'}),
    'through date has not closed in Dubai': options(undefined, undefined, {evidence_as_of_utc: '2026-12-10T19:59:59.999999Z'}),
    'future review': options(undefined, undefined, {reviewed_at_utc: '2026-12-13T12:00:00Z'}),
    'stale review': options(undefined, undefined, {valid_until_utc: now}),
  };
  for (const [name, supplied] of Object.entries(cases)) {
    await t.test(name, () => assertHold(monthlyCohortPayback(supplied)));
  }
});

test('holds conflicting identities, invalid posting kinds and unreviewed row fields', async t => {
  const [first] = acquisition;
  const [settled] = contribution;
  const cases = {
    'conflicting acquisition replay': options([...acquisition, {...first, amount_minor: first.amount_minor + 1}]),
    'conflicting contribution replay': options(acquisition, [...contribution, {...settled, amount_minor: settled.amount_minor + 1}]),
    'posting reference reused across streams': options(acquisition, [...contribution, {...settled, posting_ref: first.posting_ref}]),
    'wrong cohort': options([{...first, cohort_ref: 'fixture-only-other-cohort'}], contribution),
    'credit exceeds the outlay in its category': options([...acquisition, posting('excess-credit', '2026-11-01', 'NONMEDIA_CREDIT', 4000)]),
    'credit before any matching outlay': options([posting('early', '2026-11-01', 'MEDIA_CREDIT', 200),
      posting('later', '2026-11-02', 'MEDIA_OUTLAY', 10000)], contribution),
    'negative acquisition amount': options([{...first, amount_minor: -1}], contribution),
    'zero contribution amount': options(acquisition, [{...settled, amount_minor: 0}]),
    'payable commission masquerading as contribution': options(acquisition, [{...settled, kind: 'PAYABLE_COMMISSION'}]),
    'future posting': options(acquisition, [{...settled, effective_date: '2026-12-11'}]),
    'before the approved range': options([{...first, effective_date: '2026-10-31'}], contribution),
    'extra personal field': options(acquisition, [{...settled, email: 'fixture-person@example.invalid'}]),
  };
  for (const [name, supplied] of Object.entries(cases)) {
    await t.test(name, () => {
      const result = monthlyCohortPayback(supplied);
      assertHold(result);
      assert.ok(!JSON.stringify(result).includes('fixture-person@example.invalid'));
    });
  }
});
