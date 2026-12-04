import assert from 'node:assert/strict';
import {createHash, createHmac} from 'node:crypto';
import {readFileSync} from 'node:fs';
import {test} from 'node:test';
import {deriveJoinedDurableBurstReceiver} from '../../offplan-lead-first/receiver-outbox-candidate/durable-burst.mjs';
import {ACTIVE_MAIL_RESERVATION_KEY} from '../../offplan-lead-first/receiver-outbox-candidate/durable-reservation.mjs';
import {deriveReceiptReservationReceiver} from '../../staging-lab/derive-receiver-receipt-reservation.mjs';
import {deriveReceiverRetrySchedule} from '../../staging-lab/derive-receiver-retry-schedule.mjs';
import {lab} from '../../staging-lab/receiver-lab.mjs';
import {buildReceiptStatusCandidate} from './build-receipt-status-candidate.mjs';
import {buildReceiptStatusNarrowReadCandidate} from './build-receipt-status-narrow-read-candidate.mjs';

const versionTwo = readFileSync(new URL('../../staging-lab/fixtures/receiver-v2/Code.gs', import.meta.url));
const quarantine = buildReceiptStatusCandidate(versionTwo, {quarantineInvalidAttempts: true});
const combined = Buffer.from(buildReceiptStatusNarrowReadCandidate(quarantine));
const scheduleReceiver = deriveReceiverRetrySchedule(combined);
const candidate = deriveReceiptReservationReceiver(scheduleReceiver, versionTwo);
const bounded = deriveJoinedDurableBurstReceiver(candidate);
const unconfirmed = {status: 'UNCONFIRMED'};
const busy = {accepted: false, code: 'BUSY', retryable: true};
const uncertain = {accepted: false, code: 'ACCEPTANCE_UNCERTAIN_RETRY_SAME_ID', retryable: true};
const column = {event: 2, status: 6, attempts: 7, next: 8, error: 9, started: 25};

function trackedReceiver(source = candidate) {
  const receiver = lab(source);
  const {context, properties} = receiver;
  let clock = Date.now();
  let owner = null;
  context.Date = class extends Date {
    constructor(...args) { super(...(args.length ? args : [clock])); }
    static now() { return clock; }
  };
  context.LockService.getScriptLock = () => {
    const token = {};
    function acquire() {
      if (owner) return false;
      owner = token;
      return true;
    }
    return {
      tryLock: acquire,
      waitLock() {
        if (!acquire()) throw new Error('Synthetic ScriptLock timeout');
      },
      hasLock: () => owner === token,
      releaseLock() {
        assert.equal(owner, token);
        owner = null;
      },
    };
  };
  context.PropertiesService.getScriptProperties = () => ({
    getProperties: () => ({...properties}),
    getProperty: key => properties[key] ?? null,
    setProperty(key, value) {
      properties[key] = String(value);
      return this;
    },
    deleteProperty(key) {
      delete properties[key];
      return this;
    },
  });
  return Object.assign(receiver, {
    advance: milliseconds => { clock += milliseconds; },
    locked: () => owner !== null,
    marker: () => properties[ACTIVE_MAIL_RESERVATION_KEY] ?? null,
    postAtClock: payload => receiver.post(payload, {timestamp: String(clock)}),
    timestamp: () => String(clock),
  });
}

function seed(receiver) {
  const payload = receiver.payload();
  const receipt = receiver.postAtClock(payload);
  assert.equal(receipt.accepted, true);
  return {payload, receipt, row: receiver.rows.at(-1)};
}

function signedStatus(receiver, {payload}) {
  const purpose = 'bsre-receipt-status-v1';
  const timestamp = receiver.timestamp();
  const requestId = payload.request_id;
  const signature = createHmac('sha256', receiver.properties.HMAC_SECRET)
    .update(`${purpose}\n${timestamp}\n${requestId}`).digest('hex');
  return receiver.postWire(JSON.stringify({version: 1, purpose, request_id: requestId, timestamp, signature}));
}

function acceptedStatus({payload, receipt}) {
  return {status: 'ACCEPTED', request_id: payload.request_id, lead_id: receipt.lead_id, event_id: receipt.event_id};
}

function duringFirstSend(receiver, inspect) {
  const send = receiver.context.MailApp.sendEmail;
  receiver.context.MailApp.sendEmail = message => {
    send(message);
    if (receiver.mail.length === 1) inspect();
  };
}

test('the join accepts only the exact corrected schedule receiver and Version 2', () => {
  assert.equal(createHash('sha256').update(scheduleReceiver).digest('hex'),
    '583a8ca7992a86fe0db6cd8984d56765c447c2fe50d71402fec6201a13129244');
  assert.ok(Buffer.isBuffer(candidate));
  assert.notDeepEqual(candidate, scheduleReceiver);
  assert.deepEqual(deriveReceiptReservationReceiver(scheduleReceiver, versionTwo), candidate);
  assert.throws(() => deriveReceiptReservationReceiver(Buffer.concat([scheduleReceiver, Buffer.from('\n')]), versionTwo));
  assert.throws(() => deriveReceiptReservationReceiver(scheduleReceiver, Buffer.concat([versionTwo, Buffer.from('\n')])));
});

function replayContendedIntake(source) {
  const receiver = trackedReceiver(source);
  const first = seed(receiver);
  const arrival = receiver.payload();
  let during;
  duringFirstSend(receiver, () => {
    during = {
      marker: receiver.marker(),
      locked: receiver.locked(),
      competing: receiver.context.processLeadOutbox(),
      status: signedStatus(receiver, first),
      replay: receiver.post(first.payload),
      arrival: receiver.post(arrival),
    };
  });
  assert.equal(receiver.context.processLeadOutbox().sent, 1);
  assert.equal(receiver.locked(), false);
  assert.equal(receiver.marker(), null);
  assert.equal(receiver.mail.length, 1);
  assert.equal(first.row[column.status], 'SENT');
  assert.equal(during.competing.busy, true);
  assert.deepEqual(signedStatus(receiver, first), acceptedStatus(first));
  assert.deepEqual(receiver.post(first.payload), first.receipt);
  return {during, first, rows: receiver.rows.slice(1)};
}

test('the durable reservation allows signed intake, status and replay during a mock send', () => {
  const baseline = replayContendedIntake(scheduleReceiver);
  assert.equal(baseline.during.locked, true);
  assert.equal(baseline.during.marker, null);
  assert.deepEqual(baseline.during.status, unconfirmed);
  assert.deepEqual(baseline.during.replay, busy);
  assert.deepEqual(baseline.during.arrival, busy);
  assert.equal(baseline.rows.length, 1);

  const joined = replayContendedIntake(candidate);
  assert.equal(joined.during.locked, false);
  assert.ok(joined.during.marker);
  const reservation = JSON.parse(joined.during.marker);
  assert.equal(reservation.request_hash, createHash('sha256').update(joined.first.payload.request_id).digest('hex'));
  assert.equal(reservation.attempt, 1);
  assert.deepEqual(joined.during.status, acceptedStatus(joined.first));
  assert.deepEqual(joined.during.replay, joined.first.receipt);
  assert.equal(joined.during.arrival.accepted, true);
  assert.notEqual(joined.during.arrival.lead_id, joined.first.receipt.lead_id);
  assert.equal(joined.rows.length, 2);
  assert.equal(joined.rows[1][column.status], 'QUEUED');
});

for (const [name, alter, expectedIdentity, expectedCount] of [
  ['changed identity', (receiver, first, next) => { first.row[column.event] = next.receipt.event_id; }, false, 1],
  ['deleted row', receiver => { receiver.rows.splice(1, 1); }, false, 0],
  ['reset mail state', (receiver, first) => {
    first.row.splice(column.status, 3, 'QUEUED', 0, '');
    first.row[column.started] = '';
  }, true, 1],
]) {
  test(`a ${name} preserves the reservation and holds more sends`, () => {
    const receiver = trackedReceiver();
    const first = seed(receiver);
    const next = seed(receiver);
    let during;
    duringFirstSend(receiver, () => {
      alter(receiver, first, next);
      during = {
        marker: receiver.marker(),
        competing: receiver.context.processLeadOutbox(),
        status: signedStatus(receiver, first),
        replay: receiver.post(first.payload),
        unrelatedStatus: signedStatus(receiver, next),
      };
    });

    const result = receiver.context.processLeadOutbox();
    assert.equal(result.sent, 0);
    assert.equal(result.reconciliation_required, true);
    assert.equal(during.competing.busy, true);
    assert.deepEqual(during.status, expectedIdentity ? acceptedStatus(first) : unconfirmed);
    assert.deepEqual(during.replay, expectedIdentity ? first.receipt : uncertain);
    assert.deepEqual(during.unrelatedStatus, acceptedStatus(next));
    assert.ok(during.marker);
    assert.equal(receiver.marker(), during.marker);
    assert.equal(receiver.rows.filter(row => row[0] === first.payload.request_id).length, expectedCount);
    assert.equal(receiver.context.processLeadOutbox().busy, true);
    assert.equal(next.row[column.status], 'QUEUED');
    assert.equal(receiver.mail.length, 1);
  });
}

test('malformed schedules stay held after a due row and invalid or future attempts enter reconciliation', () => {
  const receiver = trackedReceiver();
  const due = new Date(Date.now() - 60000).toISOString();
  const future = new Date(Date.now() + 60000).toISOString();
  const scheduled = [due, 12345, true, 'invalid schedule', future, ''].map(next => {
    const entry = seed(receiver);
    entry.row.splice(column.status, 3, 'RETRY_WAIT', 2, next);
    return entry;
  });
  const sending = ['invalid start', future].map(started => {
    const entry = seed(receiver);
    entry.row.splice(column.status, 3, 'SENDING', 2, '');
    entry.row[column.started] = started;
    return entry;
  });

  assert.equal(receiver.context.processLeadOutbox().sent, 2);
  assert.deepEqual(scheduled.map(({row}) => row.slice(column.status, column.next + 1)), [
    ['SENT', 3, ''], ['RETRY_WAIT', 2, 12345], ['RETRY_WAIT', 2, true],
    ['RETRY_WAIT', 2, 'invalid schedule'], ['RETRY_WAIT', 2, future], ['SENT', 3, ''],
  ]);
  for (const entry of sending) {
    assert.equal(entry.row[column.status], 'AMBIGUOUS');
    assert.equal(entry.row[column.attempts], 2);
    assert.equal(entry.row[column.error], 'STALE_SEND_RECONCILE');
    assert.deepEqual(signedStatus(receiver, entry), acceptedStatus(entry));
  }
  assert.ok(receiver.mail[0].subject.endsWith(scheduled[0].receipt.lead_id));
  assert.ok(receiver.mail[1].subject.endsWith(scheduled[5].receipt.lead_id));
  assert.equal(receiver.marker(), null);
});

test('an ambiguous mock mail result retains the reservation and preserves signed receipts', () => {
  const receiver = trackedReceiver();
  const first = seed(receiver);
  const next = seed(receiver);
  receiver.setSendFault(true);

  const result = receiver.context.processLeadOutbox();
  assert.equal(result.sent, 0);
  assert.equal(result.reconciliation_required, true);
  assert.ok(receiver.marker());
  assert.equal(first.row[column.status], 'AMBIGUOUS');
  assert.equal(next.row[column.status], 'QUEUED');
  assert.deepEqual(signedStatus(receiver, first), acceptedStatus(first));
  assert.deepEqual(receiver.post(first.payload), first.receipt);
  receiver.setSendFault(false);
  assert.equal(receiver.context.processLeadOutbox().busy, true);
  assert.equal(receiver.mail.length, 1);
});

test('an outbox invocation sends at most five due rows', () => {
  const receiver = trackedReceiver();
  const entries = Array.from({length: 6}, () => seed(receiver));
  assert.equal(receiver.context.processLeadOutbox().sent, 5);
  assert.equal(receiver.mail.length, 5);
  assert.deepEqual(entries.map(({row}) => row[column.status]), [
    'SENT', 'SENT', 'SENT', 'SENT', 'SENT', 'QUEUED',
  ]);
  assert.equal(receiver.marker(), null);
  assert.equal(receiver.context.processLeadOutbox().sent, 1);
  assert.equal(receiver.mail.length, 6);
});

test('the bounded derivation pins the exact joined receiver', () => {
  assert.equal(createHash('sha256').update(candidate).digest('hex'),
    'b2e8e38a14e0cc5043627aacd465d2e41e1576cc9252080519644f020e5cf6ac');
  assert.ok(Buffer.isBuffer(bounded));
  assert.notDeepEqual(bounded, candidate);
  assert.deepEqual(deriveJoinedDurableBurstReceiver(candidate), bounded);
  assert.throws(() => deriveJoinedDurableBurstReceiver(scheduleReceiver));
  assert.throws(() => deriveJoinedDurableBurstReceiver(Buffer.concat([candidate, Buffer.from('\n')])));
  assert.throws(() => deriveJoinedDurableBurstReceiver(candidate.toString('utf8')));
});

function assertMailReceipts(receiver, entries) {
  assert.deepEqual(receiver.mail.map(message => message.subject.split(' | ').at(-1)),
    entries.map(({receipt}) => receipt.lead_id));
  assert.deepEqual(receiver.mail.map(message => message.body.split('\n')[1]),
    entries.map(({receipt}) => `Event ID: ${receipt.event_id}`));
}

test('the bounded receiver sends nine exact notifications and resumes the remaining row once', () => {
  const receiver = trackedReceiver(bounded);
  const entries = Array.from({length: 10}, () => seed(receiver));
  assert.deepEqual({...receiver.context.processLeadOutbox()}, {sent: 9});
  assert.deepEqual(entries.slice(0, 9).map(({row}) => row.slice(column.status, column.attempts + 1)),
    Array(9).fill(['SENT', 1]));
  assert.deepEqual(entries[9].row.slice(column.status, column.attempts + 1), ['QUEUED', 0]);
  assertMailReceipts(receiver, entries.slice(0, 9));
  assert.equal(receiver.marker(), null);

  assert.deepEqual({...receiver.context.processLeadOutbox()}, {sent: 1});
  assert.deepEqual({...receiver.context.processLeadOutbox()}, {sent: 0});
  assert.deepEqual(entries[9].row.slice(column.status, column.attempts + 1), ['SENT', 1]);
  assertMailReceipts(receiver, entries);
  assert.equal(receiver.marker(), null);
});

test('a claim at 59,999 ms finishes past the cutoff and leaves the next receipt queued', () => {
  const receiver = trackedReceiver(bounded);
  const entries = Array.from({length: 3}, () => seed(receiver));
  const send = receiver.context.MailApp.sendEmail;
  const startingAt = Number(receiver.timestamp());
  const sendAt = [];
  receiver.context.MailApp.sendEmail = message => {
    send(message);
    sendAt.push(Number(receiver.timestamp()) - startingAt);
    if (receiver.mail.length === 1) receiver.advance(59999);
    if (receiver.mail.length === 2) receiver.advance(2);
  };

  assert.deepEqual({...receiver.context.processLeadOutbox()}, {sent: 2});
  assert.deepEqual(sendAt, [0, 59999]);
  assert.equal(Number(receiver.timestamp()) - startingAt, 60001);
  assert.deepEqual(entries.map(({row}) => row[column.status]), ['SENT', 'SENT', 'QUEUED']);
  assertMailReceipts(receiver, entries.slice(0, 2));
  assert.equal(receiver.marker(), null);
  assert.deepEqual({...receiver.context.processLeadOutbox()}, {sent: 1});
  assertMailReceipts(receiver, entries);
});

test('a row lookup reaching exactly 60 seconds leaves the row unchanged until the next invocation', () => {
  const receiver = trackedReceiver(bounded);
  const entry = seed(receiver);
  const before = [...entry.row];
  const locate = receiver.context.locateMailRow_;
  receiver.context.locateMailRow_ = (...args) => {
    const found = locate(...args);
    receiver.advance(60000);
    return found;
  };

  assert.deepEqual({...receiver.context.processLeadOutbox()}, {sent: 0});
  assert.deepEqual(entry.row, before);
  assert.equal(receiver.marker(), null);
  assert.equal(receiver.mail.length, 0);

  receiver.context.locateMailRow_ = locate;
  assert.deepEqual({...receiver.context.processLeadOutbox()}, {sent: 1});
  assertMailReceipts(receiver, [entry]);
});

for (const [failure, failNinth] of [
  ['provider exception', () => { throw new Error('Synthetic ambiguous send'); }],
  ['post-send Sheet flush failure', receiver => { receiver.failFlush(); }],
]) {
  test(`a ninth-send ${failure} preserves signed receipts and holds further notifications`, () => {
    const receiver = trackedReceiver(bounded);
    const entries = Array.from({length: 10}, () => seed(receiver));
    const send = receiver.context.MailApp.sendEmail;
    receiver.context.MailApp.sendEmail = message => {
      send(message);
      if (receiver.mail.length === 9) failNinth(receiver);
    };

    const ninth = entries[8];
    const waiting = entries[9];
    assert.deepEqual({...receiver.context.processLeadOutbox()}, {sent: 8, reconciliation_required: true});
    const marker = receiver.marker();
    assert.ok(marker);
    assert.deepEqual(ninth.row.slice(column.status, column.attempts + 1), ['AMBIGUOUS', 1]);
    assert.deepEqual(waiting.row.slice(column.status, column.attempts + 1), ['QUEUED', 0]);
    assertMailReceipts(receiver, entries.slice(0, 9));
    assert.deepEqual(receiver.postAtClock(ninth.payload), ninth.receipt);
    assert.deepEqual(signedStatus(receiver, ninth), acceptedStatus(ninth));
    const arrival = seed(receiver);
    assert.deepEqual({...receiver.context.processLeadOutbox()}, {busy: true});

    receiver.advance(15 * 60 * 1000 + 1);
    assert.deepEqual({...receiver.context.processLeadOutbox()}, {sent: 0, reconciliation_required: true});
    assert.equal(receiver.marker(), marker);
    assert.deepEqual(receiver.postAtClock(ninth.payload), ninth.receipt);
    assert.deepEqual(signedStatus(receiver, ninth), acceptedStatus(ninth));
    assertMailReceipts(receiver, entries.slice(0, 9));

    receiver.context.reconcileLeadEmail(ninth.receipt.lead_id, 'confirmed_sent');
    assert.equal(receiver.marker(), null);
    assert.deepEqual({...receiver.context.processLeadOutbox()}, {sent: 2});
    assert.deepEqual({...receiver.context.processLeadOutbox()}, {sent: 0});
    assertMailReceipts(receiver, [...entries, arrival]);
    assert.deepEqual(ninth.row.slice(column.status, column.attempts + 1), ['SENT', 1]);
    assert.deepEqual(signedStatus(receiver, ninth), acceptedStatus(ninth));
  });
}
