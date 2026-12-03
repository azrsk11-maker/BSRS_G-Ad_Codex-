'use strict';

const assert = require('node:assert/strict');
const {createHash} = require('node:crypto');
const {readFileSync} = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const {reviewPublishedPlan, readPinnedPlan} = require('./review-installment-schedule.cjs');

const fixture = path.join(__dirname, 'highbury-published-installments.json');
const bytes = readFileSync(fixture);
const plan = JSON.parse(bytes);
const sha = createHash('sha256').update(bytes).digest('hex');

test('the published Highbury rows reconcile to 100% and preserve their different clocks', () => {
  const result = readPinnedPlan(fixture, sha);
  assert.equal(result.principalBps, 10000);
  assert.equal(result.payments.length, 10);
  assert.equal(result.payments[0].cumulativeBps, 2000);
  assert.deepEqual(result.payments.slice(1, 3).map(row => row.trigger), [
    {kind: 'days_after_reservation', value: 60},
    {kind: 'days_after_reservation', value: 120},
  ]);
  assert.deepEqual(result.payments.slice(3, 9).map(row => row.trigger.value), [20, 30, 40, 50, 60, 70]);
  assert.deepEqual(result.payments.at(-1).trigger, {kind: 'project_completion'});
  assert.ok(result.payments.every(row => row.dueOn === null && row.amountMinor === null));
});

test('a mismatched source hash stops review', () => {
  assert.throws(() => readPinnedPlan(fixture, '0'.repeat(64)), /reviewed bytes/);
});

test('a missing or substituted installment fails the exact principal reconciliation', () => {
  assert.throws(() => reviewPublishedPlan({...plan, payments: plan.payments.slice(0, -1)}), /exactly 100%/);
  const payments = structuredClone(plan.payments);
  payments[0].principalBps = 0.2;
  assert.throws(() => reviewPublishedPlan({...plan, payments}), /exact positive share/);
});

test('handover or supplied dates cannot replace the documented project completion condition', () => {
  for (const trigger of [{kind: 'handover'}, {kind: 'project_completion', dueOn: '2027-01-01'},
    {kind: 'construction_percent_reached', value: 100}]) {
    const payments = [...plan.payments.slice(0, -1), {...plan.payments.at(-1), trigger}];
    assert.throws(() => reviewPublishedPlan({...plan, payments}), /Payment trigger/);
  }
});

test('unverified extra fields and invalid source dates cannot enter the review', () => {
  assert.throws(() => reviewPublishedPlan({...plan, price: '1000000'}), /published installment illustration/);
  const source = {...plan.source, issuedOn: '2026-02-30'};
  assert.throws(() => reviewPublishedPlan({...plan, source}), /readback date/);
});
