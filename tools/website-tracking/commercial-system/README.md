# Offline commercial report prototype

`report.mjs` implements a small, dependency-free calculation over a **verified, sanitized export supplied by the owner**, without reading any real business record or making network calls. No finance policy is assumed to have been approved. It returns `BLOCKED` and `metrics: null` if a policy decision or required source completeness is missing. A successful calculation remains an offline result requiring finance reconciliation.

The module checks explicit input assertions; it does not authenticate their author, prove ledger completeness or inspect the GitHub decision register. A production caller must establish those facts and resolve the policy approval reference before supplying `verified`/`approved` flags. Test fixtures are not approvals or verified business records.

The supported policy is deliberately explicit: gross collected commission including VAT; refund figures excluding refunded VAT; VAT and pass-through deducted once; agent/referral/direct costs supplied separately and not already netted; actual Ads media cost excluding VAT; separate non-media acquisition cost; and transaction allocations in millionths summing to exactly one. These are **synthetic fixture settings**, not approved BlackSwan accounting treatment. Finance must confirm a compatible policy or request a separately tested alternative. Do not substitute blanks with zero or run real figures through the fixture policy.

Implemented controls:

- Canonical transaction identity across buyer/seller acquisition, exact duplicate suppression and changed-record conflict detection. Allocation weights are combined once and preserve monetary minor units with deterministic rounding.
- Actual collection is distinct from contractual closing and pipeline value. Installments do not create multiple transactions within a reporting window. Property sale price is an unsupported field and cannot become brokerage revenue.
- Net brokerage revenue = collected commission minus supplied VAT, refunds and true pass-through; contribution further subtracts separate payouts/direct costs. Post-acquisition contribution also subtracts separate non-media costs and unique campaign/day media spend. No VAT rate or commission rate is invented.
- First-ever confirmed qualification counts each canonical person once across roles; a person with any unresolved history row is held from the total, an earlier verified qualification contradicts a later claimed first-ever qualification, and opportunity counts remain separate.
- Qualification/opportunity/allocation rows support `source_class: ads | other | unknown`. Known other-source outcomes remain `OTHER_SOURCE`; genuine unknowns remain `UNKNOWN_SOURCE`; verified Ads source without a campaign mapping remains `ADS_UNMAPPED`. An omitted class defaults only to Ads when a campaign is present and unknown when null. Never use null to hide known organic/other-source evidence. Media spend is always Ads scope and uses `ADS_UNMAPPED` if its campaign is missing.
- Timestamp-aware, inclusive-start/exclusive-end reporting; windows must use Dubai-day boundaries because the spend grain is daily. All money inputs are nonnegative integer minor units, while refund-driven negative net contribution is allowed. Final and intermediate money arithmetic reject unsafe integers. Zero denominators return null.
- Period spend per period first qualification is descriptive. Both campaign and account ratios are withheld while any supplied qualification history is unresolved. Verified counts and spend remain available. The campaign ratio requires a mapped Ads campaign. Unmapped Ads counts and spend still contribute to the account-level period ratio when eligible. No cohort CPQL, new-collected-customer CAC, mature funnel rate, pipeline ROAS, payback or collection-lag conclusion is inferred.

Remaining requirements: finance owner and approved actual treatment; verified ledgers/export permissions and full-history canonical person audit; stable receipt/cost transaction IDs; dedup against prior exports and provider reversals; actual source freshness and cohort linkage; evidence-backed segment classifications and actual separate segment economics; consent-eligible conversion import rules. The prototype neither edits financial records nor transmits financial or contact data to Google.

## Executed whole-history audit

`commercialReportFromHistory(financeInput, policy, historyOptions)` now integrates the existing [qualification audit](../../qualification-history/README.md#commercial-report-integration) with these calculations. `financeInput` has the existing verified finance/export/window/completeness fields, without `qualifications` or `qualification_audit`. Base finance-policy, verified-export and source-completeness blockers return before any private history file or interpreter is accessed.

`historyOptions` has exactly `python`, `ledger_path`, `source_review_path` (a private absolute path or explicit null), `business_review_path` and `now_utc`. The evaluation clock is explicit UTC (`Z` or `+00:00`) with at most six fractional digits, matching Python's microsecond precision; sub-millisecond changes invalidate receipt reuse. Select an existing reviewed **trusted Python executable**. The two required history files and optional source review must be regular files outside the source checkout. The business-review contract binds exact source bytes, complete-history review, an authoritative retention-history marker and an actual evidence freshness window. The audit and core/schema/classifier hashes are pinned in `history-bridge.mjs`; changed producer bytes require review and a deliberate pin update.

The bridge executes the actual bounded Python audit, checks input hashes before/after execution and against its provenance, limits combined stdout/stderr to 2 MiB and execution to 30 seconds, suppresses child stderr and produces an immutable in-memory receipt. Handwritten JSON, a deep clone or independently supplied first-ever booleans cannot enter this executed-audit branch. WeakSet branding and byte hashes are call/provenance controls, not authentication of an arbitrary chosen executable or proof that source assertions are true. The caller must protect its runtime, code and input custody and supply an accurate evaluation clock.

The same canonical person is counted once across all roles over the entire supplied history before filtering inclusive Dubai dates. An earliest tie or other unresolved historical business hold anywhere blocks the audited report. Truncated/replaced files fail exact-byte binding; stale/future review, incomplete/unreviewed history and unknown/incomplete retention markers hold it. The 10,000-row bound cannot represent larger genuine history by taking a recent slice; that requires a separately reviewed ingestion design.

Audited counts preserve Ads, other and unknown sources independently of optional advertising permission or export readiness. Native-campaign counts derive only from the existing validated source-review rows. They appear under `qualification_evidence.native_campaign_counts`; they are not mapped to invented `BSRE-Cxxxx` identities. Audited Ads totals enter `ADS_UNMAPPED`, so mapped campaign qualification ratios stay null while eligible account-level descriptive spend ratios can be calculated. Missing source evidence remains unknown and cannot become Ads demand.

The old row API remains available for existing explicitly verified callers and synthetic tests; its output says `CALLER_ASSERTED_ROWS_NOT_AUTHENTICATED`. The integrated branch says `EXECUTED_PINNED_LOCAL_HISTORY_AUDIT`, carries fixture classification and still states `source_truth_independently_verified:false` and `google_upload_supported:false`. All results remain offline and unreconciled with the provider. No Google-ready source, genuine import, release approval, production access or approved finance treatment is inferred. The advertising queue is not an input to this business report.

```javascript
import {commercialReportFromHistory} from './report.mjs';
const report = await commercialReportFromHistory(reviewedFinanceInput, reviewedFinancePolicy, {
  python: trustedPythonExecutable,
  ledger_path: privateFullHistoryPath,
  source_review_path: privateSourceReviewPathOrNull,
  business_review_path: privateBusinessReviewPath,
  now_utc: actualEvaluationTime,
});
```

The helper returns aggregate report data without raw person, lead, outcome, contact or click records. Its `qualification_evidence` retains the aggregate schema, evaluation/review times and byte/component provenance alongside the native-campaign counts. Finance aggregates, source dates/counts and evidence hashes can still be private business information; do not publish them or transmit them to Google. It does not write report files, send messages, schedule work or change either ledger. A local receipt must be freshly generated for its exact evaluation clock and report window; it is not a reusable source certificate.

Run `node --test commercial-system/report.test.mjs` from the parent directory. All records, dates, amounts and approvals in tests are explicitly synthetic; no actual performance is represented. Source requirements are Master Plan v3 sections 15–16 and 19. The source pack's illustrative arithmetic is not used as the company's policy or forecast.

Run `python -B -m unittest discover -s tools/qualification-history -p 'test_commercial_integration.py' -v` from the repository root for the actual Python → Node → pinned Python path. Tests use temporary labelled synthetic files and a trusted local interpreter. They cover count/source/campaign reconciliation, original-first window ordering, permission independence, history/tie/retention/freshness holds, exact-byte truncation rejection, receipt replay/window rejection, private path boundaries and unchanged finance prerequisites.

## Explicit segment economics

`commercialReportBySegment(input, policy, classification, {now_utc})` adds `segment_report` while retaining the complete unchanged base report. Existing input row schemas stay exact: do not add a segment field to a spend, transaction, collection, qualification or opportunity row. All base finance-policy, verified-source, whole-history and deduplication requirements still apply. A base blocker returns before touching classification data. A missing, unapproved, stale, incomplete, conflicting or input-mismatched classification returns `segment_report.status: HELD` and `segments: null`; usable base totals remain available.

The six disjoint acquisition categories implement Master Plan section 16:

| Key | Explicit classification meaning |
| --- | --- |
| `residential_purchase` | Residential ready/secondary purchase acquisition |
| `offplan` | Residential off-plan purchase acquisition |
| `residential_rental` | Residential tenant/rental acquisition |
| `commercial_purchase` | Commercial purchase acquisition, ready or off-plan |
| `commercial_lease` | Commercial occupier/lease acquisition |
| `owner_mandate_acquisition` | Seller/landlord instruction acquisition |

These are reporting categories, not automatic campaign, property-type or role inferences. An owner acquisition allocation and its buyer/tenant acquisition allocation may belong to different categories for the same transaction; they retain the already approved transaction weights rather than each receiving full commission or a full transaction. Unsupported or ambiguous classifications remain held. Actual business classifications, accounting treatment and approval remain owner/Finance decisions in issue #3. No production configuration or approval is supplied by this implementation.

Every included entity needs an explicit evidence reference and one category in an external classification export. The exact entity shapes below bind to real inputs after existing canonical deduplication, first-ever selection and report-window filtering. No entity identifier or evidence reference is returned in the aggregate output.

| Entity | Required `entity` object |
| --- | --- |
| Daily Ads spend | `{kind:'spend', campaign_key, date}` |
| Transaction acquisition allocation | `{kind:'transaction_allocation', transaction_ref, campaign_key, source_class}` |
| Canonical person's counted first qualification | `{kind:'qualification', person_ref, campaign_key, source_class}` |
| Counted opportunity | `{kind:'opportunity', opportunity_ref, campaign_key, source_class}` |
| Executed audit's qualification bucket | `{kind:'audited_qualification_bucket', day, source_class, native_campaign_id}` |

`source_class` is explicitly `ads`, `other` or `unknown`, preserving the validated input attribution. Missing row source class resolves exactly as in the base report: a present campaign means Ads and a null campaign means unknown. Spend is always Ads. A transaction allocation also classifies its allocated collections and costs, preserving the existing integer rounding; it never reallocates a cost independently. A repeated identical mapping is suppressed; changed mappings or evidence references for the same entity conflict. Unknown segment (`null`), nonexistent/out-of-window entities, omitted included entities and extra fields hold results. Uncounted repeated/unresolved history does not create new classification entities.

An audited bucket is identified by the exact Dubai day, source class and native campaign ID from the executed, pinned history audit; other/unknown sources use `native_campaign_id:null`. A bucket may be classified only when independent evidence establishes that **the whole bucket belongs to one segment**. Mixed or unreviewed buckets cannot be split by invented per-person shares or duplicate rows; leave them unclassified and hold the segment result until a separately reviewed finer-grain history integration exists. Native campaign IDs remain `ADS_UNMAPPED` in finance attribution; this API does not manufacture a `BSRE-Cxxxx` crosswalk. Source unknownness and property-segment unknownness are different: a genuinely unknown acquisition source may have an independently evidenced property segment, and remains unknown-source in that segment.

The classification document has exactly these fields:

```javascript
const classification = {
  schema: 'bsre-commercial-segment-classification-v1',
  verified_export: true,                 // caller's source assertion, not authentication
  source_ref: actualClassificationExportReference,
  finance_source_ref: input.source_ref,
  finance_policy_approval_ref: policy.approval_ref,
  finance_input_sha256: segmentFinanceInputHash(input),
  from: input.from, to: input.to,
  reviewed_at_utc: actualReviewTime,      // Z or +00:00, at most six fractional digits
  valid_until_utc: actualReviewExpiry,
  rows: [{entity: actualIncludedEntity, segment: actualReviewedSegment,
    evidence_ref: actualEvidenceReference}],
};
```

Import the two binding helpers from `segments.mjs`. They hash canonical JSON with separate domains, reject getters/non-JSON values and excessive nesting, and do not approve anything. Input binding covers the entire finance input, including retained history and any executed audit aggregate, not just its period totals. Classification binding covers every field above, including freshness and evidence references. A changed input or document requires an explicitly renewed review; computing a new hash is not approval.

The caller's protected policy must additionally carry an explicit classification approval, separate from the existing finance-treatment approval:

```javascript
const policyWithClassificationApproval = {...policy, segment_classification: {
  approved: true,
  approval_ref: actualClassificationDecisionReference,
  classification_sha256: actualApprovedClassificationHash,
}};
const report = commercialReportBySegment(input, policyWithClassificationApproval,
  classification, {now_utc: actualEvaluationTime});
```

A bare `reviewed:true` is unsupported. The approved hash must equal `segmentClassificationHash(classification)`, and the document must bind the current finance source, policy reference and exact report window. Freshness is inclusive review/exclusive expiry at the explicit evaluation clock, including microseconds. Caller-supplied approvals, source assertions and clocks remain a trust boundary: this local module cannot authenticate authors, resolve issue #3, certify business evidence or establish source completeness. Output says `CALLER_ASSERTED_HASH_BOUND_CLASSIFICATION_NOT_AUTHENTICATED`, `author_independently_verified:false`, `source_truth_independently_verified:false` and `google_upload_supported:false`. Keep classification exports private; they contain join identifiers. No contact, free-text notes or raw evidence fields are supported.

Each of the six rows contains actual classified media spend, collected net revenue, contribution, non-media acquisition cost, post-acquisition contribution, first-ever qualified people, opportunities and allocated transaction weights. Source-class and original-attribution breakdowns preserve Ads, other, genuinely unknown and unmapped Ads separately. Their sums must reconcile to every original base attribution row before the result can be calculated. Transaction measures are millionth weights, not duplicated full transaction counts. Period Ads spend per first Ads qualification remains descriptive and null for zero denominators or any unresolved qualification history. Original-attribution source rows also require a mapped Ads campaign for this ratio; `ADS_UNMAPPED`, other and unknown rows remain null. Complete segment and Ads-class aggregate ratios may include unmapped Ads qualifications without inventing a campaign link. No cohort CPQL, allowable CAC, future probability, pipeline ROAS, finance policy or automatic budget change is inferred. Empty segments are explicit zero aggregates over a complete classified input, not evidence of absent business activity.

`commercialReportFromHistoryBySegment(financeInput, policy, historyOptions, classification)` runs the same pinned history audit and passes its receipt to this branch. Its document must bind that exact aggregate, evaluation clock and source; an earlier receipt from unchanged inputs at that exact clock has deterministic fields but still requires the current execution's branded receipt. For a single execution in a controlled application, use `readQualificationHistory()` from `history-bridge.mjs`, build the audited input, resolve its actual external classification approval, and call `commercialReportBySegment()` while that exact clock/review remains valid. Cloned or handwritten audit objects still fail existing branding checks. Neither path changes advertising permission or conversion-import eligibility.

Run the two local Node suites from the repository root:

```text
node --test tools/website-tracking/commercial-system/report.test.mjs tools/website-tracking/commercial-system/segments.test.mjs
```

The new tests use independently calculated synthetic amounts in all six segments, buyer/seller rounding and duplicate suppression, negative refunds, exact input/approval binding, source separation, unknown/conflicting classification holds, unchanged base output and rejected contact fields. A real pinned Python audit test uses temporary synthetic files only. Set `BSRE_TEST_PYTHON` to an existing trusted executable if `python` is unavailable; missing Python is an explicit capability skip, never native acceptance. Review references, finance treatment and amounts in tests are synthetic and are not company decisions or results.

## Standard Search media exposure planning

`media_exposure.py` reconciles the five prepared off-plan budget pools against the tracked launch plan and saved paused configuration. Run either command from the repository root.

```text
python3 -B tools/website-tracking/commercial-system/media_exposure.py
python3 -B tools/website-tracking/commercial-system/media_exposure.py --unchanged-full-month
```

By default, the calculator leaves the modeled daily and monthly exposure unknown. Use `--unchanged-full-month` to model five standard Search budgets that stay fixed for an entire calendar month. The daily scenario uses twice the average daily budget. The monthly scenario uses 30.4 times each pool's average daily budget, rounded up to the next whole fil. Both amounts exclude VAT. Use the Google Ads Budget Report for the intended dates when campaigns start partway through a month or budgets change. [Off-plan planning basis](../../offplan-lead-first/README.md#media-spend-planning)

Supply `--approved-monthly-media-fils` and `--approved-monthly-cash-risk-fils` only with Finance-approved ceilings. Supply `--verified-monthly-cash-exposure-fils` from independently verified billing evidence, including applicable VAT and charges. Use nonnegative integer fils, including explicit zero, and verify the evidence covers the same month and scope as the corresponding ceiling. Omitting either input to a comparison leaves it `UNKNOWN`. Evaluating actual exposure requires the date-specific billing evidence and confirmed accounting treatment. Release and spend require separate authorization. [Finance decision DEC-03](../../../docs/decisions/OWNER_DECISIONS.md)

```text
python3 -B -m unittest discover -s tools/website-tracking/commercial-system -p 'test_media_exposure.py'
```

## Weekly commercial entry point

`weeklyCommercialReport(input, policy, options)` composes one report for seven completed Dubai calendar days. Use the standard sanitized commercial export and approved finance policy. Set `options.now_utc` to the evaluation time. All sections use the same window and clock.

- Supply `postingCrosswalk` and the separately authenticated `approvedPostingCrosswalkHash`. The [posting reconciler](collection-postings.mjs) binds the original complete collection export to one canonical posting per reviewed finance occurrence. Exact repeats and explicit aliases collapse. Separate installments with equal amounts retain their own posting IDs. The report runs on the reconciled input and returns aggregate `collection_posting_counts`.
- Supply `viewings` and `mandatesAndOffers` independently. Each contains `ledgerBytes`, `reviewBytes` and the independently obtained `approvedReviewSha256` for a business extract. The [viewing report](weekly-viewings.mjs) counts confirmed bookings and evidenced attendance by the occurrence time. A request remains separate from a booking. Cancellation and no-show preserve the original booking and contribute zero attendance. A prior booking can support attendance in the current week and must be present in the reviewed extract.
- The weekly outcome inputs reject duplicate JSON object keys, including equivalent escaped keys. Ambiguous evidence leaves the affected outcome counts unknown while independently validated financial and other outcome sections remain available.
- If the two independently validated business extracts reuse an immutable outcome ID, both outcome sections stay unknown and the Finance and posting figures remain available.
- Optional `history` passes the existing pinned qualification-history options. Supply the Finance input without caller-asserted qualification rows in this mode. Optional `classification` uses the existing segment report. Its separate finance-input review hash must bind the reconciled input, and the posting crosswalk binds the original input.

The trusted operating process authenticates the source custodian, verifies that the exports cover the week and obtains the approval hashes independently of the submitted files. These offline checks verify the submitted data against those approvals. The call snapshots the reviewed finance values, outcome bytes and evaluation time before the history audit can yield to another operation. Finance and outcome approval are separate. A missing or altered viewing review leaves those counts unknown while preserving the other reviewed outcomes and finance figures. Fixture outcome counts remain in their own fields. The first live weekly cycle requires actual authorized Finance, qualification and outcome evidence.

```text
node --test tools/website-tracking/commercial-system/weekly-report.test.mjs
```

## Weekly commission settlement review

Use `weeklyCommercialReportWithSettlement(input, policy, options)` for reporting actual collections. This entry point requires the reviewed settlement extract in addition to the existing Finance policy and canonical posting crosswalk. The original prototype keeps its prior output when the settlement option is omitted.

Pass `options.settlement = {reviewBytes, approvedReviewSha256, evidenceBytes}`. The independent Finance reviewer supplies the exact review digest through a protected channel. The review document has schema `bsre-weekly-finance-settlement-review-v1`, `approval_ref`, `source_ref`, `complete`, `coverage_from_utc`, `coverage_to_utc`, `evidence_as_of_utc`, `reviewed_at_utc`, `valid_until_utc` and `evidence_sha256`. It covers the same completed Dubai week and must be valid at the report clock.

For contractual close counts, pass `options.closingLedger = {ledgerBytes, reviewBytes, approvedReviewSha256}`. Use the same review fields and contractual closing rows as the monthly closing-ledger packet, with schema `bsre-weekly-closing-ledger-review-v1`, the exact seven-day Dubai bounds and the settlement evidence cutoff. Include only closes occurring during that half-open week. A close recorded after the week remains eligible if its recording time is at or before the cutoff. Earlier transactions may still contribute independently verified current-week settlements.

The strict entry point holds close counts and allocated close weights when the approved closing proof is missing or mismatched. Settled receipts, Finance amounts, qualification and independently reviewed outcomes remain available. Reuse of an immutable authorized outcome ID in different stage extracts holds the affected outcome figures. A reviewed empty closing ledger returns zero only when it matches the Finance cohort. Direct calls to `weeklyCommercialReport` retain their historical behavior for replay.

For each canonical collection posting in that week, the evidence extract contains `posting_ref`, `posting_sha256`, `transaction_ref`, `kind`, `evidence_ref`, `evidence_at_utc` and `settled_gross_commission_minor`. The hash uses `segmentFinanceInputHash` over the exact canonical posting after alias reconciliation. The reviewed UTC timestamp matches the posting instant through microseconds. The evidence reference identifies the authoritative settlement or adjustment line once. A separately reviewed empty week can have an empty extract.

`SETTLED_COMMISSION_RECEIPT` requires a positive settled gross amount matching the canonical posting. `POSTED_REFUND_OR_COST_ADJUSTMENT` requires zero gross and a supported refund or cost amount. A contract, invoice, payable or expected commission cannot provide either kind of evidence. The settlement result counts posting lines. The existing report separately counts distinct transactions that received commission cash. Incomplete, stale, changed or mismatched evidence holds the calculation before it reports cash amounts.

Finance still owns source authenticity, posting classification and business policy. The local result contains aggregate counts and evidence digests. Keep the underlying Finance extract and actual figures private.

## Monthly owner report

Use `monthlyOwnerReport({month, now_utc, contribution, collectionLag, payback})` from `monthly-owner-report.mjs`. The requested period is `YYYY-MM` and the caller supplies one UTC evaluation clock. Pass `{input, policy, options}` for the strict monthly contribution calculation, `{input, options}` for the close-cohort lag calculation, and the existing review packet for acquisition-cohort payback. The owner report reruns each section against its approved inputs. A source for another month holds that section.

Contribution covers settlements in the report month. Collection lag covers transactions closed in that month, including their reviewed receipts before or after it. Payback covers the separately approved acquisition cohort for the same month. The report retains the distinct scopes and evidence dates. No totals are added across those scopes.

The acquisition balance groups the validated segment rows into buyer demand, rental demand and owner listing acquisition. The attribution summary keeps mapped Ads, unmapped Ads, known other and unknown source groupings separate. Monetary amounts are AED fils and cash-receipt transaction weights are millionths of the original transaction allocation. Qualification counts in these summaries require the actual pinned, non-fixture history audit with resolved history. The report returns aggregate values.

Absent or invalid evidence holds its own section while independently valid sections remain available. A core calculation requires all five sections and the reviewed contribution geography cross-tab. The output retains attribution and coverage risks visible in the evidence. An optional reviewed operating packet supplies marginal spend proposals and owner decisions. This calculation carries no budget or deployment authority.

### Reviewed operating packet

Pass `operatingReview: {reviewBytes, approvedReviewSha256}` together with the monthly report inputs. The approval digest comes from the authorized custodian. The schema is `bsre-monthly-operating-review-v1`. The packet binds account `573-038-4686`, `report_month`, `planning_month`, `approval_ref`, `observed_at_utc`, `reviewed_at_utc`, `valid_until_utc`, `envelope`, `candidates` and `decisions`. The report month must have closed at observation. The planning month is later than the report month and current or future at evaluation.

- Set the envelope from the approved monthly media ceiling, committed media, protected media reserve, verified cash headroom and spare daily enquiry capacity. The fields are `approved_monthly_media_minor`, `committed_monthly_media_minor`, `reserved_media_minor`, `available_cash_headroom_minor` and `spare_daily_enquiries`. Media and cash use AED fils. Cash exposure uses the increment reviewed by Finance with the applicable billing and tax treatment.
- In approved priority order, supply each candidate's `campaign_key`, `cohort_stage`, `incremental_media_minor`, `incremental_cash_exposure_minor`, `max_additional_daily_enquiries`, `conservative_additional_qualified`, `conservative_post_acquisition_contribution_minor`, `overlap_group`, `release_evidence_sha256`, `marginal_evidence_sha256` and `release_gates_passed`. The authorized reviewer verifies launch readiness, current supply, measurement, consent, staffing and permission for that exact scope. The independently reviewed marginal case covers qualified demand, retained contribution, uncertainty and collection lag. Group overlapping opportunities under the same key.
- The report considers mature positive cases with passing release gates. It reduces the available media, cash and response capacity for every proposed increment and holds overlapping or over-limit candidates. The output is a proposal for review. A usable contribution section is required to present the proposals.
- Each decision row gives the existing `issue_number`, controlled `topic` and `disposition`. The output selects entries marked `OWNER_DECISION_REQUIRED`; `STAFF_ACTION` and `RESOLVED` stay in the source record. Verify the issue and disposition against the actual decision register. This section can be valid while spend evidence is held.

The report performs no provider calls, budget changes or approvals.

## Monthly collected contribution by emirate and audience origin

Use `monthlyCommercialContribution(input, policy, options)` for the Master Plan section 19 collected contribution view. Its period is one complete Dubai calendar month. Supply the approved posting crosswalk, settlement review, segment classification and evaluation time. It supports the same optional pinned qualification history as the weekly calculation.

The settlement packet has the same fields and posting evidence as the weekly Finance review, with schema `bsre-monthly-finance-settlement-review-v1` and the exact month boundaries. It must cover every canonical collection posting in the month, including refund-only adjustments. Unsupported or missing settlement proof holds financial totals.

Use `bsre-commercial-segment-classification-v2` with the existing segment review metadata and approval procedure. On each transaction allocation that receives a collection posting, include `property_emirate` and `audience_origin` alongside the existing entity, segment and evidence reference. Use the seven explicit UAE emirate keys `abu_dhabi`, `ajman`, `dubai`, `fujairah`, `ras_al_khaimah`, `sharjah` and `umm_al_quwain`, or `outside_uae` or `unknown`. Origin uses a reviewed canonical two-letter region key, such as `GB`, or `UNKNOWN`. The operator supplies independent acquisition evidence. A language, phone prefix or property's destination cannot establish audience origin. Allocations for one transaction share its reviewed property emirate and can have distinct audience origins.

The cross-tab uses the existing weighted net revenue and contribution before acquisition. All rows reconcile back to their segment totals, including negative adjustments. Missing or conflicting geography holds this section while independently valid segment and Finance results remain visible. The v1 segment report keeps its existing shape. Keep the classified source records and private aggregate figures within the approved Finance evidence process.

## Monthly observed acquisition payback

Use `monthlyCohortPayback({reviewBytes, approvedReviewSha256, acquisitionBytes, contributionBytes, now_utc})` for the payback section of the monthly owner report. Finance must approve the cohort allocation and cash basis. The calculation needs the actual acquisition outlay and separately settled contribution before acquisition costs for that same cohort.

- The review uses schema `bsre-monthly-cohort-payback-review-v1`. It contains `approval_ref`, `finance_policy_approval_ref`, `cohort_ref`, `cohort_month`, `coverage_from_dubai`, `coverage_through_dubai`, `complete_acquisition_costs`, `complete_collected_contribution`, `contribution_basis`, `acquisition_sha256`, `contribution_sha256`, `evidence_as_of_utc`, `reviewed_at_utc` and `valid_until_utc`. Use `settled_contribution_before_acquisition` for the contribution basis. The exact reviewed coverage includes the full cohort month and any earlier or later days included in the allocated history. The as-of instant follows the last complete Dubai day.
- Each private extract supplies `posting_ref`, `cohort_ref`, `effective_date` as a Dubai day, `kind` and `amount_minor` in AED fils. Acquisition outlays and credits use `MEDIA_OUTLAY`, `NONMEDIA_OUTLAY`, `MEDIA_CREDIT` or `NONMEDIA_CREDIT` with positive amounts. Credits reduce the corresponding verified outlay. A negative cumulative category balance holds the calculation for Finance reconciliation.
- The contribution extract uses `SETTLED_CONTRIBUTION` or `SETTLED_CONTRIBUTION_ADJUSTMENT` with actual signed amounts under the approved Finance policy. Its cash amounts incorporate the reviewed revenue, refund and fulfilment treatment before acquisition outlay. Review extract custody and confirm that each canonical line belongs to this cohort once. The calculation suppresses exact replays and holds conflicting or cross-source identities.

The report nets each complete day before checking whether cumulative settled contribution covers positive cumulative acquisition outlay. It exposes the first observed covering day and the start of the current continuously covered period. A later refund can reopen the balance and a later recovery starts a new period. Days to current coverage run from the first positive net outlay day. At zero net outlay the current payback duration is undefined.

The calculation returns aggregate historical observations through the approved day. Finance source authenticity, allocation and policy remain the reviewer's responsibility. Future collections and budget decisions require separate evidence and authority.

## Monthly time to first settled commission

Use `monthlyCollectionLag(input, options)` from `monthly-collection-lag.mjs` for the collection-lag section of the Master Plan section 19 owner report. The input uses the existing Finance transaction and collection projections. Its half-open report window must run from the first Dubai midnight of one calendar month to the first midnight of the next.

- Supply the exact `postingCrosswalk` and `approvedPostingCrosswalkHash`. Supply private `reviewBytes`, `approvedReviewSha256`, `evidenceBytes` and an explicit UTC `now_utc`.
- For the owner report, use `bsre-monthly-collection-lag-review-v2` with `approval_ref`, `source_ref`, `complete_cohort_history`, `finance_input_sha256`, `posting_crosswalk_sha256`, `evidence_sha256`, `coverage_from_utc`, `coverage_to_utc`, `evidence_as_of_utc`, `reviewed_at_utc`, `valid_until_utc` and `closing_review_sha256`. Complete history covers every cohort transaction's postings through the reviewed as-of instant, including pre-close receipts and later installments. The Finance reviewer supplies the exact approval digest using the existing private evidence process. V1 supports archived replays through the standalone calculator.
- Supply `closingLedger: {ledgerBytes, reviewBytes, approvedReviewSha256}` with its own approval hash. Its `bsre-monthly-closing-ledger-review-v1` binds the opaque `approval_ref` and `source_ref`, `complete: true`, `ledger_sha256`, the same `coverage_from_utc`, `coverage_to_utc` and `evidence_as_of_utc`, plus `reviewed_at_utc` and `valid_until_utc`. The Finance review pins this closing review by SHA-256. Use a complete projection of contractual closings provided by the authorized ledger custodian.
- Each private closing row contains `outcome_id` (immutable lowercase UUID), `transaction_ref`, `stage: transaction_closed`, `source_kind: authorized_ledger`, a unique opaque `source_evidence_ref`, `occurred_at_utc`, `recorded_at_utc`, `is_test` and `adjusts_outcome_id: null`. Event and recording clocks use UTC with up to six fractional digits. The recording time must be at or after completion and at or before the common cutoff. Exact retries count once. TEST rows contribute zero. Every in-month Finance transaction must match a distinct genuine ledger occurrence at the exact close time. Finance can still carry outside-month transactions for reference. Resolve adjustments and duplicate or unmatched rows before approval.
- The evidence uses the same rows as the weekly settlement review. Only cohort postings belong in this extract. The verifier matches every cohort receipt and adjustment to a canonical posting, including evidence that predates the month or follows the month end through the as-of instant. Missing, mismatched, duplicated or future lines hold the result.

Each closed transaction contributes at most one first receipt. The output reports the paid and awaiting-receipt counts as of the reviewed snapshot, and shows pre-close receipts separately. The descriptive minimum, median and maximum apply to transactions whose first positive settled receipt occurred on or after close. Durations are exact decimal strings in microseconds and can include a half-microsecond median. These timing figures concern the observed first receipt. Collection maturity, full settlement, net retained cash and acquisition-cost payback require their own reviewed evidence and rules.

The output contains aggregates and evidence digests. For the separate contribution close count, supply the closing packet through `contribution.options.closingLedger`. The packet must match the contribution Finance cohort and settlement cutoff. A lag packet can serve both views only when it independently matches both exact cohorts and cutoffs. Missing or mismatched evidence holds the contribution close count and allocated close weights. Settled cash, cash-receipt counts, geography and other independently supported metrics remain available. A complete approved empty cohort returns zero. Real monthly figures require authorized closing source and Finance approvals and independent reconciliation under owner decision #3.

## Weekly accepted enquiry classification

Pass `enquiries` to `weeklyCommercialReport` for the enquiry counts in Master Plan sections 7 and 19. The option uses `{reviewBytes, approvedReviewSha256, acceptedBytes, classificationBytes}` for one complete Dubai week. Omit it to keep the existing report shape. Pass `null` to request an explicit unavailable result.

- The private accepted extract uses the daily intake projection fields `case_key`, `accepted_event_key`, `accepted_at_utc` and `is_test`. Each row must belong to the half-open report week. Exact replays count once. Reusing a case or event key with different evidence holds the calculation.
- The separate classification extract joins the same case and event keys with one reviewed Master Plan reason code in `reason_code` and its opaque `evidence_ref`. It must cover every non-TEST accepted receipt. TEST rows are outside the classification extract and all business numerators. Intake or keyword text does not supply a reason code.
- The review uses the weekly mandate/offer review fields with schema `bsre-weekly-enquiry-review-v1`, substituting `accepted_sha256` and `classification_sha256` for `ledger_sha256`. The trusted operator supplies the independently approved review hash, exact source bytes, full coverage and a valid review window. The calculator does not authenticate the source, open the workbook or contact a provider.

The enquiry totals distinguish all durably accepted non-TEST receipts, the three explicit `GENUINE_*` reason codes and `EMPLOYMENT_ENQUIRY`. Other reasons, including owner mandate potential and handling failure, remain visible in `reason_counts`. The employment rate returns its exact numerator and denominator. An empty reviewed week has no rate denominator. A `GENUINE_QUALIFIED` receipt classification does not feed the separate first-ever qualified-person count.

Held evidence yields null business counts and leaves Finance, viewing, mandate and offer results intact. Fixture counts remain separate. The result carries no case keys, event IDs or evidence reference values. Use only approved private extracts for live reporting and keep aggregates private where required.

## Weekly signed mandates and submitted offers

`withWeeklyMandateOfferReport(base, {ledgerBytes, reviewBytes, approvedReviewSha256, now_utc})` adds `weekly_mandates_and_offers` to a calculated commercial report for seven Dubai calendar days. It counts signed owner mandates and evidenced submitted commercial offers by actual occurrence, from the start of the week up to the exclusive end. A later recording can support an earlier occurrence when the record was present at the reviewed evidence cutoff. The commercial report's opportunity, transaction, cash and contribution figures retain their existing definitions.

The bounded UTF-8 JSON ledger array is a private projection from an authorized outcomes ledger. Each row has exactly `outcome_id` (immutable lowercase UUID), `stage` (`mandate_signed` or `offer_submitted`), `source_kind` (`authorized_ledger`), `source_evidence_ref` (opaque occurrence-level reference), `occurred_at_utc`, `recorded_at_utc`, `is_test` (boolean) and `adjusts_outcome_id` (null after review resolves changes). Use UTC timestamps with a trailing `Z` and up to six fractional digits. The source custodian must project the two confirmed stages directly. Existing EOI, SPA, lead, viewing and opportunity records cannot establish these stages. Exact retries count once. An outcome ID conflict, a reference reused under another ID, or an unresolved adjustment holds the result. TEST and outside-week records add zero.

The separate UTF-8 review object uses schema `bsre-weekly-mandate-offer-review-v1`. It declares `scope` as `business` or `fixture`, `complete: true`, opaque `source_ref` and `approval_ref`, and `ledger_sha256` of the exact ledger bytes. The UTC fields `coverage_from_utc` and `coverage_to_utc` must match the commercial report week. The review records `evidence_as_of_utc` at or after the week end, `reviewed_at_utc` at or after the evidence cutoff, and `valid_until_utc` after the supplied evaluation time. For business counts, the calling workflow obtains the exact `approvedReviewSha256` from the independently authenticated owner approval. A hash calculated from an untrusted supplied review is insufficient evidence of approval. This function checks byte equality and declared coverage. It leaves owner identity and source completeness verification to that calling workflow.

Missing, stale, mismatched or conflicted input yields two null business numerators. A complete reviewed empty business extract can establish zero. Fixture scope leaves both business numerators null and exposes the synthetic arithmetic in `fixture_counts`. Output carries review provenance and the count unit, with no denominator, currency or individual outcome fields. The composer is offline. The first genuine G092 review still requires an authentic complete ledger, owner review and operating evidence.

```text
node --test tools/website-tracking/commercial-system/weekly-mandate-offer.test.mjs
```
