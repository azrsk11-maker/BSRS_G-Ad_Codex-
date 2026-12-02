# Held six-attempt receiver candidate

The derivation accepts only the pinned Version 2 Apps Script bytes and changes exactly one digit in `processLeadOutbox`. It returns the candidate to the local synthetic harness. The committed Version 2 fixture remains intact. The signed wire v1 contract, 26 intake columns, idempotency, quota handling and reconciliation logic are unchanged.

Run `node --test tools/offplan-lead-first/receiver-outbox-candidate/derive.test.mjs`. The tests cover the exact byte change, six attempts with a seventh queued, the one-hour pre-send quota retry, and ambiguous sixth attempts from provider and commit failures. The local comparisons also replayed the Version 2 baseline.

The candidate remains for review. Its extra full-batch attempt runs while holding the lock shared with intake and makes one more quota check, send and pair of durable status writes. The observed lightly loaded trigger schedule does not establish available quota, lock timing under load, provider inbox timing or human capacity. Synthetic sends with finite duration and a busy trigger still crossed 30 minutes. The approval and deployed receiver remain outside this derivation. [Apps Script quotas](https://developers.google.com/apps-script/guides/services/quotas) · [MailApp quota reference](https://developers.google.com/apps-script/reference/mail/mail-app#getRemainingDailyQuota())

Two additional VM cases verify that the receiver holds the shared lock during provider sends. A blocked signed intake returns `BUSY` with a 10-second lock request and appends no row. A same-body retry after release returns one stable receipt. Repeating the largest retained attempt time of 2.047 seconds yields 10.235 seconds of modeled send time for five attempts and 12.282 seconds for six. These values exclude other lock work and do not measure live contention or its frequency. The pinned website candidate maps the `BUSY` result to HTTP 503 and its browser holds the body for an explicit same-page retry.

## Review the five-attempt worker that unlocks during delivery

`deriveUnlockedReceiver` verifies the exact Version 2 input and replaces only the outbox worker and its reconciliation function. The signed intake, receipt IDs, 26-column schema and email formatting are inherited byte for byte or preserved in the derived worker. It keeps the five-attempt limit and uses the existing `SENDING` state to reserve one delivery. The reservation is flushed while holding the shared lock. During the provider call the lock is free for signed intake. Another mail worker encountering a fresh reservation returns busy.

The worker reacquires the lock and verifies the lead identity, original payload, state, attempt and timestamp before changing the row. Normal processing uses one batch scan and exact-row reads. The stable lead ID resolves a reordered row. A provider or write exception enters reconciliation. An execution that cannot reacquire leaves the durable reservation for the existing 15-minute stale-send window. Owner reconciliation cannot clear a fresh reservation. Google documents a six-minute Apps Script execution limit. [Apps Script quotas](https://developers.google.com/apps-script/guides/services/quotas)

Run `node --test tools/offplan-lead-first/receiver-outbox-candidate/*.test.mjs` from the repository root in a shell that expands wildcards. Direct worksheet edits are outside ScriptLock. Confirm the owner-controlled changes and retention process cannot race delivery before deployment. Hosted timing, Sheet service costs, Gmail capacity and actual staffed throughput still require current evidence. This review changes no receiver or trigger deployment.

### Compose with the synthetic no-mail-copy retention fence

`deriveUnlockedNoCopyReceiver` accepts the exact Version 2 fixture and the separately generated [synthetic no-mail-copy receiver](../../closed-enquiry-retention/receiver-fence/README.md). It preserves the signed intake, receipt lookup, owner-intent and retention runtime bytes. The new outbox checks the fence under ScriptLock before reserving a send, after returning from the sender and during manual reconciliation. A fresh in-flight reservation stays ineligible for retirement. A changed fence or custody state prevents outcome commit.

This composition is for the synthetic runtime. The [actual-domain receiver](../../website-tracking/g5-receiver-runtime/PROTOCOL.md) keeps its separate source, independent authority and enrollment requirements. Its deployment and direct worksheet changes still require their own controls and acceptance.

### Keep an in-flight reservation outside the worksheet

`deriveDurableMailReceiver` derives a separate review variant from either exact unlocked source. Under ScriptLock it flushes the sheet's `SENDING` state, writes one Script Properties reservation and verifies the stored value before any provider call. The value holds hashed request, lead and receipt identities, an attempt count and a start time. A competing worker holds on that value even when a worksheet edit resets or removes the send record. Matching retries retain the existing receipt. A missing or mismatched row holds creation of the same request ID.

The worker releases the reservation only after reading back a unique matching row with its verified `SENT` state and attempt. A missing or changed row, property failure or uncertain send leaves the batch held. Once the reservation is more than 15 minutes old, manual reconciliation requires the exact original row and an explicit outcome. It preserves any recorded send timestamp and keeps the field empty when no timestamp was observed. The guarded variant also holds no-mail retirement and ambiguous receipt lookup for the leased identity. A malformed reservation holds the sender and intake because the affected request cannot be identified.

The lab covers writes outside ScriptLock during a send. Direct edits after verified completion, real Script Properties persistence and Google service latency remain outside that proof. Before switching either way, the prior worker must be stopped and any outstanding reservation reconciled because older workers do not consult the new property.
