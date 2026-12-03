import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import { createContext, runInContext } from 'node:vm';

const source = readFileSync(new URL('./inspect.gs', import.meta.url), 'utf8');
const observedAt = '2026-12-02T06:00:00.000Z';
const unavailable = 'Receiver recipient quota unavailable';

function loadInspector(getRemainingDailyQuota) {
  const calls = { quota: 0, clock: 0 };
  const logs = [];
  const context = createContext({
    MailApp: Object.freeze({
      getRemainingDailyQuota() {
        calls.quota++;
        return getRemainingDailyQuota();
      },
    }),
    Date: class extends Date {
      constructor() {
        calls.clock++;
        super(observedAt);
      }

      static now() {
        calls.clock++;
        return Date.parse(observedAt);
      }
    },
    console: Object.freeze({ log: (...args) => logs.push(args) }),
  });

  runInContext(source, context, { filename: 'inspect.gs', timeout: 1000 });
  return {
    calls,
    logs,
    invoke: () => runInContext('inspectBsreReceiverMailQuota()', context, { timeout: 1000 }),
  };
}

function checkUnavailable(error) {
  assert.equal(error.name, 'Error');
  assert.equal(error.message, unavailable);
  assert.equal(error.cause, undefined);
  return true;
}

test('loading the editor script makes no service calls and logs nothing', () => {
  const { calls, logs } = loadInspector(() => assert.fail('quota called during load'));
  assert.deepEqual(calls, { quota: 0, clock: 0 });
  assert.deepEqual(logs, []);
});

for (const remaining of [0, 345]) {
  test(`logs one exact quota observation for ${remaining} recipient slots`, () => {
    const { calls, logs, invoke } = loadInspector(() => remaining);
    invoke();

    assert.equal(calls.quota, 1);
    assert.equal(logs.length, 1);
    assert.equal(logs[0].length, 1);
    assert.equal(typeof logs[0][0], 'string');
    assert.deepEqual(JSON.parse(logs[0][0]), {
      schema: 'bsre.offplan.receiver-mail-quota.v1',
      observed_at_utc: observedAt,
      remaining_recipient_slots: remaining,
    });
  });
}

test('invalid quota results produce one generic error and no observation', () => {
  for (const invalid of [-1, 0.5, NaN, Infinity, Number.MAX_SAFE_INTEGER + 1, '345', null, undefined]) {
    const { calls, logs, invoke } = loadInspector(() => invalid);
    assert.throws(invoke, checkUnavailable);
    assert.equal(calls.quota, 1);
    assert.deepEqual(logs, []);
  }
});

test('a provider exception never exposes its private details', () => {
  const privateDetail = 'Synthetic provider account detail';
  const { calls, logs, invoke } = loadInspector(() => {
    throw new Error(privateDetail);
  });
  assert.throws(invoke, (error) => {
    assert.doesNotMatch(error.stack, new RegExp(privateDetail));
    return checkUnavailable(error);
  });
  assert.equal(calls.quota, 1);
  assert.deepEqual(logs, []);
});
