/* Local synthetic checks. Usage: node test_contact_candidate.cjs FORWARD_DIRECTORY [RECOVERY_DIRECTORY [ORIGINAL_DIRECTORY]] */
'use strict';

const assert = require('node:assert/strict');
const { createHash } = require('node:crypto');
const { readFileSync } = require('node:fs');
const { join } = require('node:path');
const { test } = require('node:test');
const vm = require('node:vm');

const [directory, recoveryDirectory, originalDirectory, extra] = process.argv.slice(2);
assert.ok(directory && extra === undefined, 'Pass the forward directory, then optional recovery and original directories');
const load = (name, from = directory) => readFileSync(join(from, name), 'utf8');
const source = load('Code.gs');
const html = load('Index.html');
const headersAt = from => load('journal.headers.tsv', from).trimEnd().split('\t');
const journalHeaders = headersAt(directory);
const legacyHeaders = [
  'journal_id', 'request_id', 'request_body_sha256', 'assignment_id', 'assignment_version', 'lead_id',
  'actor_staff_id', 'recorded_at_utc', 'entry_type', 'occurred_at_utc', 'contact_result',
  'qualification_status', 'qualification_reason', 'contact_confirmed', 'budget_inventory_fit_confirmed',
  'timeline_confirmed', 'authority_confirmed', 'possible_duplicate_assignment_id', 'next_action',
  'next_action_at_utc', 'closed_at_utc', 'closure_outcome', 'source_evidence_reference',
  'staff_notes', 'corrects_journal_id',
];
const owner = 'synthetic-owner@example.invalid';
const staff = 'synthetic-staff@example.invalid';
const staffId = 'SYNTHETIC_STAFF';
const assignmentId = 'SYNTHETIC_ASSIGNMENT';
const workbookId = 'SYNTHETIC_WORKBOOK_ONLY';
const now = '2026-12-03T12:00:00Z';
const uuid = index => `00000000-0000-4000-8000-${String(index).padStart(12, '0')}`;
const digest = value => createHash('sha256').update(value, 'utf8').digest('hex');
const plain = value => JSON.parse(JSON.stringify(value));

function server(initialSource = source, initialHeaders = journalHeaders) {
  const cache = new Map();
  const journal = [[...initialHeaders]];
  const assignments = [];
  const state = { active: staff, locked: false, loseAcknowledgement: false };
  let nextUuid = 100;
  class FixedDate extends Date {
    constructor(...args) { super(...(args.length ? args : [now])); }
    static now() { return Date.parse(now); }
  }
  function makeSheet(name, rows) {
    return {
      getName: () => name,
      getLastRow: () => rows.length,
      getLastColumn: () => rows[0].length,
      getRange(row, column, height, width) {
        const grid = getCell => Array.from({ length: height }, (_, y) =>
          Array.from({ length: width }, (_, x) => getCell(y, x)));
        const getValues = () => grid((y, x) => rows[row + y - 1]?.[column + x - 1] ?? '');
        return {
          getValues,
          getFormulas: () => grid(() => ''),
          setValues(values) {
            assert.ok(state.locked);
            assert.equal(rows, journal);
            assert.deepEqual([row, column, height, width], [rows.length + 1, 1, 1, journal[0].length]);
            rows.push(plain(values[0]));
          },
          createTextFinder(value) {
            return {
              matchEntireCell: function () { return this; },
              matchCase: function () { return this; },
              useRegularExpression: function () { return this; },
              findAll: () => getValues().flatMap(([cell], index) =>
                cell === value ? [{ getRow: () => row + index }] : []),
            };
          },
        };
      },
    };
  }
  const sheets = [makeSheet('Staff assignments', assignments), makeSheet('Staff decision journal', journal)];
  const properties = {
    BSRE_STAFF_ENABLED: 'true', BSRE_STAFF_BOOK_ID: workbookId, BSRE_STAFF_SETUP_REVIEW: 'SYNTHETIC_REVIEW',
  };
  const bindings = {
    Date: FixedDate,
    PropertiesService: { getScriptProperties: () => ({ getProperty: key => properties[key] ?? null }) },
    Session: {
      getEffectiveUser: () => ({ getEmail: () => owner }),
      getActiveUser: () => ({ getEmail: () => state.active }),
    },
    SpreadsheetApp: {
      openById(id) {
        assert.equal(id, workbookId);
        return { getSheets: () => sheets, getSheetByName: name => sheets.find(sheet => sheet.getName() === name) };
      },
      flush() {
        if (!state.loseAcknowledgement) return;
        state.loseAcknowledgement = false;
        throw new Error('Synthetic lost acknowledgement');
      },
    },
    LockService: { getScriptLock: () => ({
      tryLock() { assert.equal(state.locked, false); state.locked = true; return true; },
      releaseLock() { assert.ok(state.locked); state.locked = false; },
    }) },
    CacheService: { getScriptCache: () => ({ put: (key, value) => cache.set(key, value), get: key => cache.get(key) }) },
    Utilities: {
      getUuid: () => uuid(nextUuid++), DigestAlgorithm: { SHA_256: 'sha256' }, Charset: { UTF_8: 'utf8' },
      computeDigest: (algorithm, value, encoding) =>
        Array.from(createHash(algorithm).update(value, encoding).digest(), byte => byte > 127 ? byte - 256 : byte),
    },
  };
  function activate(code, headers) {
    const runtime = vm.createContext({ ...bindings });
    vm.runInContext(code, runtime, { filename: 'Code.gs', timeout: 2000 });
    runtime.STAFF_OWNER_ = owner;
    runtime.STAFF_EMAIL_ = staff;
    runtime.STAFF_ID_ = staffId;
    assert.deepEqual(Array.from(runtime.JOURNAL_HEADERS_), headers);
    return runtime;
  }
  const runtime = activate(initialSource, initialHeaders);
  const assignment = {
    assignment_id: assignmentId, assignment_version: 1, assignment_status: 'ACTIVE',
    lead_id: `BSRE-${uuid(50)}`, assigned_staff_id: staffId, role: 'off_plan', contact_consent: true,
    accepted_at_utc: '2026-12-03T05:00:00Z', projected_at_utc: '2026-12-03T06:00:00Z',
    expires_at_utc: '2026-12-04T12:00:00Z', name: 'Synthetic case', phone: '0000000',
  };
  const fields = Array.from(runtime.ASSIGNMENT_HEADERS_);
  assignments.push(fields, fields.map(field => assignment[field] ?? ''));
  const list = runtime.getStaffAssignments(0);
  assert.equal(list.ok, true, list.code);
  assert.equal(list.items.length, 1);
  assert.equal(list.items[0].assignment_id, assignmentId);
  return {
    runtime, journal, state, activate,
    envelope(body, index = 1) {
      return { request_id: uuid(index), csrf_token: list.csrf_token, body_json: JSON.stringify(body) };
    },
    setAssignment(field, value) { assignments[1][fields.indexOf(field)] = value; },
  };
}

function body(overrides = {}) {
  return {
    assignment_id: assignmentId, assignment_version: 1,
    ...Object.fromEntries(legacyHeaders.slice(8).map(field => [field, null])),
    entry_type: 'CONTACT_ATTEMPT', occurred_at_utc: '2026-12-03T07:00:00Z', contact_result: 'NO_ANSWER',
    ...overrides,
  };
}

function reject(result, code) {
  assert.equal(result.ok, false);
  assert.equal(result.outcome, 'REJECTED');
  if (code) assert.equal(result.code, code);
}

function journalRow(data) {
  return Object.fromEntries(journalHeaders.map((header, index) => [header, data[index]]));
}

test('journal appends one channel column and typed contact saves remain proposals', () => {
  assert.deepEqual(journalHeaders, [...legacyHeaders, 'contact_channel']);
  const h = server();
  for (const [index, channel] of ['phone', 'whatsapp', 'email'].entries()) {
    const completion = index === 1 ? { entry_type: 'CONTACT_COMPLETED', contact_result: 'REACHED', contact_confirmed: true } : {};
    const reference = index === 2 ? 'A'.repeat(128) : `SYNTHETIC:REF_${index}`;
    const envelope = h.envelope(body({ ...completion, contact_channel: channel, source_evidence_reference: reference }), index + 1);
    const result = h.runtime.submitStaffEntry(envelope);
    assert.equal(result.ok, true, result.code);
    assert.deepEqual(Object.keys(result.receipt).sort(), ['assignment_id', 'journal_id', 'recorded_at_utc', 'request_id', 'state']);
    assert.equal(result.receipt.state, 'RECORDED_FOR_OWNER_REVIEW');
    const row = journalRow(h.journal[index + 1]);
    assert.equal(row.request_body_sha256, digest(envelope.body_json));
    assert.equal(row.entry_type, completion.entry_type ?? 'CONTACT_ATTEMPT');
    assert.equal(row.contact_confirmed, completion.contact_confirmed ?? '');
    assert.equal(row.contact_channel, channel);
    assert.equal(row.source_evidence_reference, reference);
    assert.equal(row.qualification_status, '');
    if (index === 0) {
      assert.deepEqual(plain(h.runtime.submitStaffEntry(envelope)), plain(result));
      reject(h.runtime.submitStaffEntry({
        ...envelope, body_json: JSON.stringify({ ...JSON.parse(envelope.body_json), contact_channel: 'email' }),
      }), 'REQUEST_CONFLICT');
    }
  }
  assert.equal(h.journal.length, 4);
});

test('typed contact requires an allowed channel and bounded opaque evidence', () => {
  const h = server();
  const typed = { contact_channel: 'phone', source_evidence_reference: 'SYNTHETIC:REF' };
  for (const overrides of [
    { contact_channel: null }, { contact_channel: 'sms' }, { contact_channel: 'Phone' },
    { source_evidence_reference: null }, { source_evidence_reference: '' },
    { source_evidence_reference: 'A'.repeat(129) }, { source_evidence_reference: '-FORMULA' },
    { source_evidence_reference: 'https://example.invalid/fixture' },
    { source_evidence_reference: 'synthetic@example.invalid' },
  ]) {
    reject(h.runtime.submitStaffEntry(h.envelope(body({ ...typed, ...overrides }))));
  }
  assert.equal(h.journal.length, 1);
});

test('the new handler holds on the legacy worksheet header without writing', () => {
  const h = server();
  h.journal[0].pop();
  const contact = body({ contact_channel: 'phone', source_evidence_reference: 'SYNTHETIC:REF' });
  reject(h.runtime.submitStaffEntry(h.envelope(contact)), 'SCHEMA_REVIEW_REQUIRED');
  assert.equal(h.journal.length, 1);
});

test('legacy retry uses exact original bytes, leaves channel empty, and rechecks access', () => {
  const h = server();
  const request = h.envelope(body());
  h.state.loseAcknowledgement = true;
  const uncertain = h.runtime.submitStaffEntry(request);
  assert.equal(uncertain.outcome, 'UNKNOWN');
  const row = journalRow(h.journal[1]);
  assert.equal(row.contact_channel, '');
  assert.equal(row.source_evidence_reference, '');
  assert.equal(row.request_body_sha256, digest(request.body_json));
  const retry = h.runtime.submitStaffEntry(request);
  assert.equal(retry.ok, true, retry.code);
  assert.equal(retry.receipt.journal_id, row.journal_id);
  assert.equal(retry.receipt.state, 'RECORDED_FOR_OWNER_REVIEW');
  h.journal[1].pop(); // The worksheet migration leaves trailing cells empty on existing rows.
  assert.deepEqual(plain(h.runtime.submitStaffEntry(request)), plain(retry));
  reject(h.runtime.submitStaffEntry({ ...request, body_json: `${request.body_json} ` }), 'REQUEST_CONFLICT');
  h.state.active = owner;
  reject(h.runtime.submitStaffEntry(request), 'ACCESS_DENIED');
  h.state.active = staff;
  h.setAssignment('assignment_version', 2);
  reject(h.runtime.getStaffAssignment(assignmentId, 1), 'ASSIGNMENT_UNAVAILABLE');
  reject(h.runtime.submitStaffEntry(request), 'ASSIGNMENT_UNAVAILABLE');
  assert.equal(h.journal.length, 2);
});

if (recoveryDirectory) {
  test('recovery keeps original and typed receipts on the migrated journal through forward reopening', () => {
    assert.deepEqual(headersAt(recoveryDirectory), journalHeaders);
    if (originalDirectory) {
      assert.deepEqual(headersAt(originalDirectory), legacyHeaders);
      assert.deepEqual(readFileSync(join(recoveryDirectory, 'Index.html')), readFileSync(join(originalDirectory, 'Index.html')));
    }
    const h = originalDirectory ? server(load('Code.gs', originalDirectory), legacyHeaders) : server();
    const legacy = h.envelope(body());
    const legacyReceipt = plain(h.runtime.submitStaffEntry(legacy));
    assert.equal(legacyReceipt.ok, true, legacyReceipt.code);
    const legacyRow = plain(h.journal[1]);
    if (originalDirectory) h.journal[0].push('contact_channel');
    assert.deepEqual(h.journal[0], journalHeaders);
    assert.deepEqual(h.journal[1], legacyRow);

    const forward = h.activate(source, journalHeaders);
    const typed = body({ contact_channel: 'whatsapp', source_evidence_reference: 'SYNTHETIC:RECOVERY' });
    const pending = h.envelope(typed, 2);
    h.state.loseAcknowledgement = true;
    assert.equal(forward.submitStaffEntry(pending).outcome, 'UNKNOWN');
    const typedRow = journalRow(h.journal[2]);
    assert.equal(typedRow.request_body_sha256, digest(pending.body_json));
    assert.equal(typedRow.contact_channel, 'whatsapp');
    const beforeRecovery = plain(h.journal);

    const recovery = h.activate(load('Code.gs', recoveryDirectory), journalHeaders);
    const typedReceipt = plain(recovery.submitStaffEntry(pending));
    assert.equal(typedReceipt.ok, true, typedReceipt.code);
    assert.equal(typedReceipt.receipt.journal_id, typedRow.journal_id);
    assert.deepEqual(plain(recovery.submitStaffEntry(legacy)), legacyReceipt);
    reject(recovery.submitStaffEntry({ ...pending, body_json: `${pending.body_json} ` }), 'REQUEST_CONFLICT');
    reject(recovery.submitStaffEntry(h.envelope(typed, 3)), 'CONTACT_RECOVERY_REVIEW_REQUIRED');
    h.setAssignment('assignment_version', 2);
    reject(recovery.submitStaffEntry(pending), 'ASSIGNMENT_UNAVAILABLE');
    h.setAssignment('assignment_version', 1);
    assert.deepEqual(h.journal, beforeRecovery);

    const newLegacy = h.envelope(body({ contact_result: 'INVALID_CONTACT' }), 4);
    const newLegacyReceipt = plain(recovery.submitStaffEntry(newLegacy));
    assert.equal(newLegacyReceipt.ok, true, newLegacyReceipt.code);
    assert.equal(journalRow(h.journal[3]).contact_channel, '');
    assert.deepEqual(h.journal.slice(0, 3), beforeRecovery);
    const beforeReopening = plain(h.journal);
    const reopened = h.activate(source, journalHeaders);
    assert.deepEqual(plain(reopened.submitStaffEntry(legacy)), legacyReceipt);
    assert.deepEqual(plain(reopened.submitStaffEntry(pending)), typedReceipt);
    assert.deepEqual(plain(reopened.submitStaffEntry(newLegacy)), newLegacyReceipt);
    assert.deepEqual(h.journal, beforeReopening);
    assert.equal(reopened.submitStaffEntry(h.envelope(typed, 3)).ok, true);
    assert.deepEqual(h.journal.slice(0, 4), beforeReopening);
    assert.equal(h.journal.length, 5);
  });
}

test('noncontact proposals require a null channel and retain their evidence contract', () => {
  const h = server();
  const qualification = body({
    entry_type: 'QUALIFICATION_PROPOSAL', contact_result: null, qualification_status: 'PENDING_FIT',
    qualification_reason: 'Synthetic pending evidence', source_evidence_reference: 'A'.repeat(150), contact_channel: null,
  });
  reject(h.runtime.submitStaffEntry(h.envelope({ ...qualification, contact_channel: 'phone' })));
  const result = h.runtime.submitStaffEntry(h.envelope(qualification));
  assert.equal(result.ok, true, result.code);
  const row = journalRow(h.journal[1]);
  assert.equal(row.contact_channel, '');
  assert.equal(row.source_evidence_reference, qualification.source_evidence_reference);
});

test('client displays the exact channel choices and emits channel only for contact entries', () => {
  const selector = html.match(/<select\b[^>]*\bid="contactChannel"[^>]*>([\s\S]*?)<\/select>/i);
  assert.ok(selector, 'Missing contact channel selector');
  assert.deepEqual([...selector[1].matchAll(/<option\b[^>]*\bvalue="([^"]*)"/gi)].map(match => match[1]),
    ['', 'phone', 'whatsapp', 'email']);
  const nodes = new Map();
  function node(id) {
    if (!nodes.has(id)) nodes.set(id, { value: '', addEventListener() {} });
    return nodes.get(id);
  }
  const rpc = { withSuccessHandler: () => rpc, withFailureHandler: () => rpc, getStaffAssignments() {} };
  const runtime = vm.createContext({
    document: { getElementById: node }, google: { script: { run: rpc } }, window: { addEventListener() {} },
    fixtureAssignment: { assignment_id: assignmentId, assignment_version: 1 },
  });
  const script = html.match(/<script>([\s\S]*?)<\/script>/i);
  assert.ok(script, 'Missing inline client script');
  vm.runInContext(script[1], runtime, { filename: 'Index.html inline script', timeout: 2000 });
  vm.runInContext('active = fixtureAssignment;', runtime);
  node('occurred').value = '2026-12-03T11:00:00';
  node('contactResult').value = 'NO_ANSWER';
  node('contactChannel').value = 'whatsapp';
  node('evidence').value = 'SYNTHETIC:REF';
  for (const entryType of ['CONTACT_ATTEMPT', 'CONTACT_COMPLETED', 'QUALIFICATION_PROPOSAL']) {
    const isContact = entryType.startsWith('CONTACT_');
    node('entryType').value = entryType;
    runtime.sections();
    assert.equal(node('contactSection').hidden, !isContact);
    assert.equal(node('contactChannel').required, isContact);
    assert.equal(node('evidence').required, true);
    assert.equal(node('evidence').maxLength, isContact ? 128 : 150);
    const payload = runtime.buildBody();
    assert.equal(payload.contact_channel, isContact ? 'whatsapp' : null);
    assert.equal(payload.source_evidence_reference, 'SYNTHETIC:REF');
  }
});
