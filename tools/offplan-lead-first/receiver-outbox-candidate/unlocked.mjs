import {createHash} from 'node:crypto';
import {readFileSync} from 'node:fs';
import {VERSION_TWO_SHA256} from './derive.mjs';

const tail = readFileSync(new URL('./unlocked-outbox.gs', import.meta.url));
const boundary = Buffer.from('function processLeadOutbox() {');

export function deriveUnlockedReceiver(versionTwo) {
  if (!Buffer.isBuffer(versionTwo) || createHash('sha256').update(versionTwo).digest('hex') !== VERSION_TWO_SHA256) {
    throw new Error('Expected the exact Version 2 receiver');
  }
  const start = versionTwo.indexOf(boundary);
  if (start < 0 || start !== versionTwo.lastIndexOf(boundary)) throw new Error('Expected one mail worker boundary');
  return Buffer.concat([versionTwo.subarray(0, start), tail]);
}
