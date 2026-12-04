import {createHash} from 'node:crypto';
import {deriveDurableMailReceiver} from '../offplan-lead-first/receiver-outbox-candidate/durable-reservation.mjs';

const SCHEDULE_SHA256 = '583a8ca7992a86fe0db6cd8984d56765c447c2fe50d71402fec6201a13129244';
const RESERVATION_SHA256 = 'd628d5f60548360d0210bff685228ff119d97ee89a0c4f65ac66f3306243503a';

function pinnedText(bytes, expected, label) {
  if (!Buffer.isBuffer(bytes) || createHash('sha256').update(bytes).digest('hex') !== expected) {
    throw new Error(`Expected the exact ${label} receiver`);
  }
  return bytes.toString('utf8');
}

function position(source, anchor) {
  const index = source.indexOf(anchor);
  if (index < 0 || index !== source.lastIndexOf(anchor)) throw new Error('Unexpected receiver join anchor');
  return index;
}

function replace(source, before, after) {
  const index = position(source, before);
  return source.slice(0, index) + after + source.slice(index + before.length);
}

export function deriveReceiptReservationReceiver(scheduleReceiver, versionTwo) {
  const schedule = pinnedText(scheduleReceiver, SCHEDULE_SHA256, 'retry schedule');
  const durable = pinnedText(deriveDurableMailReceiver(versionTwo), RESERVATION_SHA256, 'durable reservation');
  const scheduleStart = position(schedule, '      var nextAttempt = r[8];');
  const scheduleEnd = position(schedule, '      // These failures occur before sendEmail');
  const scheduleCheck = schedule.slice(scheduleStart, scheduleEnd)
    .replace(/\r\n/g, '\n').replace(/^ {6}/gm, '  ').replaceAll('continue;', 'return false;');

  let worker = durable.slice(position(durable, 'var ACTIVE_MAIL_RESERVATION_KEY = '));
  const candidateStart = position(worker, 'function mailCandidate_(r) {');
  const claimStart = position(worker, 'function claimLeadMail_(s, found) {');
  worker = worker.slice(0, candidateStart) + `function mailCandidate_(r) {
  if (r[6] === 'SENDING') return true;
  if (['QUEUED','RETRY_WAIT'].indexOf(r[6]) < 0) return false;
${scheduleCheck}  return true;
}

` + worker.slice(claimStart);

  // An invalid worksheet timestamp needs reconciliation. A verified active
  // reservation still requires an elapsed stale interval before owner action.
  const locate = 'function locateMailRow_(s, preferred, leadId) {';
  worker = replace(worker, locate, `function needsMailAttemptReconciliation_(started) {
  return staleMailSend_(started) || Date.parse(started) > Date.now();
}

${locate}`);
  const staleSheetRow = 'staleMailSend_(r[25])';
  if (worker.split(staleSheetRow).length !== 3) throw new Error('Unexpected worksheet attempt checks');
  worker = worker.replaceAll(staleSheetRow, 'needsMailAttemptReconciliation_(r[25])');
  worker = replace(worker, 'staleMailSend_(found.values[25])', 'needsMailAttemptReconciliation_(found.values[25])');

  let intake = schedule.slice(0, position(schedule, 'function processLeadOutbox() {'));
  const lookup = '    var found = existingReceipt_(leadSheet_(cfg),value.request_id);';
  intake = replace(intake, lookup, lookup + '\r\n    holdChangedReservedRequest_(value.request_id, found);');
  const duplicate = '    var s = leadSheet_(cfg), old = existingLead_(s,p.request_id,0);';
  intake = replace(intake, duplicate, duplicate + '\r\n    holdChangedReservedRequest_(p.request_id, old);');
  return Buffer.from(intake + worker.replace(/\r?\n/g, '\r\n'), 'utf8');
}
