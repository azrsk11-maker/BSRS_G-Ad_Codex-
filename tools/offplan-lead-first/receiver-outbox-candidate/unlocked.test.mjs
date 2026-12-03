import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {test} from 'node:test';
import {lab} from '../../staging-lab/receiver-lab.mjs';
import {deriveUnlockedReceiver} from './unlocked.mjs';

const versionTwo = readFileSync(new URL('../../staging-lab/fixtures/receiver-v2/Code.gs', import.meta.url));
const candidate = deriveUnlockedReceiver(versionTwo);
const staleAfterMs = 15 * 60 * 1000;

function trackedReceiver() {
  const receiver = lab(candidate);
  let lockOwner = null;
  let afterRelease;
  let clock = Date.now();
  const persisted = new Map();
  receiver.context.Date = class extends Date {
    constructor(...args) { super(...(args.length ? args : [clock])); }
    static now() { return clock; }
  };
  receiver.context.LockService.getScriptLock = () => {
    const token = {};
    function acquire() {
      if (lockOwner) return false;
      lockOwner = token;
      return true;
    }
    return {
      tryLock: acquire,
      waitLock() {
        if (!acquire()) throw new Error('Synthetic ScriptLock timeout');
      },
      releaseLock() {
        assert.equal(lockOwner, token);
        lockOwner = null;
        afterRelease?.();
      },
    };
  };
  const flush = receiver.context.SpreadsheetApp.flush;
  receiver.context.SpreadsheetApp.flush = () => {
    flush();
    for (const row of receiver.rows.slice(1)) {
      persisted.set(row[1], {status: row[6], attempts: row[7], started: row[25], locked: Boolean(lockOwner)});
    }
  };
  return Object.assign(receiver, {
    persisted,
    advance: (milliseconds) => { clock += milliseconds; },
    onRelease: (callback) => { afterRelease = callback; },
    locked: () => Boolean(lockOwner),
  });
}

function seed(receiver, count) {
  return Array.from({length: count}, () => {
    const payload = receiver.payload();
    const receipt = receiver.post(payload);
    assert.equal(receipt.accepted, true);
    return {payload, receipt};
  });
}

function assertMailMatches(message, receipt) {
  assert.ok(message.subject.endsWith(receipt.lead_id));
  assert.ok(message.body.includes(`Event ID: ${receipt.event_id}\n`));
}

test('derivation requires the exact Version 2 fixture and preserves its bytes', () => {
  const original = Buffer.from(versionTwo);
  assert.deepEqual(deriveUnlockedReceiver(versionTwo), candidate);
  assert.deepEqual(versionTwo, original);
  assert.notDeepEqual(candidate, original);
  assert.throws(() => deriveUnlockedReceiver(Buffer.concat([original, Buffer.from('\n')])), /Version 2/);
});

test('a reserved send allows intake and exact receipt replay while a competing worker stays busy', () => {
  const receiver = trackedReceiver();
  const initial = seed(receiver, 5);
  const first = initial[0];
  const arrival = receiver.payload();
  const send = receiver.context.MailApp.sendEmail;
  let duringSend;
  receiver.context.MailApp.sendEmail = (message) => {
    send(message);
    if (duringSend) return;
    duringSend = {
      locked: receiver.locked(),
      reservation: receiver.persisted.get(first.receipt.lead_id),
    };
    receiver.advance(10_001);
    duringSend.worker = receiver.context.processLeadOutbox();
    duringSend.arrival = receiver.post(arrival);
    duringSend.arrivalReplay = receiver.post(arrival);
    duringSend.originalReplay = receiver.post(first.payload);
    duringSend.conflict = receiver.post({...arrival, area: 'Synthetic changed area'});
  };

  assert.equal(receiver.context.processLeadOutbox().sent, 5);
  assert.equal(duringSend.locked, false);
  assert.equal(duringSend.reservation.locked, true);
  assert.equal(duringSend.reservation.status, 'SENDING');
  assert.equal(duringSend.reservation.attempts, 1);
  assert.ok(Number.isFinite(Date.parse(duringSend.reservation.started)));
  assert.equal(duringSend.worker.busy, true);
  assert.equal(duringSend.arrival.accepted, true);
  assert.deepEqual(duringSend.arrivalReplay, duringSend.arrival);
  assert.deepEqual(duringSend.originalReplay, first.receipt);
  assert.equal(duringSend.conflict.code, 'REQUEST_ID_CONFLICT');
  assert.equal(receiver.rows.length, 7);
  assert.equal(receiver.rows[6][6], 'QUEUED');
  assert.equal(receiver.rows[6][7], 0);
  assert.equal(receiver.mail.length, 5);
  initial.forEach(({receipt}, index) => {
    assertMailMatches(receiver.mail[index], receipt);
    const commit = receiver.persisted.get(receipt.lead_id);
    assert.equal(commit.status, 'SENT');
    assert.equal(commit.locked, true);
  });
  assert.equal(receiver.context.processLeadOutbox().sent, 1);
  assert.equal(receiver.context.processLeadOutbox().sent, 0);
  assert.equal(receiver.mail.length, 6);
  assertMailMatches(receiver.mail[5], duringSend.arrival);
  assert.equal(receiver.locked(), false);
});

test('the next batch reservation is durable before a competing worker can acquire the released lock', () => {
  const receiver = trackedReceiver();
  const initial = seed(receiver, 3);
  const [{receipt: first}, {receipt: second}] = initial;
  let nextReservation;
  let competingWorker;
  receiver.onRelease(() => {
    if (receiver.persisted.get(first.lead_id).status !== 'SENT') return;
    receiver.onRelease(null);
    nextReservation = receiver.persisted.get(second.lead_id);
    competingWorker = receiver.context.processLeadOutbox();
  });

  assert.equal(receiver.context.processLeadOutbox().sent, 3);
  assert.equal(nextReservation.status, 'SENDING');
  assert.equal(nextReservation.locked, true);
  assert.equal(competingWorker.busy, true);
  assert.equal(receiver.mail.length, 3);
  initial.forEach(({receipt}, index) => assertMailMatches(receiver.mail[index], receipt));
});

test('commit follows the reserved receipt when the worksheet order changes during send', () => {
  const receiver = trackedReceiver();
  const [{receipt: first}, {receipt: second}] = seed(receiver, 2);
  const firstRow = receiver.rows[1];
  const secondRow = receiver.rows[2];
  secondRow[8] = new Date(receiver.context.Date.now() + 60_000).toISOString();
  const send = receiver.context.MailApp.sendEmail;
  receiver.context.MailApp.sendEmail = (message) => {
    send(message);
    if (receiver.mail.length === 1) [receiver.rows[1], receiver.rows[2]] = [secondRow, firstRow];
  };

  assert.equal(receiver.context.processLeadOutbox().sent, 1);
  assert.equal(receiver.rows[2][1], first.lead_id);
  assert.equal(firstRow[6], 'SENT');
  assert.equal(receiver.rows[1][1], second.lead_id);
  assert.equal(secondRow[6], 'QUEUED');
  assert.equal(secondRow[7], 0);
  assertMailMatches(receiver.mail[0], first);
  receiver.advance(61_000);
  assert.equal(receiver.context.processLeadOutbox().sent, 1);
  assert.equal(receiver.mail.length, 2);
  assertMailMatches(receiver.mail[1], second);
});

for (const [label, column, replacement] of [
  ['receipt identity', 2, 'evt_synthetic_changed'],
  ['attempt number', 7, 2],
  ['attempt start', 25, '2000-01-01T00:00:00.000Z'],
]) {
  test(`commit leaves the row untouched when its ${label} changes during send`, () => {
    const receiver = trackedReceiver();
    const [{receipt}] = seed(receiver, 1);
    const send = receiver.context.MailApp.sendEmail;
    let changedRow;
    receiver.context.MailApp.sendEmail = (message) => {
      send(message);
      receiver.rows[1][column] = replacement;
      changedRow = [...receiver.rows[1]];
    };

    const result = receiver.context.processLeadOutbox();
    assert.equal(result.sent, 0);
    assert.equal(result.reconciliation_required, true);
    assert.deepEqual(receiver.rows[1], changedRow);
    assert.equal(receiver.mail.length, 1);
    assertMailMatches(receiver.mail[0], receipt);
    assert.equal(receiver.locked(), false);
  });
}

for (const fault of ['provider exception', 'sent-state flush exception']) {
  test(`a ${fault} leaves the attempt ambiguous without automatic resend`, () => {
    const receiver = trackedReceiver();
    const [{receipt}] = seed(receiver, 1);
    const send = receiver.context.MailApp.sendEmail;
    receiver.context.MailApp.sendEmail = (message) => {
      if (fault === 'provider exception') receiver.setSendFault(true);
      send(message);
      receiver.failFlush();
    };

    assert.equal(receiver.context.processLeadOutbox().sent, 0);
    assert.equal(receiver.rows[1][6], 'AMBIGUOUS');
    assert.equal(receiver.rows[1][7], 1);
    assert.equal(receiver.rows[1][9], 'SEND_OR_COMMIT_AMBIGUOUS');
    assert.equal(receiver.locked(), false);
    receiver.advance(staleAfterMs + 1);
    assert.equal(receiver.context.processLeadOutbox().sent, 0);
    receiver.context.reconcileLeadEmail(receipt.lead_id, 'confirmed_sent');
    assert.equal(receiver.rows[1][6], 'SENT');
    assert.equal(receiver.context.processLeadOutbox().sent, 0);
    assert.equal(receiver.mail.length, 1);
    assertMailMatches(receiver.mail[0], receipt);
  });
}

test('a failed reservation flush never calls the provider', () => {
  const receiver = trackedReceiver();
  const [{receipt}] = seed(receiver, 1);
  receiver.failFlush();

  assert.throws(() => receiver.context.processLeadOutbox(), /synthetic flush fault/);
  assert.equal(receiver.persisted.get(receipt.lead_id).status, 'QUEUED');
  assert.equal(receiver.mail.length, 0);
  assert.equal(receiver.locked(), false);
});

test('a missed commit lock leaves SENDING protected through fifteen minutes and then quarantines it', () => {
  const receiver = trackedReceiver();
  const [{receipt}] = seed(receiver, 1);
  const contender = receiver.context.LockService.getScriptLock();
  const send = receiver.context.MailApp.sendEmail;
  let contenderAcquired = false;
  receiver.context.MailApp.sendEmail = (message) => {
    send(message);
    contenderAcquired = contender.tryLock(0);
  };

  try {
    const result = receiver.context.processLeadOutbox();
    assert.equal(result.sent, 0);
    assert.equal(result.reconciliation_required, true);
    assert.equal(contenderAcquired, true);
  } finally {
    if (contenderAcquired) contender.releaseLock();
  }
  assert.equal(receiver.rows[1][6], 'SENDING');
  assert.equal(receiver.rows[1][7], 1);
  receiver.advance(staleAfterMs);
  assert.throws(() => receiver.context.reconcileLeadEmail(receipt.lead_id, 'confirmed_not_sent'), /RECONCILIATION_REQUIRED/);
  assert.throws(() => receiver.context.reconcileLeadEmail(receipt.lead_id, 'confirmed_sent'), /RECONCILIATION_REQUIRED/);
  assert.equal(receiver.context.processLeadOutbox().busy, true);
  assert.equal(receiver.rows[1][6], 'SENDING');

  receiver.advance(1);
  assert.equal(receiver.context.processLeadOutbox().sent, 0);
  assert.equal(receiver.rows[1][6], 'AMBIGUOUS');
  assert.equal(receiver.rows[1][9], 'STALE_SEND_RECONCILE');
  receiver.context.reconcileLeadEmail(receipt.lead_id, 'confirmed_sent');
  assert.equal(receiver.rows[1][6], 'SENT');
  assert.equal(receiver.context.processLeadOutbox().sent, 0);
  assert.equal(receiver.mail.length, 1);
});

test('a stale reservation can be retried after explicit confirmation that it was not sent', () => {
  const receiver = trackedReceiver();
  const [{receipt}] = seed(receiver, 1);
  const row = receiver.rows[1];
  row[6] = 'SENDING';
  row[7] = 1;
  row[25] = row[3];
  receiver.advance(staleAfterMs + 1);

  receiver.context.reconcileLeadEmail(receipt.lead_id, 'confirmed_not_sent');
  assert.equal(row[6], 'QUEUED');
  assert.equal(row[7], 1);
  assert.equal(receiver.context.processLeadOutbox().sent, 1);
  assert.equal(row[6], 'SENT');
  assert.equal(row[7], 2);
  assert.equal(receiver.context.processLeadOutbox().sent, 0);
  assert.equal(receiver.mail.length, 1);
  assertMailMatches(receiver.mail[0], receipt);
});
