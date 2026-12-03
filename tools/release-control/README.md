# Release packet review

## Daily lead operations report

Use [`daily_operations_report.py`](daily_operations_report.py) with authorized private JSON projections for one completed Dubai intake day. The report joins intake, staff outcomes and observed delivery on opaque receipt identities. Each source is evaluated through the reviewed evidence cutoff, including follow-up that occurred after the intake day.

```text
python3 -B tools/release-control/daily_operations_report.py REVIEW_JSON APPROVED_REVIEW_SHA256 \
  --intake INTAKE_JSON --contacts CONTACTS_JSON --delivery DELIVERY_JSON --now-utc UTC_TIMESTAMP
```

The operator authenticates the custodian, checks coverage and obtains the approval hash separately from the file provider. The review uses schema `bsre-daily-lead-operations-review-v1`. It gives the `business` or `fixture` scope, opaque `approval_ref` and `source_ref`, `dubai_date`, and UTC whole-second values for `evidence_as_of_utc`, `reviewed_at_utc` and `valid_until_utc`. The separate `sources` entries `intake`, `contacts` and `delivery` have `complete` and `sha256`. A complete source has a lowercase SHA-256 of its exact UTF-8 bytes. Set the hash to null for a source whose coverage is incomplete.

- **Intake** is an array of `case_key`, `accepted_event_key`, `accepted_at_utc` and `is_test`. The exact Dubai day is inclusive at the start and exclusive at the end. Retries of an identical receipt fold into one. Conflicting acceptances hold the intake and its dependent sections.
- **Contacts** is an array of `event_id`, `case_key`, `stage`, `channel`, `source_kind`, `source_evidence_ref`, `occurred_at_utc` and `recorded_at_utc`. The `human_attempt` stage requires `authorized_ledger` evidence. The `conversation_verified` stage requires `authorized_ledger` or `contact_provider` evidence. Use `phone`, `whatsapp` or `email` for these stages. The diagnostic `phone_click` and `whatsapp_click` stages require the corresponding channel and `browser_diagnostic`. For `automated_ack`, use `system_ack` and one of `email`, `whatsapp` or `web`. The timing section measures the earliest evidenced human attempt with the existing 10:00–19:00 staffed clock and 30-minute target. Verified conversations have separate counts by case and channel. Clicks and acknowledgments count toward neither measure.
- **Delivery** is an array of `event_id`, `case_key`, `accepted_event_key`, `destination`, `target_record_ref`, `observed_at_utc` and `source_kind`. The private Lead Sheet requires `private_lead_sheet` with `authenticated_sheet_row`. The Marketing inbox requires `marketing_inbox` with `authenticated_mailbox_message`. Delivery is complete per case when exactly one target record exists at both destinations. Multiple target records are exceptions. Outbox status alone supplies no matched inbox message.

Intake, contact and delivery event times accept exact UTC seconds or three UTC fractional digits, such as `2026-12-03T06:00:00.123Z`. Chronology, the Dubai-day boundary and the 30-minute staffed target use actual millisecond precision. Displayed integer durations are rounded up to the next whole second when a fraction remains. Review cutoffs and approval dates stay in whole UTC seconds.

Output contains aggregate counts, the date and cutoff, and any held sections. Incomplete or invalid optional streams leave their counts null while valid sections remain available. Complete reviewed empty sources can establish zero. TEST cases are excluded, and fixture numbers appear only under `fixture_counts`. Exit code `3` indicates a held section.

### Opening first-attempt backlog

To include earlier enquiries awaiting a first human attempt at the start of the day, use review schema `bsre-daily-lead-operations-review-v2`. It adds an `opening_backlog` entry to `sources` with the same `complete` and `sha256` fields. Pass the corresponding private JSON projection with `--opening-backlog BACKLOG_JSON`. Version 1 continues to report the selected day's intake.

The custodian reviews the opening snapshot for complete coverage at Dubai midnight and all in-day attempts on those cases through the evidence cutoff. The projection contains two arrays:

- `cases` uses the intake fields and includes only cases accepted before the selected day that were still awaiting a first human attempt at its opening. Case and acceptance identifiers must be distinct from the selected day's intake.
- `contacts` uses the existing contact fields with occurrences in the selected day from opening inclusive to closing exclusive. Evidence may be recorded later, through the reviewed cutoff. A verified `human_attempt` clears a case from the opening queue. Inbound conversations, clicks and automated acknowledgments preserve its queue status. A reused contact event ID or source occurrence reference across the two validated contact streams makes both contact results unknown.

The result reports the opening case count, the number first attempted during the selected day, and the balance at close. It measures the first-attempt queue for earlier enquiries. A full case-disposition backlog, accountable follow-up and measured capacity require their own operating evidence.

## Private queue at the Dubai-day close

Add `--private-handover-output PRIVATE_DIRECTORY/first-attempt.json` to a version 2 run to create a separate staff handover. Use a new file in an access-controlled directory outside the repository. The command flushes a private sibling file before exposing the complete result, leaving an existing handover untouched. The normal stdout report continues to emit aggregates. The command exits 2 if it cannot publish the private file and exits 3 when the queue or another requested report section is held.

The queue lists opaque case keys for both the opening backlog and the selected day’s intake, oldest first. Each row gives staffed seconds elapsed and whether that exceeds the 30-minute target. Only evidenced human attempts before Dubai-day close clear cases. Attempts after that boundary may still appear in the aggregate report through its review cutoff. TEST cases are excluded, and inbound conversations, browser clicks and automated acknowledgments leave cases in the queue.

The private file records the review digest and exact exclusive close in `at_utc`. When intake, contact or opening evidence is incomplete or conflicts, `cases` is null. An empty reviewed list means zero pending cases in those complete sources at close. Delivery has its own evidence and holds. This queue does not establish current status after the cutoff or track contact disposition after the first attempt.

Use an authorized receiver extract to reconcile the lead, accepted event and acceptance time. Establish TEST classification separately before including cases. Staff contact evidence needs the approved channel, actual attempt time, record time and owner-reconciled event identity. A proposal in the staff journal alone supplies neither verified channel nor a completed attempt. Carry-in cases require reviewed coverage of the previous backlog or complete earlier intake and attempt history.

### Use a reviewed receiver extract

The `--intake` file and the opening backlog’s `cases` member also support `bsre-reviewed-receiver-intake-v1`. Supply an object with `schema`, `values` and `classifications`. In `values`, use the exact header row `["lead_id", "event_id", "accepted_at_utc"]` followed by the approved rows in that order. These are columns B through D of the receiver’s lead tab. Export only the authorized date and case scope. Keep the original UTC timestamp and omit the other columns.

For every physical receipt supply one classification with `lead_id`, `event_id`, `status` and `review_evidence_ref`. Use `GENUINE` only for a verified intake receipt and `TEST` for an identified test receipt. An unknown classification, crossed pair or duplicate lead or event holds the intake. The existing daily approval pins the complete extract and decisions together. An opening extract still needs reviewed proof of which older cases were awaiting first contact on that day.

### Use a reviewed staff journal

The day’s `--contacts` file or the opening backlog’s `contacts` member can contain an object with `schema` set to `bsre-reviewed-staff-contacts-v1`, `rows` and `decisions`. The existing daily approval binds the exact file, including the intake and journal coverage reviewed by the owner. A plain contact array remains supported.

- Project only the fields in `ROW_FIELDS` in [the adapter](reviewed_staff_contacts.py) from in-scope contact proposals and their corrections. Use the Sheet’s blank strings and actual boolean values. Leave out names, contact details, notes and unrelated journal entries. Carry the saved request digest as a source fact and retain its original evidence privately.
- Supply one decision per journal ID with `journal_id`, `status` and an opaque `review_evidence_ref`. For a contact proposal, use `INCLUDE` after verifying its activity, channel and evidence source, or `EXCLUDE` after confirming it should contribute no contact. A missing channel or evidence code cannot supply an included event.
- Mark a correction `CORRECTION_RESOLVED` only after resolving it against its target contact. Supply that target row and its final inclusion decision. For a corrected factual outcome, use a separately evidenced contact record. The adapter never takes an event from the correction text or timestamp. A correction pointing to another correction, missing target, duplicate receipt or uncovered row holds the source.

An included attempt contributes to first-response timing. An included confirmed contact contributes to the conversation count. TEST handling uses the separately reviewed intake. The adapter runs offline and returns aggregates through the existing command. It does not authenticate an owner or read a live workbook.

### Use reviewed delivery captures

The `--delivery` file also supports an object with `schema` set to `bsre-reviewed-delivery-captures-v1`, `sheet_rows` and `inbox_messages`. The daily review pins the complete file. Use the exact capture fields in [the adapter](reviewed_delivery_captures.py). Each capture uses its own opaque `capture_ref`. Keep the same verified `row_ref` or `message_ref` when reading the same destination record again.

- For Sheet delivery, project only the literal `lead_id`, `event_id` and `accepted_at_utc` cells in that order. Bind the row reference to the reviewed receiver worksheet and readback.
- For inbox delivery, retain the actual receipt time, sender, recipients, Inbox labels, Google's authentication results and the three exact receipt lines. Omit the rest of the message. The adapter checks the Real Estate no-reply sender, Marketing delivery and aligned DKIM and DMARC. The receipt time must fall between acceptance and observation.

Both destination captures must match the reviewed pair and acceptance timestamp. A second distinct row or message for the same case remains a delivery exception. Existing normalized event arrays remain supported. The report excludes TEST cases from aggregate totals. To confirm a TEST delivery, verify that the individual TEST has one actual Sheet capture and one actual inbox capture before relying on those totals.

## Original four-campaign release packet

The packet below covers the original AED2,000 average daily UAE portfolio. The later AED2,500 off-plan plan uses its separate [Ads account readback](../offplan-lead-first/README.md#read-only-ads-account-settings-verification) and [hosted route checks](../offplan-lead-first/README.md#hosted-native-route-readback).

This read-only tool checks the internal consistency of a proposed production release. It **always returns `execution_allowed:false` and `release_authorized:false`**, including for a completely consistent packet. JSON assertions cannot authenticate the owner, a reviewer, business evidence, provider state or deployment permissions. There is no network client, deployment job, credentials store or production writer.

This implements part of Master sections 18/21/24 and [the repository governance contract](../../docs/GOVERNANCE.md). It does not close the open [owner decisions](../../docs/decisions/OWNER_DECISIONS.md) or the live acceptance gates. The seven additional named gates summarize source truth, keyword scope, durable routing/retry, retention/recovery, staffing, qualification history and scoped rollback. They supplement the supplied WT tests; the supplied specification files are unchanged.

## Checks

- `WT-002` requires the [page-level tracking matrix](../website-tracking/TRACKING_MATRIX.md), bound to the exact reviewed page/CTA/configuration inventory. Global PASS receipts or page-ID lists cannot substitute for each page's results. Missing evidence holds the packet; consistency does not authenticate execution or authorize release.
- Separate `WEBSITE_PUBLICATION`, `TRACKING_PUBLICATION`, `ADS_CONFIGURATION` and `ADS_ACTIVATION` actions. Website/tracking records cannot carry media authority; an Ads configuration request cannot silently enable campaigns.
- Exact reviewed Git commit, clean checkout, bounded artifact hashes and membership in that commit. Ignored files cannot masquerade as reviewed source. Evidence is separate from source artifacts to avoid a commit/hash cycle.
- Stable `BSRE-C0001`–`BSRE-C0360` / `BSRE-LP0001`–`BSRE-LP0360` pairs; unique native page IDs, campaign IDs and same-origin canonical URLs. These are validation rules, not fabricated live mappings.
- Exact known GA4/GTM destinations, version transition, normalized configuration diff and launch privacy/bidding constraints. Unknown change operations are held; the diff cannot contradict safe-mode summaries. Actual conversion-action semantics/labels and raw tag payloads still require authenticated evidence and review.
- Current four new campaign IDs only, all four for activation, exact account/budget pools and before/after state. At least the 16 frozen legacy campaigns remain paused/removed and unchanged. Broader cohorts or a replacement baseline require a reviewed policy revision after owner decisions; do not silently expand this allowlist.
- Evidence bound to proposal digest, commit, full page scope, reviewer, method, observation time and expiry. Missing, partial, expired or unit-test-only results cannot close runtime gates. The approval window cannot outlive the evidence.
- Independent approval of the exact PR head and successful results for `offline-validation`, `native-wordpress-check` and `isolated-native-wordpress` on that commit. The isolated lab is a release-packet requirement in addition to the two documented branch protection checks. Owner decisions and the separate release statement bind the exact proposal and packet. Local identity strings remain unauthenticated.

- Rollback versions and page scope, preservation of accepted records/outbox, no old-campaign reactivation, retention reapplication and the adopted 30-day recovery window.

For Ads activation, `RETENTION_RECOVERY` must reference the reviewed exact-copy reconciliation for the marketing mailbox and a completed restore rehearsal. Record the owner-controlled manifest mode from issue #10, a maximum 30-day recovery window, and evidence that deletions are reapplied before restored services reopen. The reviewer checks the underlying evidence. The packet does not grant mailbox access or authorize a production purge.

For Ads activation, `QUALIFICATION_HISTORY` must reference reviewed qualification history and authenticated readbacks of the restricted source access and Data Manager schedule. Bind the route to Real Estate account 573-038-4686 and action 7878013428 using GCLID only. Verify that the connection identity can access only the dedicated export and cannot reach the private intake workbook. Keep the gate open if that restriction is unverified. Reconcile genuine eligible conversions separately when available. See the [tracking readback](../../docs/audit/TRACKING_CONFIGURATION_READBACK_2026-11-08.md).

The isolated workflow includes changes under `tools/release-control/` in its pull-request path filter. This allows a PR changing only the release checker to obtain the exact-head evidence the checker requires.

Website/tracking preflight requires WT-001 through WT-030 and the seven additional gates. WT-031/032 require actual publication/readback evidence and remain **post-publication obligations**, not manufactured preflight passes. Ads actions require that publication evidence already exists. Production readback must still follow every authorized operation. A consistent packet is not evidence that a deployment happened.

The current policy retains the Master's full 14,000/14,000 reviewed-count gate. Owner issue #1 must resolve the pilot-versus-full-library question before any relaxation is designed and reviewed. Historical draft candidates do not satisfy it. All seven currently open owner decisions are held by this initial packet policy; future applicability changes require review.

## Ads activation evidence

Collect fresh evidence in account 573-038-4686. Bind each result to the proposal and reviewed commit, and capture the source and observation time before reducing it to the packet fields.

Activation requires [owner decision #11](https://github.com/azrsk11-maker/BSRS_G-Ad_Codex-/issues/11) option A, with the exact issue comment and proposal digest recorded in the packet. Option B holds this launch. The packet's `language: en` records the required language of the reviewed creative, keywords and destinations. Google documents automatic language matching for Search and says legacy language criteria do not govern serving. A dash in the UI or a legacy API criterion cannot certify English-only targeting. A bounded scan of the dated launch inventory found no non-Latin letters in 114 ad copy components and 82 keyword rows, and identified six distinct native destinations. This is a script check for review. It does not establish English language quality, the language of the current landing pages, or audience eligibility. [Google Ads language criteria](https://developers.google.com/google-ads/api/docs/targeting/criteria?hl=en#language_targeting_criteria)

| Check | What the operator verifies | Packet result |
|---|---|---|
| Campaign inventory | Match all four launch IDs and the [frozen legacy inventory](../../docs/audit/CAMPAIGN_STATUS_BASELINE_2026-11-07.json). Read the existing Search settings, CPC caps and AED 1,200 / 400 / 300 / 100 average daily split. | Campaign before/after records differ only by the four status changes. Legacy campaign rows retain their recorded Paused or Removed status. |
| Brand | Read the exact Brand ad and its landing URL from the Ads table. Use the policy approval status. Ad strength is a separate field. | `BRAND_POLICY` binds account, campaign, ad group, ad, URL and Approved status. |
| Ad groups, ads and keywords | Export the reviewed children by campaign. Compare the exact IDs and parent assignments to the [ad](../../docs/audit/ACCOUNT_AD_URL_READBACK_2026-11-07.json) and [keyword](../../docs/audit/KEYWORD_URL_READBACK_2026-11-07.json) inventories. Use entity status. A paused parent can prevent serving even when a child is enabled. | `SERVING_CHILDREN` records exact enabled IDs and the per-campaign split for six groups, six ads and 82 keywords. |
| Effective negatives | Read the four campaign exclusion tables and all applicable shared, account and manager controls. Compare exact text, match type and scope with the reviewed positive library and protected searches. Confirm the legacy list is unattached. See the [historical reconciliation and counterexamples](../../docs/audit/HISTORICAL_NEGATIVE_PROTECTED_PROBE.md). | Activation `KEYWORD_SCOPE` requires `AUTHENTICATED_CONFIGURATION_READBACK` and `effective_exclusions` with account ID, a readback reference, all four sorted campaign IDs, account and manager review, legacy list unattached, and zero unresolved effective conflicts. |
| Account and effective assets | Compare the [17 account holds](../../docs/audit/asset-audit-2026-11-07/README.md) by Item ID. Inspect inherited associations that can apply to the four campaigns. | `ASSET_HOLDS` records paused statuses and the count of unreviewed effective assets. |
| Automation | Inspect rules, scripts, solutions and auto-apply. Identify relevant manager-level automation and external writers with the account owner. | `AUTOMATION` covers all those surfaces. A missing readback leaves the gate open. |

On 8 November 2026, direct HTTPS requests to all six destinations in the dated ad inventory returned HTTP 200 at the original URL, with `html lang="en"` and English page titles. This verifies the observed page language signals and availability. Full rendered copy, editorial approval and automatic Search audience behavior remain outside that check.

The dated campaign and keyword readbacks showed paused children. If a fresh readback confirms that state, prepare a separate configuration proposal while the parent campaigns are paused. Keep the preflight evidence open until the relevant operation has explicit authorization and a verified readback.

The dated negative export can guide comparison. Collect a fresh effective-exclusion readback within the activation proposal's evidence window. If manager visibility is missing, leave `KEYWORD_SCOPE` open and record the missing scope. The validator checks packet consistency. The reviewer verifies the underlying readback and protected-query reconciliation.

The activation staffing gate requires owner-reviewed references to a completed rehearsal and measured daily capacity. Compare capacity with the reviewed enquiry load at the full launch allocation. Record daily 10:00–19:00 Dubai coverage and the instruction to pause during uncovered absences or unmanageable backlog. The stated 300 enquiries per day remains an estimate until measured. Use the [staff rehearsal worksheet](../../docs/audit/STAFF_REHEARSAL_WORKSHEET.md) to collect the evidence.

## Use

```text
python -B -m unittest discover -s tools/release-control -p "test_*.py"
python -B tools/release-control/release_packet.py <private-packet.json> --root <clean-checkout>
node --test tools/release-control/*.test.mjs
node tools/release-control/validate_gate_matrix.mjs docs/audit/CURRENT_GATE_MATRIX_2026-11-12.json
```

The CLI prints a compact JSON result to stdout. Exit 0 means only `packet_consistent:true`; it never means "deploy". A release mechanism must independently verify the exact owner comment, author and current permissions, PR/check states, revocations, evidence and protected environment approval immediately before the exact separately authorized action. **No such release mechanism is provided here.**

The Node validators are offline safeguards: they validate the current status matrix and staff-evidence contract, but always return `release_authorized:false`. They do not replace owner-reviewed evidence, native browser acceptance, GitHub review, or separate production/Ads authorization.

The envelope has `schema_version`, `proposal`, `evidence`, `review`, `decisions` and `approval`. First hash the proposal with `digest()`. Evidence and decisions reference that digest. Then hash the envelope excluding `approval`; the owner's exact action statement names that packet digest. Code artifacts belong to the reviewed commit. Post-commit evidence can be kept in an ignored/private location within the evidence checkout; hashes are pinned in the packet. Publish only a sanitized review record to GitHub; never upload private source evidence or client data.

Tests build clearly synthetic fixtures in temporary directories and exercise the complete shape. These are test inputs, **not approved releases or usable production records**. No synthetic fixture is submitted to Google. Metadata JSON is limited to 2 MB; artifact hashing streams files up to 64 MB so full provenance-bearing keyword files can be reviewed without loading them into context. Unsafe paths, symlinks, duplicate JSON keys, nonfinite numbers and unsupported file types are rejected. Artifact/evidence provenance is structural only; source truth remains an independent acceptance obligation.

Production approval, actual WordPress builds, provider/runtime acceptance, Ads configuration semantics, staff capacity and the complete keyword masters remain blocked. A local consistency check and a green CI run must never be represented as production readiness.

For a website publication packet, the owner-reviewed `SOURCE_TRUTH` receipt must still include `native_page_sources` with exactly one entry per proposed `page_id`. Each entry carries `service_or_inventory_ref`, `claims_review_ref`, `asset_rights_review_ref` and `update_owner_ref`; use an explicit rights reference for text-only pages. These opaque references alone no longer satisfy the gate.

Also supply `page_content_inventory` and `content_evidence_ledger` as exact `{path, sha256}` file references. The inventory is a committed proposal artifact with exactly `{schema_version: 1, target_origin, pages}`; each page has exactly `{page_id, campaign_key, content_file}`. `content_file` is a unique, nonempty UTF-8 `.html` or `.md` artifact (at most 2 MB), also present in the reviewed commit and proposal artifacts. Its raw SHA256 binds the content ledger to the exact proposed copy. A shared container file cannot stand in for individual page bytes. Existing packet limits still apply, so prepare bounded publication batches.

The private ledger follows [the content evidence contract](../content-evidence/README.md). The checker recomputes eligibility using the current evaluation clock; it never trusts a supplied PASS summary. Source/review observations cannot postdate the gate receipt, and the receipt cannot outlive any underlying source. Changed copy, evidence or review bytes require corresponding renewed review. Known stale, missing, unavailable or uncertain evidence holds the affected copy; service/advisory offers do not require buyer-side stock. UTC aliases are normalized for clock comparisons only; original ledger bytes remain bound by their hashes.

Do not commit underlying private business evidence or the private ledger. Keep the review packet and evidence in an approved protected location compatible with the existing safe-reference rules. No private document is fetched automatically. Structural consistency does not authenticate a consultant, complete asset discovery, facts, property-marketing rights, jurisdiction-specific permits or an owner approval. Actual rendered-page, provider and production acceptance remain mandatory, and this checker still cannot publish or authorize anything.
