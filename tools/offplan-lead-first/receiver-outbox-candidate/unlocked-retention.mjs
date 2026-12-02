import {createHash} from 'node:crypto';
import {deriveUnlockedReceiver} from './unlocked.mjs';

export const GUARDED_V2_SHA256 = '00b62f1edc8996ab4f566a80155715a85f741bc5d68e7a0a54c94fc4ef2cbdc5';
const guardedBoundary = 'function processLeadOutbox() {';
const guardRuntime = '/* Lab-only extension. No HTTP route, real provider, scheduler or deployment is supplied. */';
const unlockedBoundary = 'function staleMailSend_(started) {';

function position(text, boundary) {
  const index = text.indexOf(boundary);
  if (index < 0 || index !== text.lastIndexOf(boundary)) throw new Error('Unexpected guarded outbox anchor');
  return index;
}

function replace(text, before, after) {
  const offset = position(text, before);
  return text.slice(0, offset) + after + text.slice(offset + before.length);
}

/** Compose only the existing synthetic no-mail-copy receiver. */
export function deriveUnlockedNoCopyReceiver(versionTwo, guardedVersionTwo) {
  if (!Buffer.isBuffer(guardedVersionTwo)
      || createHash('sha256').update(guardedVersionTwo).digest('hex') !== GUARDED_V2_SHA256) {
    throw new Error('Expected the exact synthetic no-mail-copy Version 2 receiver');
  }
  const guarded = guardedVersionTwo.toString('utf8');
  const prefixEnd = position(guarded, guardedBoundary);
  const runtimeStart = position(guarded, guardRuntime);
  if (prefixEnd >= runtimeStart) throw new Error('Unexpected guarded receiver layout');
  const unlocked = deriveUnlockedReceiver(versionTwo).toString('utf8');
  let outbox = unlocked.slice(position(unlocked, unlockedBoundary));
  outbox = replace(outbox, "r[6] === 'SENDING' && !staleMailSend_(r[25])",
    "r[6] === 'SENDING' && !staleMailSend_(r[25]) && closedNoCopyMaySend_(r)");
  outbox = replace(outbox, '  if (!mailCandidate_(r)) return null;',
    '  if (!mailCandidate_(r) || !closedNoCopyMaySend_(r)) return null;');
  outbox = replace(outbox, "  if (!found || found.values[6] !== 'SENDING'",
    "  if (!found || !closedNoCopyMaySend_(found.values) || found.values[6] !== 'SENDING'");
  outbox = replace(outbox, '    var s=leadSheet_(routingConfig_()), found=existingLead_(s,leadId,1);',
    '    closedNoCopyGate_();\n    var s=leadSheet_(routingConfig_()), found=existingLead_(s,leadId,1);\n'
    + '    if (found) closedNoCopyAssertMutable_(found.values);');
  return Buffer.from(guarded.slice(0, prefixEnd) + outbox + '\n' + guarded.slice(runtimeStart), 'utf8');
}
