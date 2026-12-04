import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import { createContext, runInContext } from 'node:vm';

const receiver = readFileSync(new URL('../../staging-lab/fixtures/receiver-v2/Code.gs', import.meta.url), 'utf8');
const inspector = readFileSync(new URL('./inspect.gs', import.meta.url), 'utf8');
const workbookId = 'synthetic-receiver-opening-workbook';
const workbookDigest = createHash('sha256').update(workbookId, 'utf8').digest('hex');
const privateDetail = 'synthetic-provider-private-detail';
const observationStart = Date.parse('2026-12-04T06:00:00.000Z');
const past = '2026-12-04T05:59:00.000Z';
const future = '2026-12-04T06:10:00.000Z';
const emptyQueue = {
  due_queued: 0,
  due_retry_wait: 0,
  scheduled_future: 0,
  invalid_schedule: 0,
  sending: 0,
  ambiguous: 0,
  needs_review: 0,
  recorded_sent: 0,
  unclassified: 0,
};

function fixture({ before = [], after = before, quota = 345, mail = 'true', badHeader = false, recipient } = {}) {
  const trace = [];
  const logs = [];
  const forbidden = [];
  const propertyReads = [];
  const ranges = [];
  let ticks = 0;
  let projection = 0;
  let currentRows = before;
  const record = (label, value) => trace.push({ label, value });
  const deny = (label) => () => {
    forbidden.push(label);
    throw new Error(privateDetail);
  };
  const nextTime = () => {
    const time = observationStart + ticks++;
    record('clock', new Date(time).toISOString());
    return time;
  };
  class FixtureDate extends Date {
    constructor(...args) {
      super(...(args.length ? args : [nextTime()]));
    }

    static now() {
      return nextTime();
    }
  }

  const sheet = {
    getLastRow() {
      currentRows = projection++ === 0 ? before : after;
      record('last-row', currentRows.length + 1);
      return currentRows.length + 1;
    },
    getRange(...coordinates) {
      ranges.push(coordinates);
      if (coordinates.join(',') === '1,1,1,26') {
        return {
          getValues() {
            record('header');
            const header = Array.from(context.LEAD_HEADERS);
            return [badHeader ? header.toSpliced(6, 1, privateDetail) : header];
          },
          setValues: deny('header write'),
        };
      }
      assert.deepEqual(coordinates, [2, 7, currentRows.length, 3]);
      assert.ok(currentRows.length > 0, 'The header-only sheet should never request a zero-row range');
      return {
        getValues() {
          record('queue');
          return currentRows.map(([status, attempts, next]) => [
            status, attempts, next instanceof Date ? new FixtureDate(next.valueOf()) : next,
          ]);
        },
        setValues: deny('queue write'),
      };
    },
    getDataRange: deny('broad sheet read'),
    appendRow: deny('append row'),
    setFrozenRows: deny('set frozen rows'),
  };
  const context = createContext({
    Date: FixtureDate,
    PropertiesService: {
      getScriptProperties: () => ({
        getProperty(key) {
          propertyReads.push(key);
          if (key === 'LEAD_SHEET_ID') return workbookId;
          if (key === 'MAIL_ENABLED') return mail;
          return deny('unapproved property read')();
        },
        getProperties: deny('read all properties'),
        setProperty: deny('property write'),
      }),
    },
    SpreadsheetApp: {
      openById(id) {
        record('open workbook');
        assert.equal(id, workbookId);
        return {
          getSheetByName(tab) {
            assert.equal(tab, 'Google Ads Leads');
            return sheet;
          },
          insertSheet: deny('insert sheet'),
        };
      },
      flush: deny('flush sheet'),
    },
    MailApp: {
      getRemainingDailyQuota() {
        record('quota');
        if (quota instanceof Error) throw quota;
        return quota;
      },
      sendEmail: deny('send email'),
    },
    LockService: { getScriptLock: deny('acquire lock') },
    UrlFetchApp: { fetch: deny('network') },
    Utilities: {
      DigestAlgorithm: { SHA_256: 'SHA_256' },
      Charset: { UTF_8: 'UTF_8' },
      computeDigest(algorithm, value, charset) {
        assert.equal(algorithm, 'SHA_256');
        assert.equal(value, workbookId);
        assert.equal(charset, 'UTF_8');
        record('digest');
        return [...createHash('sha256').update(value, 'utf8').digest()].map((byte) => byte > 127 ? byte - 256 : byte);
      },
    },
    console: {
      log: (...items) => logs.push(items),
      error: deny('error log'),
      warn: deny('warning log'),
    },
  });
  runInContext(receiver, context, { filename: 'receiver-v2/Code.gs', timeout: 1000 });
  if (recipient !== undefined) context.LEAD_RECIPIENT = recipient;
  runInContext(inspector, context, { filename: 'inspect.gs', timeout: 1000 });
  return {
    trace, logs, forbidden, propertyReads, ranges,
    invoke: () => runInContext('inspectBsreReceiverOpeningWindow()', context, { timeout: 1000 }),
  };
}

function observation(state) {
  state.invoke();
  assert.deepEqual(state.forbidden, []);
  assert.deepEqual([...state.propertyReads].sort(), ['LEAD_SHEET_ID', 'MAIL_ENABLED']);
  assert.equal(state.logs.length, 1);
  assert.equal(state.logs[0].length, 1);
  const [output] = state.logs[0];
  assert.equal(typeof output, 'string');
  assert.ok(!output.includes(workbookId));
  assert.ok(!output.includes(privateDetail));
  assert.equal(state.trace.filter(({ label }) => label === 'quota').length, 1);
  return JSON.parse(output);
}

function assertError(state) {
  assert.throws(state.invoke, (error) => {
    assert.equal(error.name, 'Error');
    assert.equal(error.message, 'Receiver opening observation unavailable');
    assert.equal(error.cause, undefined);
    assert.ok(!error.stack.includes(privateDetail));
    assert.ok(!error.stack.includes(workbookId));
    return true;
  });
  assert.deepEqual(state.logs, []);
  assert.deepEqual(state.forbidden, []);
}

test('loading the exact receiver and editor script makes no service calls or writes', () => {
  const state = fixture();
  for (const events of [state.trace, state.logs, state.forbidden, state.propertyReads, state.ranges]) {
    assert.deepEqual(events, []);
  }
});

test('reads only queue columns around one quota read and reports aggregate due and held states', () => {
  const rows = [
    ['QUEUED', 0, ''],
    ['QUEUED', 1, past],
    ['RETRY_WAIT', 2, new Date(past)],
    ['RETRY_WAIT', 1, new Date(future)],
    ['QUEUED', 2, future],
    ['QUEUED', 1, privateDetail],
    ['RETRY_WAIT', 0, 'not-an-iso-date'],
    ['SENDING', 4, ''],
    ['AMBIGUOUS', 5, ''],
    ['NEEDS_REVIEW', 1, ''],
    ['SENT', 1, ''],
    [privateDetail, 0, ''],
  ];
  const state = fixture({ before: rows });
  const logged = observation(state);
  assert.deepEqual(state.ranges, [[1, 1, 1, 26], [2, 7, rows.length, 3], [2, 7, rows.length, 3]]);
  const firstQueue = state.trace.findIndex(({ label }) => label === 'queue');
  const lastQueue = state.trace.findLastIndex(({ label }) => label === 'queue');
  const quotaRead = state.trace.findIndex(({ label }) => label === 'quota');
  const timestampEvent = (key) => state.trace.findIndex(({ label, value }) => label === 'clock' && value === logged[key]);
  assert.equal(timestampEvent('observation_started_at_utc'), 0);
  assert.ok(firstQueue < timestampEvent('quota_read_started_at_utc'));
  assert.ok(timestampEvent('quota_read_started_at_utc') < quotaRead);
  assert.ok(quotaRead < timestampEvent('quota_read_finished_at_utc'));
  assert.ok(timestampEvent('quota_read_finished_at_utc') < lastQueue);
  assert.ok(lastQueue < timestampEvent('observation_finished_at_utc'));
  assert.deepEqual(logged, {
    schema: 'bsre.offplan.receiver-opening-window.v1',
    workbook_sha256: workbookDigest,
    observation_started_at_utc: new Date(observationStart).toISOString(),
    quota_read_started_at_utc: logged.quota_read_started_at_utc,
    quota_read_finished_at_utc: logged.quota_read_finished_at_utc,
    observation_finished_at_utc: logged.observation_finished_at_utc,
    remaining_recipient_slots: 345,
    mail_enabled: true,
    projected_reads_match: true,
    queue: {
      due_queued: 2,
      due_retry_wait: 1,
      scheduled_future: 2,
      invalid_schedule: 2,
      sending: 1,
      ambiguous: 1,
      needs_review: 1,
      recorded_sent: 1,
      unclassified: 1,
    },
  });
});

test('a header-only sheet records stable zero carry-in without opening row ranges', () => {
  const state = fixture({ mail: 'false', quota: 0 });
  const logged = observation(state);
  assert.equal(logged.mail_enabled, false);
  assert.equal(logged.remaining_recipient_slots, 0);
  assert.equal(logged.projected_reads_match, true);
  assert.deepEqual(logged.queue, emptyQueue);
  assert.deepEqual(state.ranges, [[1, 1, 1, 26]]);
  assert.deepEqual(state.trace.filter(({ label }) => label === 'last-row').map(({ value }) => value), [1, 1]);
});

for (const [label, after] of [
  ['status changes', [['SENDING', 0, '']]],
  ['attempt count changes without changing bucket', [['QUEUED', 1, '']]],
  ['another queued row appears', [['QUEUED', 0, ''], ['QUEUED', 0, '']]],
]) {
  test(`withholds the queue when ${label} around the quota read`, () => {
    const state = fixture({ before: [['QUEUED', 0, '']], after });
    const logged = observation(state);
    assert.equal(logged.remaining_recipient_slots, 345);
    assert.equal(logged.projected_reads_match, false);
    assert.equal(logged.queue, null);
    assert.deepEqual(state.ranges, [[1, 1, 1, 26], [2, 7, 1, 3], [2, 7, after.length, 3]]);
  });
}

test('withholds the queue when a Date cell changes to text for the same scheduled instant', () => {
  const state = fixture({
    before: [['RETRY_WAIT', 2, new Date(past)]],
    after: [['RETRY_WAIT', 2, past]],
  });
  const logged = observation(state);
  assert.equal(logged.projected_reads_match, false);
  assert.equal(logged.queue, null);
});

test('a mismatched native header holds before reading queue cells or quota', () => {
  const state = fixture({ before: [['QUEUED', 0, '']], badHeader: true });
  assertError(state);
  assert.deepEqual(state.ranges, [[1, 1, 1, 26]]);
  assert.equal(state.trace.some(({ label }) => label === 'quota'), false);
});

test('a different configured recipient holds before opening the workbook or reading quota', () => {
  const state = fixture({ recipient: `${privateDetail}@example.invalid` });
  assertError(state);
  assert.deepEqual(state.ranges, []);
  assert.equal(state.trace.some(({ label }) => label === 'open workbook' || label === 'quota'), false);
});

test('invalid quota values and provider failures return a generic error without publishing an observation', () => {
  for (const quota of [-1, 0.5, NaN, Infinity, '345', null, Number.MAX_SAFE_INTEGER + 1, new Error(privateDetail)]) {
    const state = fixture({ before: [['QUEUED', 0, '']], quota });
    assertError(state);
    assert.equal(state.trace.filter(({ label }) => label === 'quota').length, 1);
  }
});
