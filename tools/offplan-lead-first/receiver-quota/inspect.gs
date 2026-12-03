function inspectBsreReceiverMailQuota() {
  let remainingRecipientSlots;
  try {
    remainingRecipientSlots = MailApp.getRemainingDailyQuota();
  } catch {
    throw new Error("Receiver recipient quota unavailable");
  }
  if (!Number.isSafeInteger(remainingRecipientSlots) || remainingRecipientSlots < 0) {
    throw new Error("Receiver recipient quota unavailable");
  }
  console.log(JSON.stringify({
    schema: "bsre.offplan.receiver-mail-quota.v1",
    observed_at_utc: new Date().toISOString(),
    remaining_recipient_slots: remainingRecipientSlots,
  }));
}
