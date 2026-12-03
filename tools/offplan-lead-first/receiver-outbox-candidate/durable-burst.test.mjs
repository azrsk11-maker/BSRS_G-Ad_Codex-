import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {test} from 'node:test';
import {lab} from '../../staging-lab/receiver-lab.mjs';
import {deriveDurableBurstReceiver} from './durable-burst.mjs';
import {ACTIVE_MAIL_RESERVATION_KEY} from './durable-reservation.mjs';

const versionTwo = readFileSync(new URL('../../staging-lab/fixtures/receiver-v2/Code.gs', import.meta.url));
const candidate = deriveDurableBurstReceiver(versionTwo);
const statusColumn = 6;
const attemptsColumn = 7;

function timedReceiver() {
  const receiver = lab(candidate);
  const {context, properties} = receiver;
  let clock = Date.now();
  context.Date = class extends Date {
    constructor(...args) { super(...(args.length ? args : [clock])); }
    static now() { return clock; }
  };
  const scriptProperties = context.PropertiesService.getScriptProperties();
  context.PropertiesService.getScriptProperties = () => ({
    ...scriptProperties,
    getProperty: key => properties[key] ?? null,
    setProperty: (key, value) => { properties[key] = String(value); },
    deleteProperty: key => { delete properties[key]; },
  });
  return Object.assign(receiver, {
    advance: milliseconds => { clock += milliseconds; },
    marker: () => properties[ACTIVE_MAIL_RESERVATION_KEY] ?? null,
    postAtClock: payload => receiver.post(payload, {timestamp: String(clock)}),
    run: () => ({...context.processLeadOutbox()}),
  });
}

function seed(receiver, count) {
  return Array.from({length: count}, () => {
    const receipt = receiver.postAtClock(receiver.payload());
    assert.equal(receipt.accepted, true);
    return receipt;
  });
}

function assertMailMatches(receiver, receipts) {
  assert.deepEqual(receiver.mail.map(message => message.subject.split(' | ').at(-1)),
    receipts.map(receipt => receipt.lead_id));
  assert.deepEqual(receiver.mail.map(message => message.body.split('\n')[1]),
    receipts.map(receipt => `Event ID: ${receipt.event_id}`));
}

function assertStates(receiver, ...expected) {
  assert.deepEqual(receiver.rows.slice(1).map(row => [row[statusColumn], row[attemptsColumn]]), expected);
}

const sent = ['SENT', 1];
const queued = ['QUEUED', 0];

test('one burst sends nine paired notifications and the next run sends the remaining receipt once', () => {
  const receiver = timedReceiver();
  const receipts = seed(receiver, 10);

  assert.deepEqual(receiver.run(), {sent: 9});
  assertStates(receiver, ...Array(9).fill(sent), queued);
  assertMailMatches(receiver, receipts.slice(0, 9));
  assert.equal(receiver.marker(), null);

  assert.deepEqual(receiver.run(), {sent: 1});
  assert.deepEqual(receiver.run(), {sent: 0});
  assertStates(receiver, ...Array(10).fill(sent));
  assertMailMatches(receiver, receipts);
  assert.equal(receiver.marker(), null);
});

test('the deadline allows work just before 60 seconds and preserves its completion at the cutoff', () => {
  const receiver = timedReceiver();
  const receipts = seed(receiver, 3);
  const send = receiver.context.MailApp.sendEmail;
  receiver.context.MailApp.sendEmail = message => {
    send(message);
    if (receiver.mail.length === 1) receiver.advance(59999);
    if (receiver.mail.length === 2) receiver.advance(1);
  };

  assert.deepEqual(receiver.run(), {sent: 2});
  assertStates(receiver, sent, sent, queued);
  assertMailMatches(receiver, receipts.slice(0, 2));
  assert.equal(receiver.marker(), null);

  assert.deepEqual(receiver.run(), {sent: 1});
  assertStates(receiver, sent, sent, sent);
  assertMailMatches(receiver, receipts);
});

test('a row lookup that reaches 60 seconds leaves the row queued for the next run', () => {
  const receiver = timedReceiver();
  const receipts = seed(receiver, 1);
  const locate = receiver.context.locateMailRow_;
  receiver.context.locateMailRow_ = (...args) => {
    const found = locate(...args);
    receiver.advance(60000);
    return found;
  };

  assert.deepEqual(receiver.run(), {sent: 0});
  assertStates(receiver, queued);
  assertMailMatches(receiver, []);
  assert.equal(receiver.marker(), null);

  receiver.context.locateMailRow_ = locate;
  assert.deepEqual(receiver.run(), {sent: 1});
  assertStates(receiver, sent);
  assertMailMatches(receiver, receipts);
});

test('an ambiguous ninth send keeps both waiting and newly accepted receipts queued until reconciliation', () => {
  const receiver = timedReceiver();
  const receipts = seed(receiver, 10);
  const send = receiver.context.MailApp.sendEmail;
  receiver.context.MailApp.sendEmail = message => {
    send(message);
    if (receiver.mail.length === 9) throw new Error('Synthetic ambiguous send');
  };

  assert.deepEqual(receiver.run(), {sent: 8, reconciliation_required: true});
  const marker = receiver.marker();
  assert.ok(marker);
  receipts.push(...seed(receiver, 1));
  assert.deepEqual(receiver.run(), {busy: true});
  assert.equal(receiver.marker(), marker);
  const ambiguous = ['AMBIGUOUS', 1];
  assertStates(receiver, ...Array(8).fill(sent), ambiguous, queued, queued);
  assertMailMatches(receiver, receipts.slice(0, 9));

  receiver.advance(15 * 60 * 1000 + 1);
  assert.deepEqual(receiver.run(), {sent: 0, reconciliation_required: true});
  assert.equal(receiver.marker(), marker);
  assertStates(receiver, ...Array(8).fill(sent), ambiguous, queued, queued);
  assertMailMatches(receiver, receipts.slice(0, 9));

  receiver.context.reconcileLeadEmail(receipts[8].lead_id, 'confirmed_sent');
  assert.equal(receiver.marker(), null);
  assert.deepEqual(receiver.run(), {sent: 2});
  assertStates(receiver, ...Array(11).fill(sent));
  assertMailMatches(receiver, receipts);
});
