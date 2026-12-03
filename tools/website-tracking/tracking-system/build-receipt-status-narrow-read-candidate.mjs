import {createHash} from 'node:crypto';

export const REVIEWED_RECEIVER_SHA256 = '27a0aac2b0af3c65c52748b89f9573c85d6dd457736424cf1142733e83a91b50';
const QUARANTINE_RECEIVER_SHA256 = '31a7f8fee44e713367ffc71f0128bed1a3eccce83febdb485ec75e17728a6882';

const findReceipt = `// The caller holds the same script lock as signed intake and the email outbox.
function existingReceipt_(sheet,id) {
  var last = sheet.getLastRow();
  if (last < 2) return null;
  var ids = sheet.getRange(2,1,last-1,1).getValues(), match = 0;
  for (var i=0; i<ids.length; i++) {
    if (ids[i][0] !== id) continue;
    if (match) throw new Error('DUPLICATE_ROWS_RECONCILE');
    match = i+2;
  }
  if (!match) return null;
  // One contiguous read obtains the stored receipt and payload validation fields.
  var values = sheet.getRange(match,1,1,6).getValues()[0];
  return values && values[0] === id ? {values:values} : null;
}
`;

/** Derive a separate review candidate. The earlier receiver remains unchanged. */
export function buildReceiptStatusNarrowReadCandidate(bytes) {
  const sha256 = createHash('sha256').update(bytes).digest('hex');
  if (![REVIEWED_RECEIVER_SHA256, QUARANTINE_RECEIVER_SHA256].includes(sha256)) {
    throw new Error('RECEIPT_STATUS_NARROW_READ_SOURCE_CHANGED');
  }
  let code = Buffer.from(bytes).toString('utf8');
  const newline = code.includes('\r\n') ? '\r\n' : '\n';
  function replace(before, after) {
    if (code.split(before).length !== 2) throw new Error('RECEIPT_STATUS_NARROW_READ_ANCHOR_CHANGED');
    code = code.replace(before, after.replaceAll('\n', newline));
  }
  const status = 'function receiptStatus_(envelope,cfg) {';
  replace(status, findReceipt + status);
  replace('var found = existingLead_(leadSheet_(cfg),value.request_id,0);',
    'var found = existingReceipt_(leadSheet_(cfg),value.request_id);');
  return code;
}
