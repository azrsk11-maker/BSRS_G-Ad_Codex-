# Contact evidence for restricted staff entry

This local builder derives a review copy from the exact retained QA candidate. Staff select Phone, WhatsApp or Email and supply a private evidence code when recording an attempt or confirmed contact. Noncontact proposals carry a null channel. The server records a proposal for owner review under the existing assignment, session and receipt controls. It adds one final journal column, `contact_channel`.

```text
python -B build_candidate.py RETAINED_QA_SOURCE PRIVATE_NEW_DIRECTORY
node test_contact_candidate.cjs PRIVATE_NEW_DIRECTORY
```

The builder verifies all five original file digests, carries the Apps Script manifest and assignment header through byte for byte, and generates a new journal header and a checksum manifest. Keep output private and outside the repository. No workbook or provider connection is used.

The server accepts the legacy field set so an already-open form can recover its matching receipt or save its unchanged proposal once. Such rows have a blank channel and need separate owner evidence before reporting. New contact submissions require an allowlisted channel and an opaque evidence code of up to 128 characters. The original body bytes are still hashed, so a changed channel under the same request ID conflicts.

## Recovery after widening the journal

```text
python -B build_candidate.py RETAINED_QA_SOURCE PRIVATE_RECOVERY_DIRECTORY --recovery
node test_contact_candidate.cjs PRIVATE_NEW_DIRECTORY PRIVATE_RECOVERY_DIRECTORY RETAINED_QA_SOURCE
```

The recovery candidate restores the exact older form and keeps the 26-column journal. It accepts fresh legacy proposals and returns existing receipts for either request format after the usual access and digest checks. A typed request with no saved receipt receives `CONTACT_RECOVERY_REVIEW_REQUIRED`. Reconcile that pending request before re-entering it. A changed payload under an existing request ID still conflicts.

Before any separately authorized QA change, pin the actual source and journal, reconcile pending requests and verify the header migration preserves every existing row and digest. The original 25-column server holds on the expanded journal. Use the reviewed recovery package without restoring an older worksheet over accepted rows. The builder does not migrate or deploy the Sheet.

Use only owner-reconciled contact evidence in the [daily handover](../README.md#private-queue-at-the-dubai-day-close). A staff proposal still needs reconciliation with intake, TEST classification, evidence custody and an opening queue before the report can establish operational results.
