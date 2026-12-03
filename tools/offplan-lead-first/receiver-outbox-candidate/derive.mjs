import {createHash} from 'node:crypto';

export const VERSION_TWO_SHA256 = '6669cb28e5267a49e061427b736cdbdbad87bee6cbb946e99483d9439f61fa38';
export const CANDIDATE_SHA256 = '8dd81d06b956951041054561b7da69304b61e1dfcb03168047f4d200a82f1073';

export function deriveSixAttemptReceiver(versionTwo) {
  if (!Buffer.isBuffer(versionTwo) || createHash('sha256').update(versionTwo).digest('hex') !== VERSION_TWO_SHA256) {
    throw new Error('Expected the exact Version 2 receiver');
  }
  const limit = Buffer.from('attempted<5');
  const offset = versionTwo.indexOf(limit);
  if (offset < 0 || offset !== versionTwo.lastIndexOf(limit)) throw new Error('Expected one outbox attempt limit');
  const candidate = Buffer.from(versionTwo);
  candidate[offset + limit.length - 1] = '6'.charCodeAt(0);
  if (createHash('sha256').update(candidate).digest('hex') !== CANDIDATE_SHA256) {
    throw new Error('Derived receiver did not match the reviewed candidate');
  }
  return candidate;
}
