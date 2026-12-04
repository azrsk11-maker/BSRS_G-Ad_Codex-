import {createHash} from 'node:crypto';

const COMBINED_RECEIVER_SHA256 = '99a75af2b4ae9c16c756335df8f7dba38774ad491a3d8fcb9ede9ec5beddeb42';
const ORIGINAL = Buffer.from(
  "      if (['QUEUED','RETRY_WAIT'].indexOf(status) < 0 || (r[8] && Date.parse(r[8]) > Date.now())) continue;",
);
const GUARDED = Buffer.from([
  "      if (['QUEUED','RETRY_WAIT'].indexOf(status) < 0) continue;",
  '      var nextAttempt = r[8];',
  "      if (nextAttempt !== '') {",
  '        var nextAt = NaN;',
  "        if (typeof nextAttempt === 'string') {",
  '          nextAt = Date.parse(nextAttempt);',
  '          if (!Number.isFinite(nextAt)) continue;',
  '          var canonical = new Date(nextAt).toISOString();',
  "          if (nextAttempt !== canonical && nextAttempt !== canonical.replace(/\\.000Z$/, 'Z')) continue;",
  "        } else if (Object.prototype.toString.call(nextAttempt) === '[object Date]') {",
  '          nextAt = nextAttempt.getTime();',
  '        }',
  '        if (!Number.isFinite(nextAt) || nextAt > Date.now()) continue;',
  '      }',
].join('\r\n'));

export function deriveReceiverRetrySchedule(source) {
  if (!Buffer.isBuffer(source) || createHash('sha256').update(source).digest('hex') !== COMBINED_RECEIVER_SHA256) {
    throw new Error('Expected the exact combined receipt receiver');
  }
  const offset = source.indexOf(ORIGINAL);
  if (offset < 0 || offset !== source.lastIndexOf(ORIGINAL)) {
    throw new Error('Expected one queued retry schedule guard');
  }
  return Buffer.concat([source.subarray(0, offset), GUARDED, source.subarray(offset + ORIGINAL.length)]);
}
