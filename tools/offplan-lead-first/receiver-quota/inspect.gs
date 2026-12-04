function bsreRemainingRecipientSlots_() {
  const remainingRecipientSlots = MailApp.getRemainingDailyQuota();
  if (!Number.isSafeInteger(remainingRecipientSlots) || remainingRecipientSlots < 0) {
    throw new Error("Receiver recipient quota unavailable");
  }
  return remainingRecipientSlots;
}

function inspectBsreReceiverMailQuota() {
  let remainingRecipientSlots;
  try {
    remainingRecipientSlots = bsreRemainingRecipientSlots_();
  } catch {
    throw new Error("Receiver recipient quota unavailable");
  }
  console.log(JSON.stringify({
    schema: "bsre.offplan.receiver-mail-quota.v1",
    observed_at_utc: new Date().toISOString(),
    remaining_recipient_slots: remainingRecipientSlots,
  }));
}

function bsreReceiverQueueProjection_(sheet) {
  const rows = sheet.getLastRow() - 1;
  if (!Number.isSafeInteger(rows) || rows < 0) throw new Error("Invalid queue extent");
  if (rows === 0) return [];
  // Receiver v2 columns 7–9 are status, attempt count and next scheduled attempt.
  const values = sheet.getRange(2, 7, rows, 3).getValues();
  if (values.length !== rows || values.some(row => !Array.isArray(row) || row.length !== 3)) {
    throw new Error("Invalid queue projection");
  }
  return values;
}

function bsreSameQueueProjection_(left, right) {
  const sameCell = (a, b) => a instanceof Date && b instanceof Date
    ? Object.is(a.getTime(), b.getTime())
    : Object.is(a, b);
  return left.length === right.length && left.every((row, index) =>
    row.every((cell, column) => sameCell(cell, right[index][column])));
}

function bsreReceiverOpeningQueue_(rows, quotaReadStarted) {
  const queue = {
    due_queued: 0,
    due_retry_wait: 0,
    scheduled_future: 0,
    invalid_schedule: 0,
    sending: 0,
    ambiguous: 0,
    needs_review: 0,
    recorded_sent: 0,
    unclassified: 0,
  };
  const stateKeys = new Map([
    ["SENDING", "sending"], ["AMBIGUOUS", "ambiguous"], ["NEEDS_REVIEW", "needs_review"], ["SENT", "recorded_sent"],
  ]);
  for (const [status, , next] of rows) {
    if (status !== "QUEUED" && status !== "RETRY_WAIT") {
      queue[stateKeys.get(status) ?? "unclassified"] += 1;
      continue;
    }

    const nextAt = next instanceof Date ? next.getTime() : typeof next === "string" ? Date.parse(next) : NaN;
    if (next === "" || Number.isFinite(nextAt) && nextAt <= quotaReadStarted) {
      queue[status === "QUEUED" ? "due_queued" : "due_retry_wait"] += 1;
    } else {
      queue[Number.isFinite(nextAt) ? "scheduled_future" : "invalid_schedule"] += 1;
    }
  }
  return queue;
}

function inspectBsreReceiverOpeningWindow() {
  let report;
  try {
    const started = new Date();
    const properties = PropertiesService.getScriptProperties();
    const sheetId = properties.getProperty("LEAD_SHEET_ID");
    if (typeof sheetId !== "string" || !/^[\w-]{20,160}$/.test(sheetId) ||
        LEAD_RECIPIENT !== "marketing@blackswanrealestate.ae") throw new Error("Unexpected receiver configuration");

    // Reuse receiver v2's exact tab and header validation. The signing secret is never read.
    const sheet = leadSheet_({ sheetId });
    const before = bsreReceiverQueueProjection_(sheet);
    const mailEnabled = properties.getProperty("MAIL_ENABLED") === "true";
    const quotaStarted = new Date();
    const quota = bsreRemainingRecipientSlots_();
    const quotaFinished = new Date();
    const after = bsreReceiverQueueProjection_(sheet);
    const finished = new Date();
    const same = bsreSameQueueProjection_(before, after);
    const workbookSha = hex_(Utilities.computeDigest(
      Utilities.DigestAlgorithm.SHA_256, sheetId, Utilities.Charset.UTF_8));
    if (!/^[0-9a-f]{64}$/.test(workbookSha) ||
        !(started <= quotaStarted && quotaStarted <= quotaFinished && quotaFinished <= finished)) {
      throw new Error("Invalid observation window");
    }

    report = {
      schema: "bsre.offplan.receiver-opening-window.v1",
      workbook_sha256: workbookSha,
      observation_started_at_utc: started.toISOString(),
      quota_read_started_at_utc: quotaStarted.toISOString(),
      quota_read_finished_at_utc: quotaFinished.toISOString(),
      observation_finished_at_utc: finished.toISOString(),
      remaining_recipient_slots: quota,
      mail_enabled: mailEnabled,
      projected_reads_match: same,
      queue: same ? bsreReceiverOpeningQueue_(before, quotaStarted.getTime()) : null,
    };
  } catch {
    throw new Error("Receiver opening observation unavailable");
  }
  console.log(JSON.stringify(report));
}
