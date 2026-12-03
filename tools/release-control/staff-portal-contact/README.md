# Contact evidence for restricted staff entry

This local builder derives a review copy from the exact retained QA candidate. Staff select Phone, WhatsApp or Email and supply a private evidence code when recording an attempt or confirmed contact. Noncontact proposals carry a null channel. The server records a proposal for owner review under the existing assignment, session and receipt controls. It adds one final journal column, `contact_channel`.

```text
python -B build_candidate.py RETAINED_QA_SOURCE PRIVATE_NEW_DIRECTORY
node test_contact_candidate.cjs PRIVATE_NEW_DIRECTORY
```

The builder verifies all five original file digests, carries the Apps Script manifest and assignment header through byte for byte, and generates a new journal header and a checksum manifest. Keep output private and outside the repository. No workbook or provider connection is used.

The server accepts the legacy field set so an already-open form can recover its matching receipt or save its unchanged proposal once. Such rows have a blank channel and need separate owner evidence before reporting. New contact submissions require an allowlisted channel and an opaque evidence code of up to 128 characters. The original body bytes are still hashed, so a changed channel under the same request ID conflicts.

The 25-column deployed source checks for its exact header. Before any separately authorized QA change, pin the actual current source and journal, and reconcile pending requests. Review the exact 26-column header and preserve every existing row and digest. The old server will hold on the widened header. A rollback needs a server that accepts the widened header while preserving all accepted rows, or the portal must remain unavailable until recovery is reviewed. This candidate does not apply a Sheet migration or authorize deployment.

Use only owner-reconciled contact evidence in the [daily handover](../README.md#private-queue-at-the-dubai-day-close). A staff proposal still needs reconciliation with intake, TEST classification, evidence custody and an opening queue before the report can establish operational results.
