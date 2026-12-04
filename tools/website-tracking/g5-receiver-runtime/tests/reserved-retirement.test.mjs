import assert from 'node:assert/strict';
import {execFileSync} from 'node:child_process';
import {createHash, createHmac, verify} from 'node:crypto';
import {readFileSync} from 'node:fs';
import {test} from 'node:test';
import {fileURLToPath} from 'node:url';
import {runInContext} from 'node:vm';
import {buildNoMailCopyReceiver} from '../../../closed-enquiry-retention/receiver-fence/build-candidate.mjs';
import {deriveJoinedDurableBurstReceiver} from '../../../offplan-lead-first/receiver-outbox-candidate/durable-burst.mjs';
import {ACTIVE_MAIL_RESERVATION_KEY} from '../../../offplan-lead-first/receiver-outbox-candidate/durable-reservation.mjs';
import {deriveReceiptReservationReceiver} from '../../../staging-lab/derive-receiver-receipt-reservation.mjs';
import {deriveReceiverRetrySchedule} from '../../../staging-lab/derive-receiver-retry-schedule.mjs';
import {buildReceiptStatusCandidate} from '../../tracking-system/build-receipt-status-candidate.mjs';
import {buildReceiptStatusNarrowReadCandidate} from '../../tracking-system/build-receipt-status-narrow-read-candidate.mjs';
import {buildActualRetirementReceiver} from '../build-candidate.mjs';
import {deriveReservedRetirementReceiver} from '../compose-reserved-receiver.mjs';
import {canonical, createActualControlFixture as fixture, hash, INTENT, json, NOW, TEST_PUBLIC} from './control-fixture.mjs';

const versionTwo = readFileSync(new URL('../../../staging-lab/fixtures/receiver-v2/Code.gs', import.meta.url));
const quarantined = buildReceiptStatusCandidate(versionTwo, {quarantineInvalidAttempts: true});
const combined = Buffer.from(buildReceiptStatusNarrowReadCandidate(quarantined));
const schedule = deriveReceiverRetrySchedule(combined);
const joined = deriveReceiptReservationReceiver(schedule, versionTwo);
const bounded = deriveJoinedDurableBurstReceiver(joined);
const actual = buildActualRetirementReceiver(buildNoMailCopyReceiver(versionTwo));
const candidate = deriveReservedRetirementReceiver(actual, bounded);
const candidateSource = createHash('sha256').update(candidate).digest('hex');
const unconfirmed = {status: 'UNCONFIRMED'};
const held = {
  control_contract: 'bsre-receiver-control-v1', accepted: false,
  code: 'ACTUAL_CONTROL_HELD', reconciliation_required: true,
};
const column = {status: 6, attempt: 7, started: 25};

function reservedFixture(options) {
  const receiver = fixture({...options, sourceHash: candidateSource});
  // Install the composed code only into the existing synthetic authority lab.
  runInContext(candidate.toString('utf8'), receiver.context, {timeout: 1000});
  return receiver;
}

function retiredScope(receiver) {
  return {scope: receiver.knownScope, intent_digest: INTENT};
}

function signedStatus(receiver, requestId = receiver.knownScope.request_id) {
  const purpose = 'bsre-receipt-status-v1';
  const timestamp = String(receiver.state.clock * 1000);
  const signature = createHmac('sha256', receiver.properties.HMAC_SECRET)
    .update(`${purpose}\n${timestamp}\n${requestId}`).digest('hex');
  return receiver.postWire(JSON.stringify({version: 1, purpose, request_id: requestId, timestamp, signature}));
}

function acceptedStatus({knownScope}) {
  return {status: 'ACCEPTED', request_id: knownScope.request_id, lead_id: knownScope.lead_id, event_id: knownScope.event_id};
}

function resetMailFields(row) {
  row.splice(column.status, 5, 'QUEUED', 0, '', '', '');
  row[column.started] = '';
}

function activeMarker(receiver, row, overrides = {}) {
  return JSON.stringify({
    version: 1,
    request_hash: hash(row[0]),
    lead_hash: hash(row[1]),
    row_hash: hash(JSON.stringify(row.slice(0, 6))),
    attempt: 1,
    started: new Date(receiver.state.clock * 1000).toISOString(),
    ...overrides,
  });
}

function assertHeldBeforeMailbox(receiver, results, marker) {
  for (const result of results) assert.deepEqual(result, held);
  assert.equal(receiver.remote.revision, 1);
  assert.equal(receiver.rows[1][column.status], 'QUEUED');
  assert.equal(receiver.properties[ACTIVE_MAIL_RESERVATION_KEY], marker);
  assert.equal(receiver.state.held, false);
  assert.equal(receiver.calls.some(({operation}) =>
    operation === 'mailbox.current_including_trash' || operation === 'runtime.advance_retirement'), false);
}

function assertAttested(result, operation) {
  assert.equal(result.statement.operation, operation);
  assert.equal(verify(null, Buffer.from(hash(result.statement)), TEST_PUBLIC, Buffer.from(result.signature, 'base64')), true);
  return result.statement.claims.result;
}

test('the composition pins both exact receiver inputs and preserves their bytes', () => {
  const actualDigest = '6055f30d7499c0a80fea43a04a570ea3bf7d2956108f53340a0f5fb98e90fa76';
  const boundedDigest = '1c328f10c8c547bfe468463b3798643cd6f118b96041d60430a8b8e542086ffb';
  assert.ok(Buffer.isBuffer(candidate));
  assert.notDeepEqual(candidate, actual);
  assert.notDeepEqual(candidate, bounded);
  assert.deepEqual(deriveReservedRetirementReceiver(actual, bounded), candidate);
  assert.throws(() => deriveReservedRetirementReceiver(Buffer.concat([actual, Buffer.from('\n')]), bounded));
  assert.throws(() => deriveReservedRetirementReceiver(actual, joined));
  assert.throws(() => deriveReservedRetirementReceiver(actual, Buffer.concat([bounded, Buffer.from('\n')])));
  assert.throws(() => deriveReservedRetirementReceiver(bounded, actual));
  assert.equal(createHash('sha256').update(actual).digest('hex'), actualDigest);
  assert.equal(createHash('sha256').update(bounded).digest('hex'), boundedDigest);
});

for (const [label, markerFor] of [
  ['matching request', (receiver, row) => activeMarker(receiver, row, {lead_hash: 'b'.repeat(64)})],
  ['matching lead', (receiver, row) => activeMarker(receiver, row, {request_hash: 'a'.repeat(64)})],
  ['malformed', () => '{"version":1}'],
]) {
  test(`a ${label} reservation holds valid inspect and retire after a worksheet reset`, () => {
    const receiver = reservedFixture();
    const target = receiver.rows[1];
    resetMailFields(target);
    const before = [...target];
    const marker = markerFor(receiver, target);
    receiver.properties[ACTIVE_MAIL_RESERVATION_KEY] = marker;

    const results = [receiver.control(), receiver.control('retire', retiredScope(receiver))];
    assertHeldBeforeMailbox(receiver, results, marker);
    assert.deepEqual(target, before);
    assert.equal(receiver.mail.length, 0);
  });
}

test('a reservation for an unrelated lead leaves the independently eligible target inspectable and retireable', () => {
  const receiver = reservedFixture();
  receiver.admit();
  const other = receiver.rows[2];
  const marker = activeMarker(receiver, other);
  receiver.properties[ACTIVE_MAIL_RESERVATION_KEY] = marker;

  assert.equal(assertAttested(receiver.control(), 'inspect').state, 'UNRETIRED');
  assertAttested(receiver.control('retire', retiredScope(receiver)), 'retire');
  assert.equal(receiver.rows[1][column.status], 'RETIRED_NO_COPY');
  assert.equal(other[column.status], 'QUEUED');
  assert.equal(receiver.properties[ACTIVE_MAIL_RESERVATION_KEY], marker);
  assert.equal(receiver.remote.revision, 2);
  assert.equal(receiver.mail.length, 0);
});

test('a conflicting reservation prevents fresh retirement readback for an already fenced row', () => {
  const receiver = reservedFixture();
  const readback = {scope: receiver.knownScope, cleanup: false, ticket: null};
  assertAttested(receiver.control('retire', retiredScope(receiver)), 'retire');
  assert.equal(assertAttested(receiver.control('readback', readback), 'readback').row_state, 'RETIRED');
  const row = receiver.rows[1];
  const original = [...row];
  const marker = activeMarker(receiver, row);
  receiver.properties[ACTIVE_MAIL_RESERVATION_KEY] = marker;

  const callsBefore = receiver.calls.length;
  assert.deepEqual(receiver.control('readback', readback), held);
  assert.equal(receiver.calls.slice(callsBefore).some(({operation}) => operation === 'mailbox.current_including_trash'), false);
  assert.equal(receiver.properties[ACTIVE_MAIL_RESERVATION_KEY], marker);
  assert.equal(receiver.remote.revision, 2);
  assert.deepEqual(row, original);
});

test('the reserved receiver cannot acknowledge or mail from a floor bound to the other source', () => {
  const inverseSource = createHash('sha256').update(actual).digest('hex');
  const receiver = reservedFixture({
    mutateResponse(response) {
      if (response.operation === 'runtime.current') response.result.source_hash = inverseSource;
    },
  });
  const carried = canonical({...receiver.floor(), source_hash: inverseSource});
  receiver.properties[receiver.context.ACTUAL_NO_COPY_FLOOR] = json(carried);
  receiver.metadata.splice(0, receiver.metadata.length, Object.keys(carried), Object.values(carried));
  const rows = structuredClone(receiver.rows);

  assert.deepEqual(signedStatus(receiver), unconfirmed);
  assert.throws(() => receiver.context.processLeadOutbox(), /NO_COPY_RUNTIME_UNVERIFIED/);
  assert.deepEqual(receiver.rows, rows);
  assert.equal(receiver.mail.length, 0);
  assert.equal(receiver.properties[ACTIVE_MAIL_RESERVATION_KEY], undefined);
  assert.equal(receiver.remote.revision, 1);
  assert.ok(receiver.calls.length >= 2);
  assert.ok(receiver.calls.every(call => call.operation === 'runtime.current'));
  assert.equal(receiver.state.held, false);
});

for (const enabled of [true, false]) {
  test(`a physical retirement without a property fence holds signed status in ${enabled ? 'operational' : 'default-OFF'} mode`, () => {
    const receiver = reservedFixture({enabled});
    const reads = [];
    const sheets = receiver.context.SpreadsheetApp;
    receiver.context.SpreadsheetApp = {...sheets, openById(id) {
      const book = sheets.openById(id);
      return {...book, getSheetByName(name) {
        const sheet = book.getSheetByName(name);
        if (name !== 'Google Ads Leads') return sheet;
        return {...sheet, getRange(...args) {
          reads.push(args);
          return sheet.getRange(...args);
        }};
      }};
    }};

    assert.deepEqual(signedStatus(receiver), acceptedStatus(receiver));
    reads.length = 0;
    receiver.rows[1][column.status] = 'RETIRED_NO_COPY';
    assert.equal(Object.keys(receiver.properties).some(key =>
      key === 'bsre.actual-no-copy.v1.' + receiver.knownScope.request_id
      || key === 'bsre.closed-no-copy.' + receiver.knownScope.request_id), false);
    assert.deepEqual(signedStatus(receiver), unconfirmed);
    assert.ok(reads.some(args => JSON.stringify(args) === '[2,1,1,7]'));
    assert.equal(reads.some(([row, , , width]) => row > 1 && width > 7), false);
    assert.equal(receiver.state.held, false);
    assert.equal(receiver.mail.length, 0);
  });
}

test('default-OFF retains legacy signed status and holds the operational controls', () => {
  const baseline = fixture({enabled: false});
  const receiver = reservedFixture({enabled: false});
  const before = receiver.rows.map(row => [...row]);
  assert.deepEqual(signedStatus(receiver), signedStatus(baseline));
  assert.deepEqual(signedStatus(receiver), acceptedStatus(receiver));
  assert.deepEqual(receiver.control(), baseline.control());
  assert.deepEqual(receiver.control(), held);
  assert.deepEqual(receiver.control('retire', retiredScope(receiver)), held);
  assert.deepEqual(receiver.calls, []);
  assert.deepEqual(receiver.rows, before);
  assert.equal(receiver.mail.length, 0);
});

test('a hosted-shaped receiver with retirement disabled holds original intake, status and delivery', () => {
  const receiver = reservedFixture({enabled: false});
  receiver.context.ScriptApp = Object.freeze({});
  receiver.properties.MAIL_ENABLED = 'true';
  const before = receiver.rows.map(row => [...row]);

  const lock = receiver.context.LockService.getScriptLock();
  lock.waitLock(1000);
  try {
    assert.throws(() => receiver.context.actualReceiverGate_(), /ISOLATED_LAB_ONLY/);
  } finally {
    lock.releaseLock();
  }
  const payload = receiver.payload();
  payload.started_at = receiver.state.clock * 1000 - 5000;
  assert.deepEqual(receiver.post(payload), {
    accepted: false, code: 'ACCEPTANCE_UNCERTAIN_RETRY_SAME_ID', retryable: true,
  });
  assert.deepEqual(signedStatus(receiver), unconfirmed);
  assert.throws(() => receiver.context.processLeadOutbox(), /ISOLATED_LAB_ONLY/);

  assert.deepEqual(receiver.rows, before);
  assert.deepEqual(receiver.calls, []);
  assert.equal(receiver.mail.length, 0);
  assert.equal(receiver.properties[ACTIVE_MAIL_RESERVATION_KEY], undefined);
  assert.equal(receiver.state.held, false);
});

test('PHP admission wire preserves an off-plan receipt through the exact enrolled receiver', () => {
  const descriptor = {
    contract: 'bsre-retention-admission-v1', mode: 'ENFORCED', generation: 'a'.repeat(64),
    activated_at: NOW - 2000, max_age_seconds: 900,
    audience: hash('https://receiver.example.invalid/enquiries'),
  };
  const receiver = reservedFixture({descriptor});
  receiver.context.ScriptApp = Object.freeze({});
  receiver.properties.MAIL_ENABLED = 'true';
  assert.equal(receiver.sourceHash, '9e77fc8432203b46e7f83f9482b3a5d02ca0dc8fd8944fe44fe7eb87eef9838b');
  assert.equal(receiver.properties.BSRE_RECEIVER_SOURCE_SHA256, candidateSource);
  assert.equal(JSON.parse(receiver.properties[receiver.context.ACTUAL_CONTROL_ACTIVATION]).source, candidateSource);
  assert.equal(JSON.parse(receiver.properties[receiver.context.ACTUAL_NO_COPY_FLOOR]).source_hash, candidateSource);

  const payload = {...receiver.payload(), role: 'off_plan', timeline: 'In 1–3 months',
    landing_page: 'https://blackswanrealestate.ae/enquire/off-plan/', started_at: NOW * 1000 - 5000,
  };
  const crossed = {...payload, request_id: receiver.payload().request_id};
  const expired = {...payload, request_id: receiver.payload().request_id};
  const body = JSON.stringify(payload);
  const cases = [
    {body, proof_request_id: payload.request_id, issued_at: NOW, wire_at: NOW},
    {body: JSON.stringify(crossed), proof_request_id: payload.request_id, issued_at: NOW, wire_at: NOW},
    {body: JSON.stringify(expired), proof_request_id: expired.request_id, issued_at: NOW - 900, wire_at: NOW},
    {body, proof_request_id: payload.request_id, issued_at: NOW, wire_at: NOW + 901},
  ];
  const script = fileURLToPath(new URL('./admission-wire.php', import.meta.url));
  const output = execFileSync(process.env.BSRE_ADMISSION_TEST_PHP || 'php', ['-n', script], {
    input: JSON.stringify({activated_at: descriptor.activated_at, cases}), encoding: 'utf8',
    timeout: 5000, maxBuffer: 32 * 1024, windowsHide: true,
  });
  const generated = JSON.parse(output);
  assert.deepEqual(generated.descriptor, descriptor);
  assert.deepEqual(generated.wires.map(wire => wire.body), cases.map(wire => wire.body));
  assert.ok(generated.wires.every(wire => wire.version === 1 && wire.admission && !JSON.parse(wire.body).admission));

  const [first, invalid, stale, late] = generated.wires;
  const post = wire => receiver.postWire(JSON.stringify(wire));
  const seedCount = receiver.rows.length;
  const denied = {accepted: false, code: 'ADMISSION_REQUIRED', retryable: false};
  assert.deepEqual(post(invalid), denied);
  assert.deepEqual(post(stale), denied);
  const {admission, ...legacy} = first;
  assert.deepEqual(post(legacy), denied);
  assert.equal(receiver.rows.length, seedCount);

  let arrival;
  receiver.context.MailApp.sendEmail = message => {
    receiver.mail.push(message);
    if (receiver.mail.length !== 1) return;
    arrival = {
      marker: receiver.properties[ACTIVE_MAIL_RESERVATION_KEY],
      lockReleased: !receiver.state.held,
      accepted: post(first),
      repeated: post(first),
      status: signedStatus(receiver, payload.request_id),
    };
  };
  assert.equal(receiver.context.processLeadOutbox().sent, 1);
  assert.ok(arrival.marker && arrival.lockReleased);
  assert.equal(arrival.accepted.accepted, true);
  assert.deepEqual(arrival.repeated, arrival.accepted);
  const receipt = {status: 'ACCEPTED', request_id: payload.request_id,
    lead_id: arrival.accepted.lead_id, event_id: arrival.accepted.event_id};
  assert.deepEqual(arrival.status, receipt);
  assert.equal(receiver.rows.length, seedCount + 1);
  receiver.state.clock += 901;
  assert.deepEqual(post(late), arrival.accepted);
  assert.equal(receiver.rows.length, seedCount + 1);
  assert.equal(receiver.context.processLeadOutbox().sent, 1);
  const row = receiver.rows.at(-1);
  assert.equal(row.length, 26);
  assert.deepEqual(row.slice(0, 3), [receipt.request_id, receipt.lead_id, receipt.event_id]);
  assert.equal(row[column.status], 'SENT');
  assert.equal(row[column.attempt], 1);
  assert.equal(receiver.mail.filter(message => message.subject.endsWith(receipt.lead_id) &&
    message.body.includes(`Event ID: ${receipt.event_id}\n`)).length, 1);
  assert.deepEqual(signedStatus(receiver, payload.request_id), receipt);
  assert.equal(receiver.context.processLeadOutbox().sent, 0);
  assert.equal(receiver.properties[ACTIVE_MAIL_RESERVATION_KEY], undefined);
  assert.equal(receiver.state.held, false);
});

test('a bounded mock send holds operational retirement across a direct worksheet reset', () => {
  const receiver = reservedFixture();
  const reservationReads = [];
  const getProperties = receiver.context.PropertiesService.getScriptProperties;
  receiver.context.PropertiesService.getScriptProperties = () => {
    const properties = getProperties();
    return {...properties, getProperty(key) {
      if (key === ACTIVE_MAIL_RESERVATION_KEY) reservationReads.push(receiver.state.held);
      return properties.getProperty(key);
    }};
  };
  let during;
  receiver.context.MailApp.sendEmail = message => {
    receiver.mail.push(message);
    const marker = receiver.properties[ACTIVE_MAIL_RESERVATION_KEY];
    const lockedAtSend = receiver.state.held;
    const startedRow = receiver.rows[1].slice();
    resetMailFields(receiver.rows[1]);
    const startReads = reservationReads.length;
    const results = [receiver.control(), receiver.control('retire', retiredScope(receiver))];
    during = {marker, lockedAtSend, startedRow, results, reads: reservationReads.slice(startReads)};
  };

  const result = receiver.context.processLeadOutbox();
  assert.deepEqual({...result}, {sent: 0, reconciliation_required: true});
  assert.equal(receiver.mail.length, 1);
  assert.equal(during.lockedAtSend, false);
  assert.equal(during.startedRow[column.status], 'SENDING');
  assert.equal(during.startedRow[column.attempt], 1);
  assert.ok(during.marker);
  assert.equal(JSON.parse(during.marker).request_hash, hash(receiver.knownScope.request_id));
  assert.equal(JSON.parse(during.marker).lead_hash, hash(receiver.knownScope.lead_id));
  assert.ok(during.reads.length >= 2);
  assert.ok(during.reads.every(Boolean));
  assertHeldBeforeMailbox(receiver, during.results, during.marker);
  assert.deepEqual({...receiver.context.processLeadOutbox()}, {busy: true});
  assert.equal(receiver.mail.length, 1);
});
