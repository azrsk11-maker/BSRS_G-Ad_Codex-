import assert from 'node:assert/strict';
import {createHash, createHmac, randomUUID} from 'node:crypto';
import {readFileSync} from 'node:fs';
import {test} from 'node:test';
import {runInContext} from 'node:vm';
import {deriveReceiverRetrySchedule} from '../../staging-lab/derive-receiver-retry-schedule.mjs';
import {lab} from '../../staging-lab/receiver-lab.mjs';
import {buildReceiptStatusCandidate} from './build-receipt-status-candidate.mjs';
import {buildReceiptStatusNarrowReadCandidate} from './build-receipt-status-narrow-read-candidate.mjs';

const stock = readFileSync(new URL('../../staging-lab/fixtures/receiver-v2/Code.gs', import.meta.url));
const prior = Buffer.from(buildReceiptStatusCandidate(stock));
const candidate = Buffer.from(buildReceiptStatusNarrowReadCandidate(prior));
const quarantined = Buffer.from(buildReceiptStatusCandidate(stock, {quarantineInvalidAttempts: true}));
const combined = Buffer.from(buildReceiptStatusNarrowReadCandidate(quarantined));
const digest = bytes => createHash('sha256').update(bytes).digest('hex');
const purpose = 'bsre-receipt-status-v1';
const unknown = {status: 'UNCONFIRMED'};
const headers = [1, 1, 1, 26];
const target = [3, 1, 1, 6];

function lookup(fixture, requestId) {
  const timestamp = String(Date.now());
  const signature = createHmac('sha256', fixture.properties.HMAC_SECRET).update(`${purpose}\n${timestamp}\n${requestId}`).digest('hex');
  return fixture.postWire(JSON.stringify({version: 1, purpose, request_id: requestId, timestamp, signature}));
}

function seed() {
  const earlier = lab(prior);
  earlier.post(earlier.payload());
  const payload = earlier.payload();
  const accepted = earlier.post(payload);
  earlier.post(earlier.payload());
  assert.equal(accepted.accepted, true);
  const fixture = lab(candidate);
  fixture.rows.splice(0, fixture.rows.length, ...structuredClone(earlier.rows));
  return {earlier, fixture, payload, accepted};
}

function observe(fixture, beforeRead = () => {}) {
  const app = fixture.context.SpreadsheetApp;
  const open = app.openById;
  const book = open(fixture.properties.LEAD_SHEET_ID);
  const sheet = book.getSheetByName('Google Ads Leads');
  const getRange = sheet.getRange;
  const getLock = fixture.context.LockService.getScriptLock;
  const reads = [], waits = [], effects = [], outsideLock = [];
  let held = false, releases = 0, opens = 0;
  const forbidden = action => () => { effects.push(action); throw new Error('Unexpected status side effect'); };
  fixture.context.LockService.getScriptLock = () => {
    const lock = getLock();
    return {...lock, tryLock(milliseconds) { waits.push(milliseconds); held = lock.tryLock(milliseconds); return held; },
      releaseLock() { held = false; ++releases; lock.releaseLock(); }};
  };
  app.openById = id => {
    ++opens;
    if (!held) outsideLock.push('open');
    const reopened = open(id);
    return {...reopened, insertSheet: forbidden('insertSheet')};
  };
  sheet.getRange = (row, column, height, width) => {
    const range = getRange(row, column, height, width);
    return {...range, getValues() {
      const address = [row, column, height, width];
      if (!held) outsideLock.push(address);
      reads.push(address);
      beforeRead(address);
      return range.getValues();
    }, setValues: forbidden('setValues')};
  };
  sheet.appendRow = forbidden('appendRow');
  sheet.setFrozenRows = forbidden('setFrozenRows');
  app.flush = forbidden('flush');
  fixture.context.MailApp.getRemainingDailyQuota = forbidden('quota');
  fixture.context.MailApp.sendEmail = forbidden('mail');
  const getProperties = fixture.context.PropertiesService.getScriptProperties;
  fixture.context.PropertiesService.getScriptProperties = () => ({...getProperties(), setProperty: forbidden('property'),
    setProperties: forbidden('properties'), deleteProperty: forbidden('delete property')});
  return {reads, waits, effects, outsideLock, get held() { return held; }, get releases() { return releases; }, get opens() { return opens; }};
}

function assertReadOnly(probe, {busy = false} = {}) {
  assert.deepEqual(probe.effects, []);
  assert.deepEqual(probe.outsideLock, []);
  assert.deepEqual(probe.waits, [10000]);
  assert.equal(probe.held, false);
  assert.equal(probe.releases, busy ? 0 : 1);
  assert.equal(probe.opens, busy ? 0 : 1);
}

test('the public V2 status overlay is the exact deterministic input', () => {
  assert.equal(digest(prior), '27a0aac2b0af3c65c52748b89f9573c85d6dd457736424cf1142733e83a91b50');
  assert.throws(() => buildReceiptStatusNarrowReadCandidate(stock));
  assert.throws(() => buildReceiptStatusNarrowReadCandidate(Buffer.concat([prior, Buffer.from('\r\n')])));
  assert.deepEqual(Buffer.from(buildReceiptStatusNarrowReadCandidate(prior)), candidate);
});

test('status matches the exact prior receipt and reads only the ID column plus its unique A:F row', () => {
  const {earlier, fixture, payload, accepted} = seed();
  const before = structuredClone(fixture.rows);
  const probe = observe(fixture);
  const expected = {status: 'ACCEPTED', request_id: payload.request_id, lead_id: accepted.lead_id, event_id: accepted.event_id};
  assert.deepEqual(lookup(earlier, payload.request_id), expected);
  assert.deepEqual(lookup(fixture, payload.request_id), expected);
  assert.deepEqual(probe.reads, [headers, [2, 1, 3, 1], target]);
  assert.deepEqual(fixture.rows, before);
  assert.equal(fixture.mail.length, 0);
  assertReadOnly(probe);
});

test('the combined receiver reduces lookup reads from 8996 to 377 cells at 345 rows', () => {
  assert.equal(digest(combined), '99a75af2b4ae9c16c756335df8f7dba38774ad491a3d8fcb9ede9ec5beddeb42');
  assert.throws(() => buildReceiptStatusNarrowReadCandidate(Buffer.concat([quarantined, Buffer.from('\n')])));
  const before = lab(quarantined);
  const payload = before.payload();
  const accepted = before.post(payload);
  const originalRow = before.rows.pop();
  for (let i = 0; i < 344; i++) before.rows.push([randomUUID()]);
  before.rows.push(originalRow);
  const after = lab(combined);
  after.rows.splice(0, after.rows.length, ...structuredClone(before.rows));
  const expected = {status: 'ACCEPTED', request_id: payload.request_id, lead_id: accepted.lead_id, event_id: accepted.event_id};
  const baselineProbe = observe(before);
  const combinedProbe = observe(after);
  assert.deepEqual(lookup(before, payload.request_id), expected);
  assert.deepEqual(lookup(after, payload.request_id), expected);
  assert.deepEqual(baselineProbe.reads, [headers, [2, 1, 345, 26]]);
  assert.deepEqual(combinedProbe.reads, [headers, [2, 1, 345, 1], [346, 1, 1, 6]]);
  assertReadOnly(baselineProbe);
  assertReadOnly(combinedProbe);
  assert.deepEqual(after.rows, before.rows);
});

test('ordinary signed v1 duplicate intake keeps the original read and retry behavior', () => {
  const {fixture, payload, accepted} = seed();
  const before = structuredClone(fixture.rows);
  const probe = observe(fixture);
  assert.deepEqual(fixture.post(payload), accepted);
  assert.deepEqual(probe.reads, [headers, [2, 1, 3, 26]]);
  assert.deepEqual(fixture.rows, before);
  assertReadOnly(probe);
});

test('missing and duplicate IDs never open another row payload', () => {
  const missing = seed();
  const missingProbe = observe(missing.fixture);
  assert.deepEqual(lookup(missing.fixture, randomUUID()), unknown);
  assert.deepEqual(missingProbe.reads, [headers, [2, 1, 3, 1]]);
  assertReadOnly(missingProbe);

  const duplicate = seed();
  duplicate.fixture.rows.push([...duplicate.fixture.rows[2]]);
  const duplicateProbe = observe(duplicate.fixture);
  assert.deepEqual(lookup(duplicate.fixture, duplicate.payload.request_id), unknown);
  assert.deepEqual(duplicateProbe.reads, [headers, [2, 1, 4, 1]]);
  assertReadOnly(duplicateProbe);
});

test('corrupt selected fields and mismatched headers remain unconfirmed', () => {
  for (const [row, column, value, expectedReads] of [
    [2, 4, '0'.repeat(64), [headers, [2, 1, 3, 1], target]],
    [2, 5, '{broken', [headers, [2, 1, 3, 1], target]],
    [2, 2, 'bad event ID', [headers, [2, 1, 3, 1], target]],
    [0, 25, 'wrong queue header', [headers]],
  ]) {
    const {fixture, payload} = seed();
    fixture.rows[row][column] = value;
    const probe = observe(fixture);
    assert.deepEqual(lookup(fixture, payload.request_id), unknown);
    assert.deepEqual(probe.reads, expectedReads);
    assertReadOnly(probe);
  }
});

test('a changed column-A identity between reads cannot confirm a stale receipt', () => {
  const {fixture, payload} = seed();
  const before = fixture.rows[2].slice(1);
  const replacement = randomUUID();
  const probe = observe(fixture, ([row, , , width]) => {
    if (width === 6) fixture.rows[row - 1][0] = replacement;
  });
  assert.deepEqual(lookup(fixture, payload.request_id), unknown);
  assert.deepEqual(probe.reads, [headers, [2, 1, 3, 1], target]);
  assert.equal(fixture.rows[2][0], replacement);
  assert.deepEqual(fixture.rows[2].slice(1), before);
  assertReadOnly(probe);
});

test('busy lock performs no Sheet read or side effect', () => {
  const {fixture, payload} = seed();
  fixture.setBusy(true);
  const probe = observe(fixture);
  assert.deepEqual(lookup(fixture, payload.request_id), unknown);
  assert.deepEqual(probe.reads, []);
  assertReadOnly(probe, {busy: true});
});

function enqueueSchedule(fixture, status, next) {
  const payload = fixture.payload();
  const receipt = fixture.post(payload);
  assert.equal(receipt.accepted, true);
  const row = fixture.rows.at(-1);
  row.splice(6, 3, status, 2, next);
  return {payload, receipt, number: fixture.rows.length, original: [...row]};
}

test('the exact combined receiver reproduces premature mail for a malformed retry schedule', () => {
  const fixture = lab(combined);
  enqueueSchedule(fixture, 'RETRY_WAIT', 'synthetic-invalid-schedule');
  assert.equal(fixture.context.processLeadOutbox().sent, 1);
  assert.equal(fixture.mail.length, 1);
  assert.deepEqual(fixture.rows[1].slice(6, 8), ['SENT', 3]);
});

test('retry schedule guard derives only from the pinned combined receiver', () => {
  assert.equal(digest(combined), '99a75af2b4ae9c16c756335df8f7dba38774ad491a3d8fcb9ede9ec5beddeb42');
  const guarded = deriveReceiverRetrySchedule(combined);
  assert.ok(Buffer.isBuffer(guarded));
  assert.notDeepEqual(guarded, combined);
  assert.deepEqual(deriveReceiverRetrySchedule(combined), guarded);
  assert.throws(() => deriveReceiverRetrySchedule(prior));
  assert.throws(() => deriveReceiverRetrySchedule(Buffer.concat([combined, Buffer.from('\n')])));
});

test('numeric and Boolean cells cannot reuse the preceding row retry time', () => {
  const source = deriveReceiverRetrySchedule(combined);
  const now = Date.now();
  for (const next of [12345, true, 0, false]) {
    for (const delay of [-60000, 60000]) {
      const fixture = lab(source);
      const prior = enqueueSchedule(fixture, 'RETRY_WAIT', new Date(now + delay).toISOString());
      const held = enqueueSchedule(fixture, 'RETRY_WAIT', next);
      const later = enqueueSchedule(fixture, 'QUEUED', '');
      runInContext(`Date.now = () => ${now}`, fixture.context);

      const expected = delay < 0 ? [prior, later] : [later];
      assert.equal(fixture.context.processLeadOutbox().sent, expected.length, `schedule ${next} after ${delay}`);
      assert.deepEqual(fixture.rows[held.number - 1], held.original);
      assert.deepEqual(fixture.mail.map(({subject}) => subject.split(' | ').at(-1)),
        expected.map(({receipt}) => receipt.lead_id));
    }
  }
});

test('held schedules stay untouched while due rows still send and preserve signed receipt identities', () => {
  const fixture = lab(deriveReceiverRetrySchedule(combined));
  const now = Date.now();
  const invalidDate = runInContext('new Date(NaN)', fixture.context);
  const equalDate = runInContext(`new Date(${now})`, fixture.context);
  const messagesHeld = [
    enqueueSchedule(fixture, 'QUEUED', 'synthetic-invalid-queued'),
    enqueueSchedule(fixture, 'RETRY_WAIT', 'synthetic-invalid-retry'),
    enqueueSchedule(fixture, 'RETRY_WAIT', invalidDate),
    enqueueSchedule(fixture, 'RETRY_WAIT', '0'),
    enqueueSchedule(fixture, 'QUEUED', '2026-02-30T00:00:00.000Z'),
    enqueueSchedule(fixture, 'QUEUED', new Date(now + 60000).toISOString()),
  ];
  const messagesDue = [
    enqueueSchedule(fixture, 'RETRY_WAIT', new Date(now - 60000).toISOString()),
    enqueueSchedule(fixture, 'RETRY_WAIT', new Date(now - 60000).toISOString().replace(/\.\d{3}Z$/, 'Z')),
    enqueueSchedule(fixture, 'QUEUED', equalDate),
    enqueueSchedule(fixture, 'QUEUED', ''),
  ];
  runInContext(`Date.now = () => ${now}`, fixture.context);
  const app = fixture.context.SpreadsheetApp;
  const sheet = app.openById(fixture.properties.LEAD_SHEET_ID).getSheetByName('Google Ads Leads');
  const range = sheet.getRange;
  const writes = [];
  let quota = 0;
  sheet.getRange = (row, ...columns) => {
    const cells = range(row, ...columns);
    return {...cells, setValues(values) {
      writes.push(row);
      return cells.setValues(values);
    }};
  };
  fixture.context.MailApp.getRemainingDailyQuota = () => { ++quota; return 100; };

  assert.equal(fixture.context.processLeadOutbox().sent, messagesDue.length);
  assert.equal(quota, messagesDue.length);
  assert.equal(fixture.mail.length, messagesDue.length);
  assert.deepEqual([...new Set(writes)], messagesDue.map(({number}) => number));
  for (const {number, original} of messagesHeld) {
    assert.deepEqual(fixture.rows[number - 1], original);
  }
  for (const [index, {number, receipt}] of messagesDue.entries()) {
    assert.deepEqual(fixture.rows[number - 1].slice(6, 8), ['SENT', 3]);
    assert.ok(fixture.mail[index].subject.endsWith(receipt.lead_id));
    assert.ok(fixture.mail[index].body.startsWith(`Lead ID: ${receipt.lead_id}\nEvent ID: ${receipt.event_id}\n`));
  }

  const beforeLookups = {quota, writes: writes.length, mail: fixture.mail.length, rows: fixture.rows.length};
  for (const {number, original, payload, receipt} of messagesHeld) {
    assert.deepEqual(lookup(fixture, payload.request_id), {
      status: 'ACCEPTED', request_id: payload.request_id, lead_id: receipt.lead_id, event_id: receipt.event_id,
    });
    assert.deepEqual(fixture.post(payload), receipt);
    assert.deepEqual(fixture.rows[number - 1], original);
  }
  assert.deepEqual({quota, writes: writes.length, mail: fixture.mail.length, rows: fixture.rows.length}, beforeLookups);
});
