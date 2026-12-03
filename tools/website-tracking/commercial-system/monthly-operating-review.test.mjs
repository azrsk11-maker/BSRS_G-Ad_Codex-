/** Test evidence-bound operating proposals with fabricated monthly inputs only. */
import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import test from 'node:test';
import {monthlyOperatingReview} from './monthly-operating-review.mjs';
import {monthlyOwnerReport} from './monthly-owner-report.mjs';

const month = '2026-11';
const now_utc = '2026-12-05T12:00:00Z';
const releaseDigest = 'a'.repeat(64);
const marginalDigest = 'b'.repeat(64);
const json = value => Buffer.from(JSON.stringify(value));
const sha256 = bytes => createHash('sha256').update(bytes).digest('hex');

const envelope = {
  approved_monthly_media_minor: 10000,
  committed_monthly_media_minor: 5000,
  reserved_media_minor: 1000,
  available_cash_headroom_minor: 5000,
  spare_daily_enquiries: 6,
};
const decisions = [
  {issue_number: 3, disposition: 'OWNER_DECISION_REQUIRED', topic: 'FINANCE_POLICY'},
  {issue_number: 7, disposition: 'STAFF_ACTION', topic: 'STAFFING_CAPACITY'},
  {issue_number: 14, disposition: 'RESOLVED', topic: 'CAMPAIGN_RELEASE'},
  {issue_number: 22, disposition: 'OWNER_DECISION_REQUIRED', topic: 'ACQUISITION_ALLOCATION'},
];
const ownerRows = [{issue_number: 3, topic: 'FINANCE_POLICY'}, {issue_number: 22, topic: 'ACQUISITION_ALLOCATION'}];

function candidate(index, fields = {}) {
  return {
    campaign_key: `BSRE-C${String(index).padStart(4, '0')}`, cohort_stage: 'MATURE', incremental_media_minor: 1000,
    incremental_cash_exposure_minor: 1200, max_additional_daily_enquiries: 1, conservative_additional_qualified: 5,
    conservative_post_acquisition_contribution_minor: 900, overlap_group: `fixture-only-overlap-${index}`,
    release_evidence_sha256: releaseDigest, marginal_evidence_sha256: marginalDigest, release_gates_passed: true, ...fields,
  };
}

function packet(fields = {}) {
  const reviewBytes = json({
    schema: 'bsre-monthly-operating-review-v1', account_id: '573-038-4686', report_month: month, planning_month: '2026-12',
    approval_ref: 'fixture-only-operating-approval', observed_at_utc: '2026-12-01T12:00:00Z',
    reviewed_at_utc: '2026-12-03T12:00:00Z', valid_until_utc: '2026-12-07T12:00:00Z',
    envelope, candidates: [candidate(1)], decisions, ...fields,
  });
  return {reviewBytes, approvedReviewSha256: sha256(reviewBytes)};
}

function evaluate(review, context = {}) {
  return monthlyOperatingReview(review, {month, now_utc, contributionReady: true, ...context});
}

function assertSpendHeld(section) {
  assert.equal(section.status, 'HELD');
  assert.equal(section.rows, null);
  assert.equal(section.held_candidates, null);
  assert.equal(section.ads_changes_authorized, false);
}

test('uses approved order and applies media, cash and response capacity independently', () => {
  const first = candidate(1, {incremental_media_minor: 2000, incremental_cash_exposure_minor: 2500, max_additional_daily_enquiries: 3});
  const second = candidate(10, {incremental_media_minor: 2000, incremental_cash_exposure_minor: 2500, max_additional_daily_enquiries: 3,
    overlap_group: 'fixture-only-remaining-opportunity'});
  const result = evaluate(packet({candidates: [
    first,
    candidate(2, {overlap_group: first.overlap_group, conservative_post_acquisition_contribution_minor: 10000}),
    candidate(3, {incremental_cash_exposure_minor: 2600, overlap_group: second.overlap_group}),
    candidate(4, {incremental_media_minor: 2100, incremental_cash_exposure_minor: 2100}),
    candidate(5, {max_additional_daily_enquiries: 4}),
    candidate(6, {release_gates_passed: false, overlap_group: second.overlap_group}),
    candidate(7, {cohort_stage: 'LEARNING'}),
    candidate(8, {conservative_post_acquisition_contribution_minor: 0}),
    candidate(9, {conservative_additional_qualified: 0}),
    second,
  ]}));
  const proposals = result.marginal_spending_opportunities;
  assert.equal(proposals.status, 'REVIEWED_PROPOSALS_ONLY');
  assert.equal(proposals.ads_changes_authorized, false);
  assert.deepEqual(proposals.rows, ['BSRE-C0001', 'BSRE-C0010'].map(campaign_key => ({
    campaign_key, incremental_media_minor: 2000, incremental_cash_exposure_minor: 2500,
    max_additional_daily_enquiries: 3, conservative_additional_qualified: 5, conservative_post_acquisition_contribution_minor: 900,
  })));
  assert.deepEqual(proposals.held_candidates, [
    {campaign_key: 'BSRE-C0002', hold: 'OVERLAPPING_OPPORTUNITY'},
    {campaign_key: 'BSRE-C0003', hold: 'CASH_HEADROOM_EXCEEDED'},
    {campaign_key: 'BSRE-C0004', hold: 'MEDIA_HEADROOM_EXCEEDED'},
    {campaign_key: 'BSRE-C0005', hold: 'RESPONSE_CAPACITY_EXCEEDED'},
    {campaign_key: 'BSRE-C0006', hold: 'RELEASE_GATES_HELD'},
    {campaign_key: 'BSRE-C0007', hold: 'MATURE_COHORT_REQUIRED'},
    {campaign_key: 'BSRE-C0008', hold: 'POSITIVE_MARGINAL_CASE_REQUIRED'},
    {campaign_key: 'BSRE-C0009', hold: 'POSITIVE_MARGINAL_CASE_REQUIRED'},
  ]);
  assert.deepEqual(proposals.remaining_headroom, {media_minor: 0, cash_minor: 0, daily_enquiries: 0});
  const raw = JSON.stringify(proposals);
  assert.ok(!raw.includes('fixture-only-overlap'));
  assert.ok(!raw.includes(releaseDigest));
  assert.ok(!raw.includes(marginalDigest));
});

test('only reviewed owner decisions remain when the contribution evidence is unavailable', () => {
  const result = evaluate(packet(), {contributionReady: false});
  assertSpendHeld(result.marginal_spending_opportunities);
  assert.equal(result.owner_decisions.status, 'REVIEWED_OWNER_DECISIONS');
  assert.deepEqual(result.owner_decisions.rows, ownerRows);
});

test('a complete empty review has no proposals or owner decisions', () => {
  const result = evaluate(packet({candidates: [], decisions: []}));
  assert.equal(result.marginal_spending_opportunities.status, 'REVIEWED_PROPOSALS_ONLY');
  assert.deepEqual(result.marginal_spending_opportunities.rows, []);
  assert.deepEqual(result.marginal_spending_opportunities.held_candidates, []);
  assert.equal(result.marginal_spending_opportunities.ads_changes_authorized, false);
  assert.equal(result.owner_decisions.status, 'REVIEWED_OWNER_DECISIONS');
  assert.deepEqual(result.owner_decisions.rows, []);
});

test('unapproved, stale or wrong-scope reviews hold both sections', async t => {
  const valid = packet();
  const cases = {
    'no independently approved digest': {...valid, approvedReviewSha256: undefined},
    'changed review bytes': {...valid, reviewBytes: Buffer.concat([valid.reviewBytes, Buffer.from(' ')])},
    'wrong account': packet({account_id: '000-000-0000'}),
    'wrong report month': packet({report_month: '2026-10'}),
    'planning month is not later than the reporting month': packet({planning_month: '2026-11'}),
    'review before report month closes': packet({observed_at_utc: '2026-11-30T19:59:59.999999Z'}),
    'future review': packet({reviewed_at_utc: '2026-12-06T12:00:00Z'}),
    'stale review': packet({valid_until_utc: now_utc}),
  };
  for (const [name, evidence] of Object.entries(cases)) {
    await t.test(name, () => {
      const result = evaluate(evidence);
      assertSpendHeld(result.marginal_spending_opportunities);
      assert.equal(result.owner_decisions.status, 'HELD');
      assert.equal(result.owner_decisions.rows, null);
    });
  }
});

test('invalid envelopes and decision rows hold only their own sections', () => {
  for (const fields of [{available_cash_headroom_minor: Number.MAX_SAFE_INTEGER + 1}, {spare_daily_enquiries: -1}]) {
    const result = evaluate(packet({envelope: {...envelope, ...fields}}));
    assertSpendHeld(result.marginal_spending_opportunities);
    assert.equal(result.owner_decisions.status, 'REVIEWED_OWNER_DECISIONS');
    assert.deepEqual(result.owner_decisions.rows, ownerRows);
  }

  const result = evaluate(packet({decisions: [{...decisions[0], email: 'fixture-person@example.invalid'}]}));
  assert.equal(result.marginal_spending_opportunities.status, 'REVIEWED_PROPOSALS_ONLY');
  assert.equal(result.marginal_spending_opportunities.ads_changes_authorized, false);
  assert.equal(result.owner_decisions.status, 'HELD');
  assert.equal(result.owner_decisions.rows, null);
  assert.ok(!JSON.stringify(result).includes('fixture-person@example.invalid'));
});

test('the owner wrapper snapshots operating review bytes before awaiting Finance', async () => {
  const operatingReview = packet();
  const contribution = {input: {from: '2026-10-31T20:00:00Z', to: '2026-11-30T20:00:00Z'}, policy: {}, options: {}};
  const input = {month, now_utc, contribution, operatingReview};
  const pending = monthlyOwnerReport(input);
  operatingReview.reviewBytes.fill(0);
  operatingReview.approvedReviewSha256 = '0'.repeat(64);
  const first = await pending;
  assertSpendHeld(first.marginal_spending_opportunities);
  assert.equal(first.owner_decisions.status, 'REVIEWED_OWNER_DECISIONS');
  assert.deepEqual(first.owner_decisions.rows, ownerRows);

  const second = await monthlyOwnerReport(input);
  assert.equal(second.owner_decisions.status, 'HELD');
  assert.equal(second.owner_decisions.rows, null);
});
