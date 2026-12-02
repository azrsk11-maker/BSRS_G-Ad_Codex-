function mailReservationDigest_(text) {
  return hex_(Utilities.computeDigest(Utilities.DigestAlgorithm.SHA_256, text, Utilities.Charset.UTF_8));
}

function activeMailReservation_() {
  var raw = PropertiesService.getScriptProperties().getProperty(ACTIVE_MAIL_RESERVATION_KEY);
  if (raw === null) return null;
  var value;
  try { value = JSON.parse(raw); } catch (_) { throw new Error('RECONCILIATION_REQUIRED'); }
  if (!value || Object.keys(value).join(',') !== 'version,request_hash,lead_hash,row_hash,attempt,started'
      || JSON.stringify(value) !== raw || value.version !== 1
      || !['request_hash','lead_hash','row_hash'].every(function(key) {
        return typeof value[key] === 'string' && /^[a-f0-9]{64}$/.test(value[key]);
      })
      || !Number.isSafeInteger(value.attempt) || value.attempt < 1
      || typeof value.started !== 'string' || !Number.isFinite(Date.parse(value.started))
      || new Date(value.started).toISOString() !== value.started) throw new Error('RECONCILIATION_REQUIRED');
  return value;
}

function exactMailReservationRow_(reservation, found) {
  return !!found && reservation.row_hash === mailReservationDigest_(JSON.stringify(found.values.slice(0, 6)));
}

function uniqueMailLeadRow_(s, leadId) {
  var count = s.getLastRow() - 1, number = 0;
  if (count <= 0) return null;
  var ids = s.getRange(2, 2, count, 1).getValues();
  ids.forEach(function(row, index) {
    if (row[0] !== leadId) return;
    if (number) throw new Error('RECONCILIATION_REQUIRED');
    number = index + 2;
  });
  if (!number) return null;
  var values = s.getRange(number, 1, 1, LEAD_HEADERS.length).getValues()[0];
  return values[1] === leadId ? {number:number,values:values} : null;
}

function verifyMailReservationCommit_(s, reservation, leadId, status, attempts, expectedSentAt) {
  var found = uniqueMailLeadRow_(s, leadId);
  if (!exactMailReservationRow_(reservation, found) || found.values[6] !== status
      || Number(found.values[7]) !== attempts) {
    throw new Error('RECONCILIATION_REQUIRED');
  }
  var observed = found.values[10];
  var timeMatches = expectedSentAt === undefined ? Number.isFinite(Date.parse(observed))
    : JSON.stringify(observed) === JSON.stringify(expectedSentAt);
  if (!timeMatches) throw new Error('RECONCILIATION_REQUIRED');
}

function holdChangedReservedRequest_(requestId, found) {
  var reservation = activeMailReservation_();
  if (reservation && reservation.request_hash === mailReservationDigest_(requestId)
      && !exactMailReservationRow_(reservation, found)) throw new Error('RECONCILIATION_REQUIRED');
}

function reserveMailDelivery_(claim) {
  if (!Number.isSafeInteger(claim.attempts) || claim.attempts < 1) throw new Error('RECONCILIATION_REQUIRED');
  var reservation = {
    version:1, request_hash:mailReservationDigest_(claim.identity[0]), lead_hash:mailReservationDigest_(claim.identity[1]),
    row_hash:mailReservationDigest_(JSON.stringify(claim.identity)), attempt:claim.attempts, started:claim.started
  };
  PropertiesService.getScriptProperties().setProperty(ACTIVE_MAIL_RESERVATION_KEY, JSON.stringify(reservation));
  if (!sameMailReservation_(reservation)) throw new Error('RECONCILIATION_REQUIRED');
  return reservation;
}

function sameMailReservation_(reservation) {
  return JSON.stringify(activeMailReservation_()) === JSON.stringify(reservation);
}

function clearMailReservation_() {
  PropertiesService.getScriptProperties().deleteProperty(ACTIVE_MAIL_RESERVATION_KEY);
  if (activeMailReservation_() !== null) throw new Error('RECONCILIATION_REQUIRED');
}

function reconcileReservedLeadMail_(s, found, leadId, outcome) {
  var reservation = activeMailReservation_();
  if (!reservation || reservation.lead_hash !== mailReservationDigest_(leadId)) return false;
  if (!staleMailSend_(reservation.started) || !exactMailReservationRow_(reservation, found)
      || ['SENDING','AMBIGUOUS','QUEUED','RETRY_WAIT','SENT'].indexOf(found.values[6]) < 0
      || (outcome === 'confirmed_not_sent' && found.values[6] === 'SENT')) throw new Error('RECONCILIATION_REQUIRED');
  var sent = outcome === 'confirmed_sent', now = new Date().toISOString();
  var attempts = Math.max(Number(found.values[7]) || 0, reservation.attempt);
  var status = sent ? 'SENT' : 'QUEUED';
  var knownSentAt = sent ? found.values[10] || '' : '';
  mailState_(s, found.number, status, attempts, sent ? '' : now,
             'MANUALLY_RECONCILED', knownSentAt, '');
  verifyMailReservationCommit_(s, reservation, leadId, status, attempts, knownSentAt);
  clearMailReservation_();
  return true;
}
