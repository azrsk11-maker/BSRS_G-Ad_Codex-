import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {test} from 'node:test';
import {lab} from '../../staging-lab/receiver-lab.mjs';
import {deriveSixAttemptReceiver} from './derive.mjs';

const versionTwo = readFileSync(new URL('../../staging-lab/fixtures/receiver-v2/Code.gs', import.meta.url));
const candidate = deriveSixAttemptReceiver(versionTwo);

function seed(l, quantity) {
  return Array.from({length: quantity}, () => {
    const receipt = l.post(l.payload());
    assert.equal(receipt.accepted, true);
    return receipt;
  });
}

test('candidate changes exactly one reviewed byte and rejects any other source', () => {
  assert.equal(candidate.length, versionTwo.length);
  const changed = Array.from(candidate.keys()).filter((index) => candidate[index] !== versionTwo[index]);
  assert.deepEqual(changed, [10483]);
  assert.equal(versionTwo[changed[0]], '5'.charCodeAt(0));
  assert.equal(candidate[changed[0]], '6'.charCodeAt(0));
  assert.throws(() => deriveSixAttemptReceiver(candidate), /Version 2/);
});

test('six attempts leave a seventh receipt queued and every retry remains unique', () => {
  const l = lab(candidate);
  const receipts = seed(l, 7);
  assert.equal(l.context.processLeadOutbox().sent, 6);
  assert.equal(l.rows[7][6], 'QUEUED');
  assert.equal(l.rows[7][7], 0);
  assert.equal(l.context.processLeadOutbox().sent, 1);
  assert.equal(l.context.processLeadOutbox().sent, 0);
  assert.equal(l.mail.length, 7);
  for (const [index, message] of l.mail.entries()) {
    const original = receipts[index];
    assert.ok(message.subject.endsWith(original.lead_id));
    assert.ok(message.body.includes(`Event ID: ${original.event_id}\n`));
  }
});

for (const [name, source, attempts] of [['Version 2', versionTwo, 5], ['candidate', candidate, 6]]) {
  test(`${name} holds intake lock across a batch and reconciles a busy same-body retry`, () => {
    const receiver = lab(source);
    seed(receiver, attempts);
    const arrival = receiver.payload();
    const recordedSlowAttemptMs = 2047;
    const simulatedSendTimeMs = attempts * recordedSlowAttemptMs;
    let lockOwner = null;
    let intakeWaitMs = null;
    let elapsedMs = 0;
    let busyReceipt = null;
    receiver.context.LockService.getScriptLock = () => {
      const owner = {};
      return {
        tryLock(waitMs) {
          if (lockOwner) {
            intakeWaitMs = waitMs;
            return false;
          }
          lockOwner = owner;
          return true;
        },
        releaseLock() {
          assert.equal(lockOwner, owner);
          lockOwner = null;
        },
      };
    };
    const originalSend = receiver.context.MailApp.sendEmail;
    receiver.context.MailApp.sendEmail = (message) => {
      assert.ok(lockOwner, 'The shared intake lock is held inside the provider call');
      if (elapsedMs === 0) {
        busyReceipt = receiver.post(arrival);
        assert.equal(receiver.rows.length, attempts + 1, 'BUSY must append no intake row');
        assert.ok(lockOwner, 'The denied intake cannot unlock the sender');
      }
      elapsedMs += recordedSlowAttemptMs;
      originalSend(message);
    };

    assert.equal(receiver.context.processLeadOutbox().sent, attempts);
    assert.deepEqual(busyReceipt, {accepted: false, code: 'BUSY', retryable: true});
    assert.equal(intakeWaitMs, 10000);
    assert.equal(elapsedMs, simulatedSendTimeMs);
    assert.ok(simulatedSendTimeMs > intakeWaitMs);
    assert.equal(lockOwner, null);

    const retry = receiver.post(arrival);
    assert.equal(retry.accepted, true);
    assert.deepEqual(receiver.post(arrival), retry);
    assert.equal(receiver.post({...arrival, area: 'Changed'}).code, 'REQUEST_ID_CONFLICT');
    assert.equal(receiver.rows.length, attempts + 2);
    assert.equal(receiver.rows.at(-1)[6], 'QUEUED');
    assert.equal(receiver.mail.length, attempts);
  });
}

test('recipient quota on the sixth stays pre-send and retries only when due', () => {
  const l = lab(candidate);
  let clock = Date.now();
  l.context.Date = class extends Date {
    constructor(...args) { super(...(args.length ? args : [clock])); }
    static now() { return clock; }
  };
  const receipts = seed(l, 7);
  let quota = 5;
  l.context.MailApp.getRemainingDailyQuota = () => quota - l.mail.length;
  assert.equal(l.context.processLeadOutbox().sent, 5);
  const sixth = l.rows[6];
  const seventh = l.rows[7];
  assert.equal(sixth[6], 'RETRY_WAIT');
  assert.equal(sixth[7], 0);
  assert.equal(sixth[9], 'MAIL_QUOTA_EXHAUSTED');
  const due = Date.parse(sixth[8]);
  assert.equal(due, clock + 3_600_000);
  assert.equal(seventh[6], 'QUEUED');

  quota = 7;
  clock = due - 1;
  assert.equal(l.context.processLeadOutbox().sent, 1);
  assert.ok(l.mail[5].subject.endsWith(receipts[6].lead_id));
  assert.equal(sixth[7], 0);
  clock = due;
  assert.equal(l.context.processLeadOutbox().sent, 1);
  assert.ok(l.mail[6].subject.endsWith(receipts[5].lead_id));
  assert.equal(sixth[7], 1);
});

for (const fault of ['provider exception', 'post-send commit failure']) {
  test(`an ambiguous sixth ${fault} consumes one slot and never resends automatically`, () => {
    const l = lab(candidate);
    const receipts = seed(l, 7);
    const send = l.context.MailApp.sendEmail;
    l.context.MailApp.sendEmail = (mail) => {
      const sixth = l.mail.length === 5;
      if (sixth && fault === 'provider exception') l.setSendFault(true);
      send(mail);
      if (sixth && fault === 'post-send commit failure') l.failFlush();
    };
    assert.equal(l.context.processLeadOutbox().sent, 5);
    assert.equal(l.mail.length, 6);
    assert.equal(l.rows[6][6], 'AMBIGUOUS');
    assert.equal(l.rows[6][7], 1);
    assert.equal(l.rows[7][6], 'QUEUED');
    l.setSendFault(false);
    assert.equal(l.context.processLeadOutbox().sent, 1);
    assert.equal(l.context.processLeadOutbox().sent, 0);
    l.context.reconcileLeadEmail(receipts[5].lead_id, 'confirmed_sent');
    assert.equal(l.context.processLeadOutbox().sent, 0);
    assert.equal(l.mail.filter((mail) => mail.subject.endsWith(receipts[5].lead_id)).length, 1);
  });
}
