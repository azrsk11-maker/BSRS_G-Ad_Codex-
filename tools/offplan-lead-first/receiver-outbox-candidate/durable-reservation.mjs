import {createHash} from 'node:crypto';
import {readFileSync} from 'node:fs';
import {deriveUnlockedReceiver} from './unlocked.mjs';
import {deriveUnlockedNoCopyReceiver} from './unlocked-retention.mjs';

export const ACTIVE_MAIL_RESERVATION_KEY = 'bsre.mail.active-reservation.v1';
const PLAIN_SHA256 = 'bf2b449c774bbb2065439229db118cbf2cfe1d3e4821927ce226cc497e58f66b';
const GUARDED_SHA256 = '1924c242c6d25cc7def8ba387473d4d830de894e9b4c0d5da63e23fa0734b918';
const runtime = readFileSync(new URL('./durable-reservation.gs', import.meta.url), 'utf8');

export function deriveDurableMailReceiver(versionTwo, guardedVersionTwo) {
  const guarded = guardedVersionTwo !== undefined;
  const base = guarded ? deriveUnlockedNoCopyReceiver(versionTwo, guardedVersionTwo)
                       : deriveUnlockedReceiver(versionTwo);
  if (createHash('sha256').update(base).digest('hex') !== (guarded ? GUARDED_SHA256 : PLAIN_SHA256)) {
    throw new Error('Expected an exact reviewed unlocked outbox');
  }
  let code = base.toString('utf8');
  function replace(before, after, count = 1) {
    const parts = code.split(before);
    if (parts.length !== count + 1) throw new Error('Mail reservation anchor changed');
    code = parts.join(after);
  }
  const boundary = 'function staleMailSend_(started) {';
  replace(boundary, `var ACTIVE_MAIL_RESERVATION_KEY = ${JSON.stringify(ACTIVE_MAIL_RESERVATION_KEY)};\n`
    + runtime + '\n' + boundary);
  replace('    if (old) {', '    holdChangedReservedRequest_(p.request_id, old);\n    if (old) {');
  const batch = '    var s = leadSheet_(cfg), count = s.getLastRow() - 1;';
  replace(batch, `    var active;
    try { active = activeMailReservation_(); }
    catch (_) { return {sent:sent,reconciliation_required:true}; }
    if (active) return staleMailSend_(active.started) ? {sent:sent,reconciliation_required:true} : {busy:true};
${batch}`);
  const dispatch = '      lock.releaseLock(); held = false;';
  replace(dispatch, `      var reservation;
      try { reservation = reserveMailDelivery_(claim); }
      catch (_) { return {sent:sent,reconciliation_required:true}; }
${dispatch}`);
  replace('  var found = locateMailRow_(s, claim.row, claim.identity[1]);',
    '  var found = uniqueMailLeadRow_(s, claim.identity[1]);');
  replace(`      var finished = finishLeadMail_(s, claim, delivered);
      if (finished === null) return {sent:sent,reconciliation_required:true};
      if (finished) sent++;`, `      try {
        if (!sameMailReservation_(reservation) || !finishLeadMail_(s, claim, delivered)) {
          return {sent:sent,reconciliation_required:true};
        }
        verifyMailReservationCommit_(s, reservation, claim.identity[1], 'SENT', claim.attempts);
        sent++;
        clearMailReservation_();
      } catch (_) { return {sent:sent,reconciliation_required:true}; }`);
  const reconcile = "    if (!found || (found.values[6] !== 'AMBIGUOUS'";
  replace(reconcile, '    if (reconcileReservedLeadMail_(s, found, leadId, outcome)) return;\n' + reconcile);
  if (guarded) {
    const lookup = '    var found = existingLead_(leadSheet_(cfg),value.request_id,0);\n'
      + '    if (found) closedNoCopyAssertMutable_(found.values);';
    replace(lookup, lookup + '\n    holdChangedReservedRequest_(value.request_id, found);');
    const inspect = '    var fence=closedNoCopyFence_(scope.request_id,gate), row=found.values;';
    replace(inspect, `    var mailReservation = activeMailReservation_();
    if (mailReservation && (mailReservation.request_hash === mailReservationDigest_(scope.request_id)
        || mailReservation.lead_hash === mailReservationDigest_(scope.lead_id))) {
      closedNoCopyFail_('NO_COPY_OUTBOX_AMBIGUOUS');
    }
${inspect}`, 2);
  }
  return Buffer.from(code, 'utf8');
}
