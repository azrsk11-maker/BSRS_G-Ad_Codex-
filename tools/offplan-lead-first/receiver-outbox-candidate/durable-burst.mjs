import {createHash} from 'node:crypto';
import {deriveDurableMailReceiver} from './durable-reservation.mjs';

const PARENT_SHA256 = 'd628d5f60548360d0210bff685228ff119d97ee89a0c4f65ac66f3306243503a';
const ENTRY = 'function processLeadOutbox() {\n';
const LOOP = '    for (var i = 0; i < rows.length && attempted < 5; i++) {\n';
const CLAIM = '      var claim = claimLeadMail_(s, found);\n';
const DEADLINE = '      if (Date.now() >= stopStartingAt) break;\n';

export function deriveDurableBurstReceiver(versionTwo) {
  const parent = deriveDurableMailReceiver(versionTwo);
  if (createHash('sha256').update(parent).digest('hex') !== PARENT_SHA256) {
    throw new Error('Expected the exact plain durable receiver');
  }
  const code = parent.toString('utf8');
  if ([ENTRY, LOOP, CLAIM].some(anchor => code.split(anchor).length !== 2)) {
    throw new Error('Durable receiver batch anchors changed');
  }
  // Leave time for reservations already in flight to reach the existing reconciliation path.
  return Buffer.from(code.replace(ENTRY, `${ENTRY}  var stopStartingAt = Date.now() + 60000;\n`)
    .replace(LOOP, `    for (var i = 0; i < rows.length && attempted < 9; i++) {\n${DEADLINE}`)
    .replace(CLAIM, DEADLINE + CLAIM), 'utf8');
}
