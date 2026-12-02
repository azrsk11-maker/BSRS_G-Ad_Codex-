# Held six-attempt receiver candidate

The derivation accepts only the pinned Version 2 Apps Script bytes and changes exactly one digit in `processLeadOutbox`. It returns the candidate to the local synthetic harness. The committed Version 2 fixture remains intact. The signed wire v1 contract, 26 intake columns, idempotency, quota handling and reconciliation logic are unchanged.

Run `node --test tools/offplan-lead-first/receiver-outbox-candidate/derive.test.mjs`. The tests cover the exact byte change, six attempts with a seventh queued, the one-hour pre-send quota retry, and ambiguous sixth attempts from provider and commit failures. The local comparisons also replayed the Version 2 baseline.

The candidate remains for review. Its extra full-batch attempt runs while holding the lock shared with intake and makes one more quota check, send and pair of durable status writes. The observed lightly loaded trigger schedule does not establish available quota, lock timing under load, provider inbox timing or human capacity. Synthetic sends with finite duration and a busy trigger still crossed 30 minutes. The approval and deployed receiver remain outside this derivation. [Apps Script quotas](https://developers.google.com/apps-script/guides/services/quotas) · [MailApp quota reference](https://developers.google.com/apps-script/reference/mail/mail-app#getRemainingDailyQuota())
