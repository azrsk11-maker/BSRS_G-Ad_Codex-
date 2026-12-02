import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {test} from 'node:test';
import {lab} from '../../staging-lab/receiver-lab.mjs';
import {ACTIVE_MAIL_RESERVATION_KEY, deriveDurableMailReceiver} from './durable-reservation.mjs';

const versionTwo = readFileSync(new URL('../../staging-lab/fixtures/receiver-v2/Code.gs', import.meta.url));
const candidate = deriveDurableMailReceiver(versionTwo);
const staleAfterMs = 15 * 60 * 1000;
const column = {event: 2, payload: 5, status: 6, attempts: 7, nextAttempt: 8, sentAt: 10, started: 25};
const markerKey = ACTIVE_MAIL_RESERVATION_KEY;

function trackedReceiver() {
  const receiver = lab(candidate);
  const {context, properties, rows} = receiver;
  const operations = [];
  const faults = {};
  let clock = Date.now();
  let lockOwner = null;

  context.Date = class extends Date {
    constructor(...args) { super(...(args.length ? args : [clock])); }
    static now() { return clock; }
  };
  context.LockService.getScriptLock = () => {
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
      hasLock: () => lockOwner === token,
      releaseLock() {
        assert.equal(lockOwner, token);
        lockOwner = null;
      },
    };
  };

  const marker = () => properties[markerKey] ?? null;
  context.PropertiesService.getScriptProperties = () => ({
    getProperties: () => ({...properties}),
    getProperty(key) {
      const value = properties[key] ?? null;
      if (key !== markerKey) return value;
      operations.push({kind: 'read', value, locked: Boolean(lockOwner)});
      return faults.read ? faults.read(value) : value;
    },
    setProperty(key, value) {
      const persist = () => { properties[key] = String(value); };
      if (key === markerKey) operations.push({kind: 'write', value, locked: Boolean(lockOwner)});
      if (key === markerKey && faults.write) faults.write(persist);
      else persist();
      return this;
    },
    deleteProperty(key) {
      const remove = () => { delete properties[key]; };
      if (key === markerKey) operations.push({kind: 'delete', value: marker(), locked: Boolean(lockOwner)});
      if (key === markerKey && faults.delete) faults.delete(remove);
      else remove();
      return this;
    },
  });

  const flush = context.SpreadsheetApp.flush;
  context.SpreadsheetApp.flush = () => {
    flush();
    const statuses = rows.slice(1).map(row => row[column.status]);
    operations.push({kind: 'flush', statuses, locked: Boolean(lockOwner)});
    faults.flush?.(statuses);
  };

  return Object.assign(receiver, {
    advance: milliseconds => { clock += milliseconds; },
    faults,
    locked: () => Boolean(lockOwner),
    marker,
    operations,
    postAtClock: payload => receiver.post(payload, {timestamp: String(clock)}),
  });
}

function seed(receiver) {
  const payload = receiver.payload();
  const receipt = receiver.postAtClock(payload);
  assert.equal(receipt.accepted, true);
  return {payload, receipt};
}

function duringFirstSend(receiver, callback) {
  const send = receiver.context.MailApp.sendEmail;
  receiver.context.MailApp.sendEmail = message => {
    send(message);
    if (receiver.mail.length === 1) callback();
  };
}

function resetMailState(row) {
  row[column.status] = 'QUEUED';
  row[column.attempts] = 0;
  row[column.nextAttempt] = '';
  row[column.started] = '';
}

function assertReconciliation(result) {
  assert.equal(result.sent, 0);
  assert.equal(result.reconciliation_required, true);
}

function assertMailMatches(receiver, receipt) {
  assert.equal(receiver.mail.length, 1);
  assert.ok(receiver.mail[0].subject.endsWith(receipt.lead_id));
  assert.ok(receiver.mail[0].body.includes(`Event ID: ${receipt.event_id}\n`));
}

test('a verified reservation releases the shared lock for signed intake and clears after the exact durable commit', () => {
  const receiver = trackedReceiver();
  const {payload, receipt} = seed(receiver);
  let during;
  duringFirstSend(receiver, () => {
    during = {
      marker: receiver.marker(),
      locked: receiver.locked(),
      operations: [...receiver.operations],
      worker: receiver.context.processLeadOutbox(),
      replay: receiver.postAtClock(payload),
      arrival: receiver.postAtClock(receiver.payload()),
    };
  });

  assert.equal(receiver.context.processLeadOutbox().sent, 1);
  assert.equal(during.locked, false);
  assert.equal(during.worker.busy, true);
  assert.deepEqual(during.replay, receipt);
  assert.equal(during.arrival.accepted, true);
  assert.notEqual(during.arrival.lead_id, receipt.lead_id);
  assert.equal(receiver.rows[1][column.status], 'SENT');
  assert.equal(receiver.rows[2][column.status], 'QUEUED');
  assertMailMatches(receiver, receipt);

  assert.equal(markerKey, 'bsre.mail.active-reservation.v1');
  assert.ok(during.marker);
  const reservation = JSON.parse(during.marker);
  const expectedFields = ['attempt', 'lead_hash', 'request_hash', 'row_hash', 'started', 'version'];
  assert.deepEqual(Object.keys(reservation).sort(), expectedFields);
  assert.equal(reservation.attempt, 1);
  assert.equal(reservation.started, receiver.rows[1][column.started]);
  for (const sensitive of [payload.request_id, receipt.lead_id, receipt.event_id, payload.name, payload.email, payload.phone]) {
    assert.equal(during.marker.includes(sensitive), false);
  }

  const write = during.operations.findIndex(op => op.kind === 'write' && op.value === during.marker);
  assert.ok(write >= 0);
  assert.equal(during.operations[write].locked, true);
  assert.ok(during.operations.slice(write + 1).some(op => op.kind === 'read' && op.value === during.marker && op.locked));
  assert.ok(during.operations.some(op => op.kind === 'flush' && op.statuses[0] === 'SENDING' && op.locked));
  const deletion = receiver.operations.findIndex(op => op.kind === 'delete' && op.value === during.marker);
  assert.ok(deletion > write);
  assert.equal(receiver.operations[deletion].locked, true);
  assert.ok(receiver.operations.slice(0, deletion).some(op => op.kind === 'flush' && op.statuses[0] === 'SENT' && op.locked));
  assert.ok(receiver.operations.slice(deletion + 1).some(op => op.kind === 'read' && op.value === null && op.locked));
  assert.equal(receiver.marker(), null);
  assert.equal(receiver.locked(), false);
});

for (const [name, change, deleted] of [
  ['resetting the worksheet mail state', receiver => resetMailState(receiver.rows[1]), false],
  ['deleting the reserved row', receiver => receiver.rows.splice(1, 1), true],
]) {
  test(`${name} during delivery keeps the reservation and prevents a competing send`, () => {
    const receiver = trackedReceiver();
    const {payload, receipt} = seed(receiver);
    seed(receiver);
    let marker;
    let competing;
    let replay;
    let arrival;
    duringFirstSend(receiver, () => {
      marker = receiver.marker();
      change(receiver);
      competing = receiver.context.processLeadOutbox();
      replay = receiver.postAtClock(payload);
      arrival = receiver.postAtClock(receiver.payload());
    });

    assertReconciliation(receiver.context.processLeadOutbox());
    assert.equal(competing.busy, true);
    assert.equal(arrival.accepted, true);
    assert.equal(receiver.rows.some(row => row[0] === payload.request_id), !deleted);
    if (deleted) {
      assert.equal(replay.accepted, false);
      assert.equal(replay.code, 'ACCEPTANCE_UNCERTAIN_RETRY_SAME_ID');
      assert.equal(replay.retryable, true);
      assert.equal(replay.lead_id, undefined);
      assert.equal(replay.event_id, undefined);
    } else {
      assert.deepEqual(replay, receipt);
    }
    assert.ok(marker);
    assert.equal(receiver.marker(), marker);
    receiver.advance(staleAfterMs + 1);
    assertReconciliation(receiver.context.processLeadOutbox());
    assert.equal(receiver.marker(), marker);
    assertMailMatches(receiver, receipt);
  });
}

test('manual confirmation uses the marker age and exact receipt even after the row is reset', () => {
  const receiver = trackedReceiver();
  const {payload, receipt} = seed(receiver);
  const originalIdentity = receiver.rows[1].slice(0, column.status);
  const confirm = outcome => receiver.context.reconcileLeadEmail(receipt.lead_id, outcome);
  const attempts = [];
  duringFirstSend(receiver, () => {
    receiver.rows[1][column.status] = 'AMBIGUOUS';
    receiver.rows[1][column.started] = '2000-01-01T00:00:00.000Z';
    for (const outcome of ['confirmed_sent', 'confirmed_not_sent']) {
      try {
        confirm(outcome);
        attempts.push(null);
      } catch (error) {
        attempts.push(error.message);
      }
    }
    resetMailState(receiver.rows[1]);
  });

  assertReconciliation(receiver.context.processLeadOutbox());
  assert.deepEqual(attempts, ['RECONCILIATION_REQUIRED', 'RECONCILIATION_REQUIRED']);
  const marker = receiver.marker();
  assert.ok(marker);
  receiver.advance(staleAfterMs);
  assert.throws(() => confirm('confirmed_sent'), /RECONCILIATION_REQUIRED/);
  assert.throws(() => confirm('confirmed_not_sent'), /RECONCILIATION_REQUIRED/);
  assert.equal(receiver.context.processLeadOutbox().busy, true);
  assert.equal(receiver.marker(), marker);

  receiver.advance(1);
  assertReconciliation(receiver.context.processLeadOutbox());
  assert.equal(receiver.marker(), marker);
  confirm('confirmed_sent');
  assert.equal(receiver.marker(), null);
  const row = receiver.rows[1];
  assert.equal(row[column.status], 'SENT');
  assert.equal(row[column.sentAt], '', 'Manual confirmation cannot create an observed provider timestamp');
  assert.equal(row[column.attempts], 1);
  assert.deepEqual(row.slice(0, column.status), originalIdentity);
  assert.deepEqual(receiver.postAtClock(payload), receipt);
  assert.equal(receiver.context.processLeadOutbox().sent, 0);
  assertMailMatches(receiver, receipt);
});

for (const [name, change] of [
  ['the event changes', receiver => { receiver.rows[1][column.event] = 'evt_synthetic_changed'; }],
  ['the payload changes', receiver => { receiver.rows[1][column.payload] = '{}'; }],
  ['the row is missing', receiver => receiver.rows.splice(1, 1)],
  ['the receipt is duplicated', receiver => receiver.rows.push([...receiver.rows[1]])],
]) {
  test(`stale manual confirmation holds when ${name}`, () => {
    const receiver = trackedReceiver();
    const {receipt} = seed(receiver);
    duringFirstSend(receiver, () => change(receiver));

    assertReconciliation(receiver.context.processLeadOutbox());
    const marker = receiver.marker();
    const rows = receiver.rows.map(row => [...row]);
    assert.ok(marker);
    receiver.advance(staleAfterMs + 1);
    assert.throws(() => receiver.context.reconcileLeadEmail(receipt.lead_id, 'confirmed_sent'),
      /RECONCILIATION_REQUIRED|DUPLICATE_ROWS_RECONCILE/);
    assert.equal(receiver.marker(), marker);
    assert.deepEqual(receiver.rows, rows);
    assertReconciliation(receiver.context.processLeadOutbox());
    assertMailMatches(receiver, receipt);
  });
}

for (const [name, fault] of [
  ['provider throws after accepting the message', receiver => receiver.setSendFault(true)],
  ['sheet flush fails after delivery', receiver => duringFirstSend(receiver, receiver.failFlush)],
]) {
  test(`the marker remains when the ${name}`, () => {
    const receiver = trackedReceiver();
    const {receipt} = seed(receiver);
    fault(receiver);
    assertReconciliation(receiver.context.processLeadOutbox());
    const marker = receiver.marker();
    assert.ok(marker);
    resetMailState(receiver.rows[1]);
    receiver.advance(staleAfterMs + 1);
    assertReconciliation(receiver.context.processLeadOutbox());
    assert.equal(receiver.marker(), marker);
    assertMailMatches(receiver, receipt);
    assert.equal(receiver.locked(), false);
  });
}

test('a failed marker deletion preserves a known SENT result and holds the queue', () => {
  const receiver = trackedReceiver();
  const {receipt} = seed(receiver);
  seed(receiver);
  receiver.faults.delete = () => {};

  const result = receiver.context.processLeadOutbox();
  assert.equal(result.sent, 1);
  assert.equal(result.reconciliation_required, true);
  const marker = receiver.marker();
  assert.ok(marker);
  assert.equal(receiver.rows[1][column.status], 'SENT');
  assert.equal(receiver.rows[2][column.status], 'QUEUED');
  receiver.advance(staleAfterMs + 1);
  assertReconciliation(receiver.context.processLeadOutbox());
  assert.equal(receiver.marker(), marker);
  assertMailMatches(receiver, receipt);
});

test('an edit after the SENT flush holds the marker when exact Sheet readback fails', () => {
  const receiver = trackedReceiver();
  const {receipt} = seed(receiver);
  receiver.faults.flush = statuses => {
    if (statuses[0] === 'SENT') resetMailState(receiver.rows[1]);
  };

  assertReconciliation(receiver.context.processLeadOutbox());
  assert.ok(receiver.marker());
  assert.equal(receiver.rows[1][column.status], 'QUEUED');
  assert.equal(receiver.context.processLeadOutbox().busy, true);
  assertMailMatches(receiver, receipt);
});

test('uncertain readback after marker deletion stops the current batch after a known SENT result', () => {
  const receiver = trackedReceiver();
  const {receipt} = seed(receiver);
  seed(receiver);
  receiver.faults.delete = remove => {
    remove();
    receiver.faults.read = () => { throw new Error('Synthetic property deletion readback failure'); };
  };

  const result = receiver.context.processLeadOutbox();
  assert.equal(result.sent, 1);
  assert.equal(result.reconciliation_required, true);
  assert.equal(receiver.rows[1][column.status], 'SENT');
  assert.equal(receiver.rows[2][column.status], 'QUEUED');
  assertReconciliation(receiver.context.processLeadOutbox());
  assertMailMatches(receiver, receipt);
});

test('a lost final lock retains the marker even if its worksheet row is reset', () => {
  const receiver = trackedReceiver();
  const {receipt} = seed(receiver);
  const contender = receiver.context.LockService.getScriptLock();
  let acquired = false;
  duringFirstSend(receiver, () => { acquired = contender.tryLock(0); });

  try {
    assertReconciliation(receiver.context.processLeadOutbox());
    assert.equal(acquired, true);
  } finally {
    if (acquired) contender.releaseLock();
  }
  const marker = receiver.marker();
  assert.ok(marker);
  resetMailState(receiver.rows[1]);
  assert.equal(receiver.context.processLeadOutbox().busy, true);
  assert.equal(receiver.marker(), marker);
  assertMailMatches(receiver, receipt);
});

for (const value of ['{invalid json', '{}']) {
  test(`a malformed marker ${JSON.stringify(value)} holds the queue and manual reconciliation`, () => {
    const receiver = trackedReceiver();
    const {receipt} = seed(receiver);
    receiver.properties[markerKey] = value;

    assertReconciliation(receiver.context.processLeadOutbox());
    assert.throws(() => receiver.context.reconcileLeadEmail(receipt.lead_id, 'confirmed_sent'), /RECONCILIATION_REQUIRED/);
    assert.equal(receiver.marker(), value);
    assert.equal(receiver.rows[1][column.status], 'QUEUED');
    assert.equal(receiver.mail.length, 0);
  });
}

for (const [name, fault, markerPersisted] of [
  ['initial property read fails', faults => { faults.read = () => { throw new Error('Synthetic property read failure'); }; }, false],
  ['property write returns without persisting', faults => { faults.write = () => {}; }, false],
  ['property write fails after persisting', faults => {
    faults.write = persist => { persist(); throw new Error('Synthetic property write acknowledgment failure'); };
  }, true],
  ['property readback fails after persisting', faults => {
    faults.read = value => {
      if (value !== null) throw new Error('Synthetic property readback failure');
      return value;
    };
  }, true],
]) {
  test(`delivery never starts when ${name}`, () => {
    const receiver = trackedReceiver();
    seed(receiver);
    fault(receiver.faults);

    assertReconciliation(receiver.context.processLeadOutbox());
    assert.equal(Boolean(receiver.marker()), markerPersisted);
    assert.equal(receiver.mail.length, 0);
    assert.equal(receiver.locked(), false);
  });
}
