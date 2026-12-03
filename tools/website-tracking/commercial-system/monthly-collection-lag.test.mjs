/** Synthetic close, receipt and Finance review records only. */
import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import test from 'node:test';
import {financeFixture, reconcileFixture} from './collection-postings.fixture.mjs';
import {collectionPostingCrosswalkHash} from './collection-postings.mjs';
import {monthlyCollectionLag} from './monthly-collection-lag.mjs';
import {segmentFinanceInputHash} from './segments.mjs';

const november = {from: '2026-10-31T20:00:00Z', to: '2026-11-30T20:00:00Z'};
const june = {from: '2026-05-31T20:00:00Z', to: '2026-06-30T20:00:00Z'};
const asOf = '2026-12-16T00:00:00.000999Z';
const now = '2026-12-17T12:00:00Z';
const receipt = 'SETTLED_COMMISSION_RECEIPT';
const adjustment = 'POSTED_REFUND_OR_COST_ADJUSTMENT';
const emptyLag = {minimum: null, median: null, maximum: null};
const json = value => Buffer.from(JSON.stringify(value));
const sha256 = bytes => createHash('sha256').update(bytes).digest('hex');

const financeSeed = financeFixture('november');

function close(ref, closed_at) {
  return {...structuredClone(financeSeed.transactions[0]), transaction_ref: `synthetic-transaction-${ref}`, closed_at};
}

function posting(ref, transaction, collected_at, amount = 100000, refund = 0) {
  return {
    ...financeSeed.collections[0], record_id: `synthetic-export-${ref}`, transaction_ref: transaction.transaction_ref, collected_at,
    gross_commission_minor: amount, vat_minor: 0, refund_minor: refund, pass_through_minor: 0, agent_payout_minor: 0,
    referral_payout_minor: 0, direct_cost_minor: 0, nonmedia_acquisition_minor: 0,
  };
}

function evidenceLine(row) {
  const fraction = /\.\d+/.exec(row.collected_at)?.[0] ?? '';
  const utcSeconds = new Date(row.collected_at).toISOString().slice(0, 19);
  return {
    posting_ref: row.record_id,
    posting_sha256: segmentFinanceInputHash(row),
    transaction_ref: row.transaction_ref,
    kind: row.gross_commission_minor ? receipt : adjustment,
    evidence_ref: `fixture-only-settlement-${row.record_id}`,
    evidence_at_utc: `${utcSeconds}${fraction}Z`,
    settled_gross_commission_minor: row.gross_commission_minor,
  };
}

function prepared(month, transactions, collections, alias = {}) {
  const input = {...structuredClone(financeSeed), ...month, transactions, collections};
  const postingCrosswalk = {
    schema: 'bsre-finance-posting-crosswalk-v1', finance_input_sha256: segmentFinanceInputHash(input),
    entries: collections.map(({record_id}) => ({record_id, posting_ref: alias[record_id] ?? `synthetic-posting-${record_id}`})),
  };
  const approvedPostingCrosswalkHash = collectionPostingCrosswalkHash(postingCrosswalk);
  const canonical = reconcileFixture(input, postingCrosswalk).input.collections;
  const closeCohort = new Set(transactions.filter(row =>
    Date.parse(month.from) <= Date.parse(row.closed_at) && Date.parse(row.closed_at) < Date.parse(month.to),
  ).map(row => row.transaction_ref));
  const evidence = canonical.filter(row => closeCohort.has(row.transaction_ref)).map(evidenceLine);
  return {input, postingCrosswalk, approvedPostingCrosswalkHash, evidence};
}

function options(fixture, evidence = fixture.evidence, fields = {}) {
  const {input, postingCrosswalk, approvedPostingCrosswalkHash} = fixture;
  const evidenceBytes = json(evidence);
  const reviewBytes = json({
    schema: 'bsre-monthly-collection-lag-review-v1', approval_ref: 'fixture-only-finance-approval',
    source_ref: 'fixture-only-complete-cohort-history', complete_cohort_history: true,
    finance_input_sha256: segmentFinanceInputHash(input), posting_crosswalk_sha256: approvedPostingCrosswalkHash,
    evidence_sha256: sha256(evidenceBytes), coverage_from_utc: input.from, coverage_to_utc: input.to,
    evidence_as_of_utc: asOf, reviewed_at_utc: '2026-12-16T18:00:00Z', valid_until_utc: '2026-12-18T20:00:00Z', ...fields,
  });
  return {postingCrosswalk, approvedPostingCrosswalkHash, reviewBytes, approvedReviewSha256: sha256(reviewBytes), evidenceBytes, now_utc: now};
}

function novemberFixture() {
  const deposit = close('deposit', '2026-11-01T00:00:00+04:00');
  const instalments = close('instalments', '2026-11-22T11:00:00.000000+04:00');
  const afterMonth = close('last-in-month', '2026-11-30T23:59:59.999998+04:00');
  const refundOnly = close('refund-only', '2026-11-20T12:00:00+04:00');
  const transactions = [deposit, instalments, afterMonth, refundOnly,
    close('before-bound', '2026-10-31T23:59:59.999999+04:00'), close('upper-bound', november.to)];
  const first = posting('first-instalment', instalments, '2026-11-22T11:00:00.000001+04:00');
  const alias = {...first, record_id: 'synthetic-export-first-replay', source_ref: 'SYNTHETIC-REPRINT-EXPORT'};
  const collections = [
    posting('late-instalment', instalments, asOf), alias,
    posting('before-close-deposit', deposit, '2026-10-31T23:59:59.999999+04:00'),
    posting('after-month', afterMonth, '2026-12-01T00:00:00.000002+04:00'),
    posting('refund-without-receipt', refundOnly, '2026-11-21T12:00:00+04:00', 0, 2500), first,
  ];
  return prepared(november, transactions, collections, {[first.record_id]: 'synthetic-first', [alias.record_id]: 'synthetic-first'});
}

function assertHold(result) {
  assert.equal(result.status, 'HOLD');
  assert.equal(result.metrics, null);
}

test('uses the first settled receipt once per November close and keeps preclose receipts out of lag', () => {
  const fixture = novemberFixture();
  const result = monthlyCollectionLag(fixture.input, options(fixture, fixture.evidence.toReversed()));
  assert.equal(result.status, 'CALCULATED_OFFLINE_REVIEWED_COHORT');
  assert.deepEqual(result.metrics, {
    closed_transactions: 4, transactions_with_settled_receipt: 3, transactions_without_settled_receipt: 1,
    preclose_first_receipts: 1, on_or_after_close_first_receipts: 2,
    lag_microseconds: {minimum: '1', median: '2.5', maximum: '4'},
  });
  const raw = JSON.stringify(result);
  for (const row of fixture.evidence) {
    for (const key of ['evidence_ref', 'posting_ref', 'transaction_ref']) assert.ok(!raw.includes(row[key]));
  }
});

test('requires an actual Dubai calendar month and counts a simultaneous June receipt as zero lag', () => {
  const start = close('june-start', '2026-06-01T00:00:00+04:00');
  const end = close('june-upper', '2026-07-01T00:00:00+04:00');
  const collections = [posting('june-start', start, june.from)];
  const fixture = prepared(june, [start, end], collections);
  const result = monthlyCollectionLag(fixture.input, options(fixture));
  assert.equal(result.status, 'CALCULATED_OFFLINE_REVIEWED_COHORT');
  assert.deepEqual(result.metrics, {
    closed_transactions: 1, transactions_with_settled_receipt: 1, transactions_without_settled_receipt: 0,
    preclose_first_receipts: 0, on_or_after_close_first_receipts: 1,
    lag_microseconds: {minimum: '0', median: '0', maximum: '0'},
  });

  const shifted = prepared({from: '2026-06-01T20:00:00Z', to: '2026-07-01T20:00:00Z'}, [start, end], collections);
  assertHold(monthlyCollectionLag(shifted.input, options(shifted)));
});

test('a complete June history with only a reviewed adjustment reports zero settled receipts', () => {
  const closed = close('adjustment-only', '2026-06-15T12:00:00+04:00');
  const fixture = prepared(june, [closed], [posting('june-refund', closed, '2026-07-02T12:00:00+04:00', 0, 1000)]);
  const result = monthlyCollectionLag(fixture.input, options(fixture));
  assert.equal(result.status, 'CALCULATED_OFFLINE_REVIEWED_COHORT');
  assert.deepEqual(result.metrics, {
    closed_transactions: 1, transactions_with_settled_receipt: 0, transactions_without_settled_receipt: 1,
    preclose_first_receipts: 0, on_or_after_close_first_receipts: 0, lag_microseconds: emptyLag,
  });
});

test('holds stale, incomplete, unapproved or mismatched month and history bindings', async t => {
  const fixture = novemberFixture();
  const valid = options(fixture);
  const cases = {
    'missing independent approval': {...valid, approvedReviewSha256: undefined},
    'tampered review bytes': {...valid, reviewBytes: Buffer.concat([valid.reviewBytes, Buffer.from(' ')])},
    'tampered evidence bytes': {...valid, evidenceBytes: Buffer.concat([valid.evidenceBytes, Buffer.from(' ')])},
    'incomplete cohort history': options(fixture, undefined, {complete_cohort_history: false}),
    'wrong Finance input binding': options(fixture, undefined, {finance_input_sha256: 'a'.repeat(64)}),
    'wrong posting crosswalk binding': options(fixture, undefined, {posting_crosswalk_sha256: 'b'.repeat(64)}),
    'wrong cohort coverage': options(fixture, undefined, {coverage_to_utc: '2026-12-01T20:00:00Z'}),
    'stale approval': options(fixture, undefined, {valid_until_utc: now}),
    'future review': options(fixture, undefined, {reviewed_at_utc: '2026-12-18T12:00:00Z'}),
    'evidence as of before the cohort ends': options(fixture, undefined, {evidence_as_of_utc: '2026-11-30T19:59:59.999999Z'}),
    'posting after evidence as of by one microsecond': options(fixture, undefined, {evidence_as_of_utc: '2026-12-16T00:00:00.000998Z'}),
  };
  for (const [name, supplied] of Object.entries(cases)) {
    await t.test(name, () => assertHold(monthlyCollectionLag(fixture.input, supplied)));
  }
});

test('requires prior, post-month and adjustment lines to match the exact reviewed cohort history', async t => {
  const fixture = novemberFixture();
  const {evidence} = fixture;
  const [first, second, ...remaining] = evidence;
  const replaceFirst = fields => [{...first, ...fields}, second, ...remaining];
  const cases = {
    'missing preclose deposit': evidence.filter(row => !row.posting_ref.endsWith('before-close-deposit')),
    'missing first post-month receipt': evidence.filter(row => !row.posting_ref.endsWith('after-month')),
    'missing refund adjustment': evidence.filter(row => row.kind !== adjustment),
    'duplicate posting identity': [...evidence, {...first}],
    'reused evidence identity across postings': replaceFirst({evidence_ref: second.evidence_ref}),
    'wrong canonical row hash': replaceFirst({posting_sha256: 'c'.repeat(64)}),
    'wrong transaction': replaceFirst({transaction_ref: 'synthetic-transaction-upper-bound'}),
    'unknown payable evidence': replaceFirst({kind: 'PAYABLE_INVOICE'}),
    'future receipt timestamp': replaceFirst({evidence_at_utc: '2026-12-18T12:00:00Z'}),
  };
  for (const [name, rows] of Object.entries(cases)) {
    assert.notDeepEqual(rows, evidence, name);
    await t.test(name, () => assertHold(monthlyCollectionLag(fixture.input, options(fixture, rows))));
  }
});
