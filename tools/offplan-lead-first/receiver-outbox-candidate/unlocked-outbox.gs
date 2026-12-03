function staleMailSend_(started) {
  var time = Date.parse(started);
  return !Number.isFinite(time) || Date.now() - time > 900000;
}

function locateMailRow_(s, preferred, leadId) {
  if (preferred <= s.getLastRow()) {
    var values = s.getRange(preferred, 1, 1, LEAD_HEADERS.length).getValues()[0];
    if (values[1] === leadId) return {number:preferred, values:values};
  }
  return existingLead_(s, leadId, 1);
}

function mailCandidate_(r) {
  return r[6] === 'SENDING' || (['QUEUED','RETRY_WAIT'].indexOf(r[6]) >= 0
    && !(r[8] && Date.parse(r[8]) > Date.now()));
}

function claimLeadMail_(s, found) {
  var r = found.values, row = found.number, attempts = Number(r[7]) || 0;
  if (!mailCandidate_(r)) return null;
  if (r[6] === 'SENDING') {
    if (staleMailSend_(r[25])) mailState_(s, row, 'AMBIGUOUS', attempts, '', 'STALE_SEND_RECONCILE', '', '');
    return null;
  }
  var quota, error = '';
  try { quota = MailApp.getRemainingDailyQuota(); } catch (_) { error = 'QUOTA_CHECK_FAILED'; }
  if (error || quota < 1) {
    mailState_(s, row, 'RETRY_WAIT', attempts, new Date(Date.now() + 3600000).toISOString(),
               error || 'MAIL_QUOTA_EXHAUSTED', '', '');
    return {quotaHold:true};
  }
  var payload;
  try { payload = JSON.parse(r[5]); } catch (_) {
    mailState_(s, row, 'NEEDS_REVIEW', attempts, '', 'PAYLOAD_INVALID', '', '');
    return null;
  }
  var started = new Date().toISOString();
  mailState_(s, row, 'SENDING', attempts + 1, '', '', '', started);
  return {identity:r.slice(0, 6), row:row, payload:payload, attempts:attempts + 1, started:started};
}

function finishLeadMail_(s, claim, delivered) {
  var found = locateMailRow_(s, claim.row, claim.identity[1]);
  if (!found || found.values[6] !== 'SENDING' || Number(found.values[7]) !== claim.attempts
      || Date.parse(found.values[25]) !== Date.parse(claim.started)
      || JSON.stringify(found.values.slice(0, 6)) !== JSON.stringify(claim.identity)) return null;
  if (delivered) {
    try {
      mailState_(s, found.number, 'SENT', claim.attempts, '', '', new Date().toISOString(), claim.started);
      return true;
    } catch (_) {
      // A sheet error after the provider call is also ambiguous.
    }
  }
  mailState_(s, found.number, 'AMBIGUOUS', claim.attempts, '', 'SEND_OR_COMMIT_AMBIGUOUS', '', claim.started);
  return false;
}

function processLeadOutbox() {
  var cfg = routingConfig_(); if (!cfg.mail) return {mail_enabled:false};
  var lock = LockService.getScriptLock(), sent = 0, attempted = 0;
  var held = lock.tryLock(1000);
  if (!held) return {busy:true};
  try {
    var s = leadSheet_(cfg), count = s.getLastRow() - 1;
    if (count <= 0) return {sent:0};
    var rows = s.getRange(2, 1, count, LEAD_HEADERS.length).getValues();
    if (rows.some(function(r) { return r[6] === 'SENDING' && !staleMailSend_(r[25]); })) return {busy:true};
    var ids = rows.map(function(r) { return r[1]; }).filter(Boolean);
    if (new Set(ids).size !== ids.length) return {sent:0,reconciliation_required:true};
    for (var i = 0; i < rows.length && attempted < 5; i++) {
      if (!rows[i][1] || !mailCandidate_(rows[i])) continue;
      var found = locateMailRow_(s, i + 2, rows[i][1]);
      if (!found) continue;
      var claim = claimLeadMail_(s, found);
      if (!claim) continue;
      if (claim.quotaHold) break;
      attempted++;
      lock.releaseLock(); held = false;
      var p = claim.payload, r = claim.identity, delivered = false;
      try {
        MailApp.sendEmail({to:LEAD_RECIPIENT,noReply:true,name:'Black Swan Real Estate Enquiries',subject:'G-Ad | '+p.campaign+' | '+p.name+' | '+r[1],body:'Lead ID: '+r[1]+'\nEvent ID: '+r[2]+'\nAccepted UTC: '+r[3]+'\nStatus: Unassigned; not yet sales qualified.\n\n'+JSON.stringify(p,null,2)});
        delivered = true;
      } catch (_) {
        // Delivery may already have occurred. Commit only a reconciliation state.
      }
      held = lock.tryLock(10000);
      if (!held) return {sent:sent,reconciliation_required:true};
      var finished = finishLeadMail_(s, claim, delivered);
      if (finished === null) return {sent:sent,reconciliation_required:true};
      if (finished) sent++;
    }
    return {sent:sent};
  } finally { if (held) lock.releaseLock(); }
}

function reconcileLeadEmail(leadId,outcome) {
  if (['confirmed_sent','confirmed_not_sent'].indexOf(outcome) < 0) throw new Error('RECONCILIATION_REQUIRED');
  var lock=LockService.getScriptLock(); lock.waitLock(10000);
  try {
    var s=leadSheet_(routingConfig_()), found=existingLead_(s,leadId,1);
    if (!found || (found.values[6] !== 'AMBIGUOUS'
        && !(found.values[6] === 'SENDING' && staleMailSend_(found.values[25])))) throw new Error('RECONCILIATION_REQUIRED');
    mailState_(s,found.number,outcome === 'confirmed_sent' ? 'SENT' : 'QUEUED',found.values[7],outcome === 'confirmed_not_sent' ? new Date().toISOString() : '','MANUALLY_RECONCILED',outcome === 'confirmed_sent' ? found.values[10] : '','');
  } finally { lock.releaseLock(); }
}
