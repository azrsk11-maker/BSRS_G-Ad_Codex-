import {createHash} from 'node:crypto';
import {deriveDurableMailReceiver} from './durable-reservation.mjs';

const PARENT_SHA256 = 'd628d5f60548360d0210bff685228ff119d97ee89a0c4f65ac66f3306243503a';
const JOINED_PARENT_SHA256 = 'b2e8e38a14e0cc5043627aacd465d2e41e1576cc9252080519644f020e5cf6ac';

function boundBatch(parent, expected, label, newline) {
  if (!Buffer.isBuffer(parent) || createHash('sha256').update(parent).digest('hex') !== expected) {
    throw new Error(`Expected the exact ${label} durable receiver`);
  }
  const entry = `function processLeadOutbox() {${newline}`;
  const loop = `    for (var i = 0; i < rows.length && attempted < 5; i++) {${newline}`;
  const claim = `      var claim = claimLeadMail_(s, found);${newline}`;
  const deadline = `      if (Date.now() >= stopStartingAt) break;${newline}`;
  const code = parent.toString('utf8');
  if ([entry, loop, claim].some(anchor => code.split(anchor).length !== 2)) {
    throw new Error('Durable receiver batch anchors changed');
  }
  // Leave time for reservations already in flight to reach the existing reconciliation path.
  return Buffer.from(code.replace(entry, `${entry}  var stopStartingAt = Date.now() + 60000;${newline}`)
    .replace(loop, loop.replace('attempted < 5', 'attempted < 9') + deadline)
    .replace(claim, deadline + claim), 'utf8');
}

export function deriveDurableBurstReceiver(versionTwo) {
  return boundBatch(deriveDurableMailReceiver(versionTwo), PARENT_SHA256, 'plain', '\n');
}

export function deriveJoinedDurableBurstReceiver(joinedSource) {
  return boundBatch(joinedSource, JOINED_PARENT_SHA256, 'joined signed-receipt', '\r\n');
}
