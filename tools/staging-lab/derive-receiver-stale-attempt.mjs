import {createHash} from 'node:crypto';

const VERSION_TWO_SHA256 = '6669cb28e5267a49e061427b736cdbdbad87bee6cbb946e99483d9439f61fa38';
const ORIGINAL = Buffer.from("        if (!r[25] || Date.now()-Date.parse(r[25]) > 900000) mailState_(s,row,'AMBIGUOUS',attempts,'','STALE_SEND_RECONCILE','','');");
const RECOVERY = Buffer.from([
  '        var startedAt = Date.parse(r[25]);',
  '        var now = Date.now();',
  '        if (!Number.isFinite(startedAt) || startedAt > now || now - startedAt > 900000) {',
  "          mailState_(s,row,'AMBIGUOUS',attempts,'','STALE_SEND_RECONCILE','','');",
  '        }',
].join('\r\n'));

export function deriveStaleAttemptReceiver(versionTwo) {
  if (!Buffer.isBuffer(versionTwo) || createHash('sha256').update(versionTwo).digest('hex') !== VERSION_TWO_SHA256) {
    throw new Error('Expected the exact Version 2 receiver');
  }
  const offset = versionTwo.indexOf(ORIGINAL);
  if (offset < 0 || offset !== versionTwo.lastIndexOf(ORIGINAL)) {
    throw new Error('Expected one stale attempt guard');
  }
  return Buffer.concat([versionTwo.subarray(0, offset), RECOVERY, versionTwo.subarray(offset + ORIGINAL.length)]);
}
