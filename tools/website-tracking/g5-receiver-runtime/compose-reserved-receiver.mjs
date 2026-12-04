import {createHash} from 'node:crypto';

const RETIREMENT_SHA256 = '2720962e05a847b57eefaa7c12d477c21f70783518375e0585c5edc50e551664';
const BOUNDED_SHA256 = '1c328f10c8c547bfe468463b3798643cd6f118b96041d60430a8b8e542086ffb';

function pinned(bytes, expected) {
  if (!Buffer.isBuffer(bytes) || createHash('sha256').update(bytes).digest('hex') !== expected) {
    throw new Error('Expected the exact reviewed retirement and bounded receiver sources');
  }
  return bytes.toString('utf8');
}

function position(source, anchor) {
  const index = source.indexOf(anchor);
  if (index < 0 || index !== source.lastIndexOf(anchor)) throw new Error('Unexpected receiver composition anchor');
  return index;
}

function replace(source, before, after) {
  const index = position(source, before);
  return source.slice(0, index) + after + source.slice(index + before.length);
}

function guardScopedRetirement(source, domain) {
  const scope = `var gate=${domain}Gate_(); ${domain}Scope_(scope,gate);`;
  for (const operation of ['RetireLocked_', 'InspectRetirement', 'ReadbackLocked_']) {
    const start = position(source, `function ${domain}${operation}(`);
    const end = source.indexOf('\nfunction ', start + 1);
    const functionBody = source.slice(start, end === -1 ? undefined : end);
    const checked = replace(functionBody, scope, `${scope}\n    assertRetirementUnreserved_(scope);`);
    source = source.slice(0, start) + checked + source.slice(start + functionBody.length);
  }
  return source;
}

export function deriveReservedRetirementReceiver(actualSource, boundedSource) {
  let actual = pinned(actualSource, RETIREMENT_SHA256);
  const bounded = pinned(boundedSource, BOUNDED_SHA256).replaceAll('\r\n', '\n');
  const status = 'function receiptStatus_(envelope,cfg) {';
  const narrow = bounded.slice(position(bounded, 'function existingReceipt_(sheet,id) {'), position(bounded, status));
  // The seventh column preserves the physical retirement hold if a property fence is missing.
  const narrowWithStatus = replace(narrow, 'sheet.getRange(match,1,1,6)', 'sheet.getRange(match,1,1,7)');
  actual = replace(actual, status, narrowWithStatus + status);
  actual = replace(actual, '    var found = existingLead_(leadSheet_(cfg),value.request_id,0);',
    '    var found = existingReceipt_(leadSheet_(cfg),value.request_id);\n'
    + '    holdChangedReservedRequest_(value.request_id, found);');
  const duplicate = '    var s = leadSheet_(cfg), old = existingLead_(s,p.request_id,0);';
  actual = replace(actual, duplicate, duplicate + '\n    holdChangedReservedRequest_(p.request_id, old);');

  let worker = bounded.slice(position(bounded, 'var ACTIVE_MAIL_RESERVATION_KEY = '));
  worker = replace(worker, '  if (!mailCandidate_(r)) return null;',
    '  if (!mailCandidate_(r) || !actualReceiverMaySend_(r)) return null;');
  worker = replace(worker, "  if (!found || found.values[6] !== 'SENDING'",
    "  if (!found || !actualReceiverMaySend_(found.values) || found.values[6] !== 'SENDING'");
  worker = replace(worker, "r[6] === 'SENDING' && !needsMailAttemptReconciliation_(r[25])",
    "r[6] === 'SENDING' && !needsMailAttemptReconciliation_(r[25]) && actualReceiverMaySend_(r)");
  worker = replace(worker, '    var s=leadSheet_(routingConfig_()), found=existingLead_(s,leadId,1);',
    '    actualReceiverGate_();\n    var s=leadSheet_(routingConfig_()), found=existingLead_(s,leadId,1);\n'
    + '    if (found) actualReceiverAssertMutable_(found.values);');
  worker += `
function assertRetirementUnreserved_(scope) {
  var reservation = activeMailReservation_();
  if (reservation && (reservation.request_hash === mailReservationDigest_(scope.request_id)
      || reservation.lead_hash === mailReservationDigest_(scope.lead_id))) {
    throw new Error('NO_COPY_OUTBOX_AMBIGUOUS');
  }
}
`;
  const oldWorker = position(actual, 'function processLeadOutbox() {');
  const lab = position(actual, '/* Lab-only extension. No HTTP route, real provider, scheduler or deployment is supplied. */');
  actual = actual.slice(0, oldWorker) + worker + '\n' + actual.slice(lab);
  actual = guardScopedRetirement(actual, 'closedNoCopy');
  actual = guardScopedRetirement(actual, 'actualNoCopy');
  const intake = 'function closedIntakeLocate_(scope, gate) {\n  closedNoCopyScope_(scope,gate);';
  actual = replace(actual, intake, intake + '\n  assertRetirementUnreserved_(scope);');
  return Buffer.from(actual);
}
