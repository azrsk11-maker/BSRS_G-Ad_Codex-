import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import {readFileSync} from 'node:fs';
import {test} from 'node:test';
import {buildNoMailCopyReceiver} from '../../closed-enquiry-retention/receiver-fence/build-candidate.mjs';
import {deriveUnlockedNoCopyReceiver, GUARDED_V2_SHA256} from './unlocked-retention.mjs';

const versionTwo = readFileSync(new URL('../../staging-lab/fixtures/receiver-v2/Code.gs', import.meta.url));
const guarded = buildNoMailCopyReceiver(versionTwo);

test('keep guarded intake and retention runtime bytes across the held outbox composition', () => {
  assert.equal(createHash('sha256').update(guarded).digest('hex'), GUARDED_V2_SHA256);
  const source = guarded.toString('utf8');
  const candidate = deriveUnlockedNoCopyReceiver(versionTwo, guarded).toString('utf8');
  const prefix = source.slice(0, source.indexOf('function processLeadOutbox() {'));
  const runtime = source.slice(source.indexOf('/* Lab-only extension.'));
  assert.ok(candidate.startsWith(prefix));
  assert.ok(candidate.endsWith(runtime));
  const outbox = candidate.slice(prefix.length, candidate.length - runtime.length);
  assert.match(outbox, /SENDING' && !staleMailSend_\(r\[25\]\) && closedNoCopyMaySend_\(r\)/);
  assert.match(outbox, /function claimLeadMail_.*?closedNoCopyMaySend_\(r\)/s);
  assert.match(outbox, /function finishLeadMail_.*?closedNoCopyMaySend_\(found\.values\)/s);
  assert.match(outbox, /function reconcileLeadEmail.*?closedNoCopyGate_\(\).*?closedNoCopyAssertMutable_\(found\.values\)/s);
  assert.deepEqual(deriveUnlockedNoCopyReceiver(versionTwo, guarded),
                   deriveUnlockedNoCopyReceiver(versionTwo, Buffer.from(guarded)));
});

test('reject unguarded, changed and crossed receiver inputs', () => {
  assert.throws(() => deriveUnlockedNoCopyReceiver(versionTwo, versionTwo), /exact synthetic no-mail-copy/);
  assert.throws(() => deriveUnlockedNoCopyReceiver(versionTwo, Buffer.concat([guarded, Buffer.from('\n')])),
                /exact synthetic no-mail-copy/);
  assert.throws(() => deriveUnlockedNoCopyReceiver(guarded, guarded), /exact Version 2/);
});
