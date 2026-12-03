# Review-only measurement patch builder

This portable offline tool derives a two-member patch and exact rollback files. It does not install, upload, create a plugin ZIP, enable measurement or contact a provider. Every report retains `ready_to_install:false` and `deployment_prohibited:true`.

The proposal reuses the existing exact-hash frame queue builder, and changes only the primary plugin header and `PLUGIN_VERSION` from `0.2.12` to `0.2.13`. The version change updates the existing renderer's asset query version. All other bytes, including the original mixed line endings, contact paths, consent, routing, wire protocol and intake, are preserved.

The complete raw input tree must contain exactly thirty regular plugin members. The output contains seven files: two forward replacements, two original rollback members, a complete before/after inventory manifest, operations metadata and a review notice. This directory is not a complete plugin and must not replace one.

## Online conversion source review for Germany and France

The exact 0.2.35-r2 package leaves paid click attribution unverified on German, German English and French English off-plan routes. The country-scoped intake expects an empty context body and no click-attribution fields in its signed lead request. Its isolated Ads frame receives no click ID. Keep the existing website-only scope and those intake contracts during review.

[The synthetic fixture](online_ads_source_review.py) exercises the documented Google Ads Data Manager online-conversion request for existing Website action `7873290954`. It uses one fictional click ID, one immutable transaction ID, the original event time, affirmative example consent for backend advertising disclosure and denied personalization. It accepts only marked fictional identifiers and has no transport, OAuth client, or send mode. It uses `validateOnly: true` and leaves out identifying contact fields, device data, revenue values and Analytics events. The fixture proves the local projection. [Google online event fields](https://developers.google.com/data-manager/api/devguides/events/google-ads/online/send-events) · [Validate-only behavior](https://developers.google.com/data-manager/api/reference/rest/v1/events/ingest)

Google ignores a supplemental click ID if the website tag already recorded the same transaction. Any production proposal therefore needs one durably assigned producer for each eligible receipt. A matching transaction ID alone cannot repair attribution. Hold processing if a browser conversion was sent, attempted with an unknown result or still pending. A future integration would need an acknowledged purpose grant at capture and disclosure, validated scope and notice revision, withdrawal enforcement, and rejection of TEST or staff activity. Keep analytics and personalization off. Preserve the same case-sensitive transaction ID and actual acceptance time on a reviewed retry. [Google multi-source handling](https://developers.google.com/data-manager/api/devguides/events/google-ads/online/send-events#how_google_handles_multi-source_data)

First verify that account `573-038-4686` is allowlisted and the exact manually coded Website action supports an additional source with an active transaction ID. Verify the connected-source inventory and separately scoped OAuth authority. The current authenticated Ads readback reports Misconfigured and no received data. A future separately approved provider validation establishes request acceptance only. Genuine Ads attribution requires the existing end-to-end reconciliation. Keep the current Secondary action and the single approved TEST exclusion. [Google eligibility](https://developers.google.com/data-manager/api/devguides/events) · [Google action requirements](https://support.google.com/google-ads/answer/17111689)

## Required inputs

- A Source checkout with the existing pinned frame builder and coupled-package read/validation helpers.
- The complete retained raw snapshot and its separately reviewed member-hash receipt.
- The nine-member editor audit and the distinct three-member extra editor audit. Exact cohort paths, uniqueness and a twelve-member union are required.
- A private bindings JSON, independently reviewed alongside the input evidence. Supplying matching hashes does not create acceptance or release authority.
- An explicit private output root, disjoint from Source and the raw snapshot.

The bindings file has exactly these fields. Replace placeholders with independently reviewed digests; do not commit actual private inputs, bindings or outputs.

```json
{
  "schema": "bsre-private-measurement-input-bindings-v1",
  "classification": "ACTUAL_PRIVATE_READBACK",
  "fresh_editor_audit_sha256": "<64 lowercase hex characters>",
  "extra_editor_audit_sha256": "<64 lowercase hex characters>",
  "historical_raw_receipt_sha256": "<64 lowercase hex characters>"
}
```

The fresh entrypoint editor representation is classified separately from exact raw bytes. Its known CRLF-to-LF diagnostic equivalence is never used to normalize patch inputs or relax raw preimage checks. Current raw identity, served cache/opcache, GTM publication, native browser/privacy, genuine delivery/provider deduplication and human/release gates remain external.

## Commands

Set the path variables to the intended local inputs. The builder requires every path explicitly; it has no private workspace defaults.

```powershell
node $builder build `
  --source-root $source `
  --raw-snapshot $rawSnapshot `
  --historical-receipt $historicalReceipt `
  --editor-audit $editorAudit `
  --extra-editor-audit $extraEditorAudit `
  --bindings $privateBindings `
  --output-root $privateOutputRoot `
  --output $newBundleDirectory
```

Existing output directories are rejected. Building again from unchanged inputs yields byte-identical bundle files; use a new output directory only for an intentional comparison.

The verifier reconstructs the expected bundle and checks all thirty local installed preimages. It performs no writes to the supplied mirror and does not establish that it is a current server snapshot.

```powershell
node $builder verify `
  --source-root $source `
  --raw-snapshot $rawSnapshot `
  --historical-receipt $historicalReceipt `
  --editor-audit $editorAudit `
  --extra-editor-audit $extraEditorAudit `
  --bindings $privateBindings `
  --bundle $bundleDirectory `
  --installed-root $exactLocalInstalledMirror `
  --direction forward
```

Use `--direction rollback` to require the exact proposed postimages before reviewing restoration of both originals. The tool exposes no filesystem apply/install operation; the complete forward/rollback transformation is verified in memory by the tests. A partially applied pair fails both directions.

## Focused checks

The test file reads the existing immutable Source fixture in place and creates only small synthetic metadata and a seven-file temporary patch bundle. It does not copy the full plugin fixture or need private readbacks.

```powershell
$env:BSRE_SOURCE_ROOT = $source
$env:BSRE_MEASUREMENT_TEST_OUTPUT = $privateTestOutputRoot
node --test $testFile
```

Tests cover deterministic construction, the exact two-byte version delta, mixed-newline preservation, full preimage and inverse checks, partial-pair refusal, evidence drift and duplicate-cohort rejection, bundle/rollback/manifest tampering, explicit output boundaries, unchanged input fixtures and bounded CLI failure. Existing five frame and four composed behavior results are reused separately; this test file does not rerun them.

## Chrome frame transport

The optional local check runs the exact composed parent asset in a new headless Chrome profile on loopback HTTPS. It uses a disposable certificate pinned only in that invocation, a local header observer, and a synthetic runtime frame. The fixture uses no production credentials, form submissions, click identifiers or vendor SDKs. It verifies origin-only referrer and same-origin iframe headers, refusal, route isolation, the India marker, and the missing-referrer negative control. [Chrome Headless documentation](https://developer.chrome.com/docs/automation-and-testing/headless).

```powershell
python -B check_chrome_transport.py --chrome $chromePath --candidate $privateComposedReview --out $newPrivateReceipt
```

Use the local Python environment with `cryptography` and an existing Windows Chrome executable. Choose a new private receipt path. The test fixture verifies the asset hash in the review manifest. Actual Hostinger headers, the deployed runtime and Google processing need live evidence.

## Private archive and rollback review

`pack_plugin_review.py` pairs the full 49-file `0.2.15` candidate with the 30-file retained `0.2.12` rollback. It verifies the SHA-256 of every member against the review and retained file receipt. Both archives use the existing `bsre-enquiries/` root. Reconciliation reads every archived member after packaging. `--check` compares the existing output against the current reviewed inputs without writing it.

```powershell
python -B pack_plugin_review.py --review $privateComposedReview --preimage-receipt $retainedFileReceipt --out $privateArchiveDirectory
python -B pack_plugin_review.py --review $privateComposedReview --preimage-receipt $retainedFileReceipt --out $privateArchiveDirectory --check
```

The retained receipt supplies archive provenance. A fresh deployed file comparison and the native release gates still govern any use of the review pair.

All snapshots, real audits, private bindings and paths, generated bundles, receipts and independent review artifacts remain private. Required Source checks, native acceptance, human review and concrete publication authorization are not supplied by these tools.

## Reproduce the country transport review archive

`COUNTRY_TRANSPORT_REVIEW.json` contains the checked byte edits and expected 51-member inventory. It omits the retained base package. From Source, run the composer on the exact previously reviewed private 0.2.15 forward ZIP and use a new output path outside Source.

```text
python -B tools/offplan-lead-first/measurement-release/compose_country_review.py /private/base.zip /private/country-transport-PRIVATE-REVIEW.zip
```

The composer checks the base archive and changed preimage hashes, then matches every output member to the native test receipt. The reproduced ZIP matched a separately assembled private archive. The transport flag defaults off. Preserve both rollback packages and obtain a distinct release version, current Hostinger file identity, independent review and deployment approval before use.

## German advertising consent prototype

`GERMAN_ADVERTISING_REVIEW.json` applies a second exact review to the 51-member transport archive. The result has 53 members, with 12 changed or added files. It retains default-off route flags and has no installed page binding or credential material. Use the explicit profile and a private output path.

```text
python -B tools/offplan-lead-first/measurement-release/compose_country_review.py /private/country-transport-PRIVATE-REVIEW.zip /private/german-advertising-PRIVATE-REVIEW.zip --profile german-advertising
```

The exact prototype was checked with two tabs using the same synthetic WordPress session. With the baseline, the second tab's frame stayed active through the first tab's withdrawal acknowledgement. With the new consent asset, the frame was gone at the 610 ms observation while the first-party POST still waited. The message only invalidates the sibling context and carries no choice or identifier. The sibling must reload the page or confirm its own choice before enabling measurement again. In the fixture, neither build attempted a lead POST or delivered a vendor request.

Further review must resolve overlapping grant and withdrawal writes and delayed pending-state reads. The stored 180-day expiry is tied to a two-hour browser session and the prototype cannot restore the choice after session expiry. A browser without the peer signal falls back to the pending cookie and server lease checks. The test covers Chrome with the signal available. German notice approval, deployed cache and Hostinger checks, provider acceptance and other locales are separate release gates.

## Ordered German consent and session renewal

The `german-ordered-consent` profile is a four-file delta against the preceding 53-member private prototype. The route compares a signed, scoped expected revision under the existing InnoDB row lock before granting measurement. Withdrawals may proceed with a stale revision. Pending reads suspend measurement without writing preference state. Each tab clears only its own pending marker after acknowledgement. An acknowledged choice sets an opaque, signed, HttpOnly preference cookie that restores the choice when the temporary transport session renews. Both features use the existing schema and remain off by default.

```text
python -B tools/offplan-lead-first/measurement-release/compose_country_review.py /private/german-advertising-PRIVATE-REVIEW.zip /private/german-ordered-PRIVATE-REVIEW.zip --profile german-ordered-consent
```

Real local Chrome and WordPress confirmed the stale grant's HTTP 409, overlapping marker acknowledgements, and renewed session restoration of a grant and a refusal. A separate two-connection MariaDB fixture observed the exact waiting lock pair and verified preserved withdrawal history after a fresh grant. Focused browser-script checks cover the storage-event fallback and restored-page denial. The fixtures used synthetic records and did not submit an enquiry or transmit to Google. The inherited live and independent review gates still apply to this candidate.

## Original consent receipt on a German capture

The `german-capture-lineage` profile preserves the original consent receipt on a new German capture. The store checks the current grant and original history under lock before recording optional evidence. The route still uses the immutable request ID and exact body hash for retry reconciliation. Its notice and route identify eligible German captures. Older staged retries can recover the accepted receipt through that alias. A previously stored opaque retry marker cannot grant measurement or attest original consent history.

```text
python -B tools/offplan-lead-first/measurement-release/compose_country_review.py /private/german-ordered-PRIVATE-REVIEW.zip /private/german-lineage-PRIVATE-REVIEW.zip --profile german-capture-lineage
```

The isolated InnoDB check passed actual staging, receipt linkage, old-choice and missing-history denial, same-body replay and cross-route rejection. The existing retention planner protected the submitted capture and its withdrawal history while identifying two overdue rows for a separate unsubmitted choice. The fixture used synthetic rows and a preview only. It supplies current storage compatibility for the candidate, with production retention and provider acceptance still subject to their release gates.

## Isolated German measurement frame

The `german-isolated-frame` profile uses an opaque-origin frame on the German page. The parent grants a dedicated message port only to the expected frame. The frame uses the port to request its lease from the fixed first-party status endpoint. The parent keeps the rotating lease token and aborts outstanding renewals on withdrawal. The child policy denies first-party connections and removes the bootstrap configuration before loading measurement scripts. The frame keeps the existing purpose and receipt validation. [HTML sandbox semantics](https://html.spec.whatwg.org/multipage/iframe-embed-object.html) · [Content Security Policy](https://www.w3.org/TR/CSP3/).

```text
python -B tools/offplan-lead-first/measurement-release/compose_country_review.py /private/german-lineage-PRIVATE-REVIEW.zip /private/german-isolated-PRIVATE-REVIEW.zip --profile german-isolated-frame
```

The review profile affects German advertising only. The live Google script behavior and conversion acceptance inside an opaque frame need separate evidence. Current Hostinger file identity, disclosure, independent review and deployment approval remain release gates.

## Owned off-plan frames and cache version rehearsal

The `owned-opaque-frame` profile applies a separate four-member change to the German isolated-frame base. The canonical off-plan page uses an opaque frame and a dedicated message port for each allowed purpose. The parent validates the measurement fields before dispatch. A verified click identifier enters only the Ads frame URL under advertising consent. The Analytics frame URL, page location, and outgoing command payloads exclude it. The bound India path retains the existing canonical reporting identity. Unbound and unrelated paths hold measurement.

The `isolated-cache-version` profile changes the two version digits on the German isolated-frame base. The native WordPress rehearsal changed all six rendered asset keys from `0.2.15` to `0.2.16` and restored them on downgrade. The 52 other members and held application state matched exactly. The cache version and broader frame profiles are separately tested artifacts.

```text
python -B tools/offplan-lead-first/measurement-release/compose_country_review.py /private/german-isolated-PRIVATE-REVIEW.zip /private/owned-frames-PRIVATE-REVIEW.zip --profile owned-opaque-frame
python -B tools/offplan-lead-first/measurement-release/compose_country_review.py /private/german-isolated-PRIVATE-REVIEW.zip /private/cache-version-PRIVATE-REVIEW.zip --profile isolated-cache-version
```

Chrome and local WordPress tested the exact owned-frame candidate. Both purposes obtained first-party leases through the parent, and both inert scripts were blocked from the parent form and browser cookies. Chrome recorded one Analytics page view, one Analytics lead event and one Ads conversion command for a single fresh signed synthetic receipt. A repeated submit produced no new lead or measurement command. Withdrawal removed both frames. Live Google behavior, Hostinger cache and installed-file evidence, and approval remain release gates.

## Combined off-plan review and rollback

The `owned-combined-0216` profile applies the two previously rehearsed version bytes to the exact 53-member owned-frame archive. The other 52 members retain their verified hashes. The resulting SHA-256 is `8d248292812b04bc5faf69cbd0f0a2db69e02e1cf71bab5e98e279031894b466`.

```text
python -B tools/offplan-lead-first/measurement-release/compose_country_review.py /private/owned-frames-PRIVATE-REVIEW.zip /private/combined-0216-PRIVATE-REVIEW.zip --profile owned-combined-0216
```

Local WordPress verified all installed members across the upgrade from the retained `0.2.12` archive and the exact rollback. Six canonical asset keys rotated and reverted, and scoped synthetic intake data and page settings retained their digests. Wrong-package and installed-byte drift controls stopped before installation. Actual Hostinger file identity, published consent, provider behavior, and independent review remain release gates.

Two initial exact-package Chrome runs requested all seven expected `0.2.16` asset keys. At least one local lease response crossed the five-second browser deadline in each run. The affected frame retired and the runs stopped before submitting a synthetic enquiry. A single warm worker returned both leases in 2.007 and 4.203 seconds. Its four-second headroom check held that browser run.

Using separate purpose-specific native fixture workers resolved the local contention. The exact combined archive passed all 11 checks and four browser observations in the cleanup-verified run. Actual browser leases took 2.402 and 2.423 seconds under the unchanged five-second timeout. Chrome verified one signed synthetic receipt, no duplicate, an inert measurement command for each eligible purpose, and retirement of both frames on withdrawal. No request reached a vendor.

## GTM bootstrap CSP nonce review

The authenticated owned-funnel container still publishes an empty version. Its sole pending Custom HTML tag checks for the guarded local activation method and invokes it from an inline script. The `0.2.16` frame policy allows the external container but prevents its inline bootstrap from running. The existing external-stub fixture invokes the method directly and therefore covers a different activation path.

The `gtm-nonce-0217` profile generates a fresh cryptographic nonce per authorized runtime response and carries it into the first-party script element and its dynamic GTM loader. The parent page policy and response scope are unchanged. The opaque frame retains its existing restrictions, inline attributes stay denied, and the policy does not introduce `unsafe-inline` or `unsafe-eval`. [Google CSP integration guidance](https://developers.google.com/tag-platform/security/guides/csp).

```text
python -B tools/offplan-lead-first/measurement-release/compose_country_review.py /private/combined-0216-PRIVATE-REVIEW.zip /private/gtm-nonce-0217-PRIVATE-REVIEW.zip --profile gtm-nonce-0217
```

The review reproduces 53 members at SHA-256 `4e62a282828eef4748394b33f211277a59e901135c7c4800e42f7ec02a7edfd3`, with changes to the runtime PHP and JavaScript plus the cache version. In the focused Chrome fixture, the exact `0.2.16` render blocked three inline calls. The exact `0.2.17` render accepted all four calls with a matching nonce and blocked calls with wrong or absent nonces. Six authorized responses had unique nonces and no frame could access the parent DOM or cookies. The 25 baseline and 46 successor checks used synthetic authorization and inert GTM and gtag resources. Live GTM publication and execution, actual Ads acceptance, and Hostinger release checks remain open.

The separate native WordPress and Chrome trial exercised both canonical purposes with a local provider stub that injected the browser-visible guarded inline bootstrap. All 11 inherited fixture checks, four browser observations and three native CSP checks passed. The runtime, loader and inline element matched each response nonce. Both purpose leases completed inside the unchanged browser deadline. One signed receipt emitted one inert command per allowed purpose, the duplicate emitted none, and withdrawal removed both frames. The fixture used synthetic records and blocked external traffic.

## Captured GTM draft and recovery version

On 27 November the full container exports confirmed version 1 contains zero tags and triggers, and the selected Default Workspace contains one reviewed bootstrap tag and its single Page View trigger. Each export retained the same five default built-in variables. Workspace exports use container version ID `0`, so the acquisition record preserves the actual workspace identity from the export selector. Keep the provider exports and acquisition record private. [Google GTM export procedure](https://support.google.com/tagmanager/answer/6106997?hl=en).

```text
python -B tools/offplan-lead-first/measurement-release/check_gtm_exports.py /private/live-version-1.json /private/default-workspace.json --candidate-zip /private/gtm-nonce-0217.zip --checkpoint /private/export-acquisition.json --checkpoint-sha256 TRUSTED_CAPTURE_SHA256
```

The offline verifier checks the three input hashes, one owned container, both inventories and the exact guarded bootstrap bytes. It rejects a drifted draft or rollback artifact. The test suite constructs synthetic exports. Publication decisions require current authenticated provider readback and separate approval. GTM version 1 is retained as the starting recovery reference for this container. Google GTM version history provides the provider-side restoration path. [Google GTM version and publication guidance](https://support.google.com/tagmanager/answer/6107163?hl=en-gb).

The local browser rehearsal also executed the exact exported inline body against the reviewed plugin archives. `0.2.16` blocked all three attempts. `0.2.17` passed all four valid-nonce cases and blocked the missing and wrong nonce. The baseline ran 25 checks in 2.046 seconds and the successor ran 46 in 2.663 seconds. The browser used inert Google scripts and sent nothing to a vendor.

## Installed Hostinger plugin comparison

An authenticated capture is limited to the `bsre-enquiries` plugin directory on the Real Estate site. Use the folder's **Download as ZIP** function where available. Record the selected site, exact folder, capture time, size and SHA-256 before comparison. Keep the download and provenance private. [Hostinger File Manager guidance](https://www.hostinger.com/support/4548688-basic-actions-in-the-file-manager-in-hostinger/).

```text
python -B tools/offplan-lead-first/measurement-release/check_hostinger_preimage.py /private/hostinger-bsre-enquiries.zip /private/bsre-enquiries-0.2.12-rollback.zip --export-sha256 CAPTURE_SHA256
```

The comparison accepts the exact 30-member roster in a ZIP containing the plugin folder or its direct contents. The retained rollback remains pinned. Container metadata such as ZIP compression and directory entries may differ. Each matching file must retain its original bytes. The verifier rejects unrelated, missing, altered, encrypted, oversized, duplicate or symbolic-link entries. It checks the complete roster before reading member data and never extracts files. Its result covers the two local inputs. Hostinger capture provenance, live provider state and change approval remain separate.

Ten synthetic tests and a separate repack of the exact retained rollback passed. The repack exercised all 30 members and took 0.041 seconds. Authenticated Hostinger bytes remain pending.

## Combined 0.2.17 evidence check

The `OFFPLAN_0217_PRIVATE_EVIDENCE` capture lists the relative path and SHA-256 of each private input. `check_offplan_release_evidence.py` recomposes the exact release archive and reconciles the rollback, native WordPress and Chrome, exported GTM bootstrap, direct REST and loopback HTTPS retries, Chrome retries across both replacements, saved TEST, and five-market hold receipts. The path checks confine private inputs to the named workspace. The optional `host_export` entry also runs the complete installed-plugin comparison against the pinned rollback.

The loopback run verified 17 TLS 1.3 requests and 25 checks across exact `0.2.12 → 0.2.17 → 0.2.12` native replacements. The local receiver recorded six synthetic receipts from eleven signed attempts. The exact retries preserved IDs, both changed bodies were rejected before relay, and measurement remained denied. All fixture processes exited and external transmissions were zero. Chrome execution across a hosting deployment and live receiver acceptance remain outside that run.

The separate loopback Chrome run kept the same native enquiry document open during each replacement. Seven assertions passed in six browser phases. Exactly four lead POSTs exercised both acknowledgement faults and retries. Both retries preserved the body, request ID and receipt. The verifier hashes all twelve served form assets against their two archived versions. Reloading or reopening a pending form and actual production deployment remain additional observations.

```text
python -B tools/offplan-lead-first/measurement-release/check_offplan_release_evidence.py --workspace PRIVATE_WORKSPACE --capture PRIVATE_CAPTURE.json --capture-sha256 TRUSTED_CAPTURE_SHA256
```

The receipt records existing offline verification and a separate launch `HOLD`. `--require-launch-ready` exits 3 on this offline-only scope. The tool cannot establish present provider state, authenticate the source of a Hostinger file, or imply live approval. The private capture and underlying exports stay on the authorized workspace.

## Attribution continuity and CTA diagnostics

```text
python -B tools/offplan-lead-first/measurement-release/compose_country_review.py /private/gtm-nonce-0217-PRIVATE-REVIEW.zip /private/attribution-0218-PRIVATE-REVIEW.zip --profile attribution-continuity-0218
```

The 53-member `0.2.18` review reproduces SHA-256 `be8a76ba2a9cb3dfbfcad37767a5d72c06c9ea632597a6a83c9ef9b00f849be3`. The five enquiry clients retain the latest permitted analytics touch across clean internal navigation and accept explicit inbound replacements. Existing advertising click continuity and purpose-specific browser storage remain in place. Seven scenarios ran against each actual client in a simulated page. Independently scoped Chrome checks verified the exact LF-preserving runtime member. The terminal Analytics adapter sends `phone_click` and `whatsapp_click` diagnostics with the existing consent and payload restrictions. The 14 check groups sent zero vendor requests and zero lead or Ads conversion submissions. This archive remains for review. Independent-purpose attribution through the full signed intake, actual provider acceptance, and the Hostinger release gates remain open.

## Combined 0.2.18 evidence check

The release checker accepts a complete successor group in the pinned 0.2.17 manifest format. Add `successor_archive`, `successor_browser`, `successor_attribution` and `successor_retry` together. It recomposes the exact 53-member archive, compares the actual served assets, and checks 11 native measurement gates, 14 native navigation gates and seven cross-version retry gates. Only the exact successor evidence changes the reported candidate identity. Earlier exported GTM bootstrap and direct REST and TLS observations retain their 0.2.17 identity.

The latest native Chrome rehearsal kept the form open through exact `0.2.12 → 0.2.18 → 0.2.12` replacements. Four lead requests produced two durable synthetic receipts and preserved the original IDs. Both request pairs started with a lost acknowledgement and completed with an unchanged retry. Twelve archived form assets matched. Optional measurement stayed denied and no vendor requests were sent. The verified local inputs still return `HOLD` for live release.

## English country Ads measurement review

```text
python -B tools/offplan-lead-first/measurement-release/compose_country_review.py /private/attribution-0218-PRIVATE-REVIEW.zip /private/country-ads-0219-PRIVATE-REVIEW.zip --profile english-country-ads-0219
```

The 53-member `0.2.19` r2 review reproduces SHA-256 `3abc01b3e92b09c81ae6dd3111c12b3421a536cb868935c857b8117d3522d13a`. The English Germany, France and Taiwan routes can request advertising measurement only with an exact path-to-published-page-ID binding, the route transport and master Ads switch, plus a current route-specific grant. The German route retains its existing consent namespace. India retains its separate native binding. The scoped Ads frame receives the fixed clean route and an opaque accepted receipt. The route flow leaves Analytics off and excludes click IDs and raw referrers. The tested client aliases leave canonical click history untouched. The r2 child checks the exact route's cookie prefix, matching the server and parent cleanup logic.

This review still requires the applicable consent disclosure and hosted acceptance, purpose-bound choice CSRF review, independently verified provider behavior, and a recovery test for a newly staged positive choice. A downgrade to `0.2.18` lacks the new English capture notices. The existing full-replacement proof applies to the `0.2.18` inputs. It cannot certify rollback after `0.2.19` English capture activation. The country Ads receipt remains distinct from verified paid-click attribution.

## Country consent-choice token review

The exact forward package also passed 43 local checks over 11 disposable WordPress CGI requests for French and Traditional Chinese. Both forms retained the canonical 13-field and 15-option contracts and produced one signed local TEST receipt per locale. Their optional measurement routes stayed unavailable with the separate English companion Ads choices enabled. The 65.616-second fixture sent no data outside the local mock. Human copy approval, published WordPress bindings and actual provider behavior remain open.

```text
python -B tools/offplan-lead-first/measurement-release/compose_country_review.py /private/country-ads-0219-r2-PRIVATE-REVIEW.zip /private/country-choice-0220-PRIVATE-REVIEW.zip --profile country-choice-csrf-0220
```

The 53-member `0.2.20` review reproduces SHA-256 `b7d9dedcdd7bf8c5f716824d0629bb7dc8ff6b70326c19006b5b65459100a2c0`. The existing country context supplies `ad_choice_csrf_token` only when advertising configuration and the exact route binding are eligible. The separate choice token is bound to the session, purpose, native route, page and notice. Its minimum age is two seconds and its lifetime is two hours. The form keeps its existing intake token, UUID and body. A missing or malformed choice token keeps optional measurement off. Five changed members passed syntax checks, and 11 focused PHP checks covered scope and expiry. The exact browser scripts consumed the new field in a simulated context-to-choice flow. An independent native fixture passed 31 checks, including both wrong-purpose denials and preserved signed TEST intake with measurement excluded. Provider transmissions were zero.

## English country intake recovery review

```text
python -B tools/offplan-lead-first/measurement-release/compose_country_review.py /private/attribution-0218-r2-PRIVATE-REVIEW.zip /private/country-recovery-0221-PRIVATE-REVIEW.zip --profile english-country-recovery-0221
```

The 53-member `0.2.21` recovery review reproduces SHA-256 `6425cbb8b88ca2ad7191927bfcae9ceb484a651f1fd56d08b7286ff60259f7f0`. It is an intake-only alternative for the three new English country measurement routes, with a distinct asset cache version. Matching recovery requests reuse the original route, UUID, body fingerprint and consent decision. Already linked receipts return directly from the existing WordPress capture. A staged receipt may complete through the idempotent receiver. Recovered enquiries deny optional measurement and retain their original receipt IDs.

The disposable native WordPress trial upgraded through `0.2.19` r2, `0.2.20` and the `0.2.21` recovery review. The 106 checks across 42 requests included pre-commit failure, lost acknowledgement after commit, repeated accepted replies and sibling-route and token denial. No external request was sent. Six exact browser-script retry cases also passed in simulation. Concurrent staged retries may still both reach the receiver, and a late failure can reset delivery-pending state. Hosted recovery and independent release approval remain open.

## Concurrent English country recovery review

```text
python -B tools/offplan-lead-first/measurement-release/compose_country_review.py /private/country-recovery-0221-PRIVATE-REVIEW.zip /private/country-recovery-0222-r3-PRIVATE-REVIEW.zip --profile english-recovery-concurrency-0222
```

The `0.2.22` r3 review reproduces SHA-256 `a873a5c67af5d2155328391ff9f3d01147ced1373ae6f521bffbe27caf54ca30`. For a staged English recovery record, one database session takes a nonblocking lock named for the selected database, capture table and UUID. Inside the lock the plugin rereads and validates the original capture. A busy valid request keeps the browser's existing same-ID retry response. Clean accepted receipts still return locally. The matching receipt link and pending-state update are each limited atomically to the owning session and eligible row state. Non-recovery calls cannot relay a recovery capture.

The coordination scope is a common database server with active sessions. Receiver idempotency still covers uncertainty when a connection drops after HTTP dispatch begins. Verify the hosted lock domain and recovery cutover before deployment. [MariaDB named locks](https://mariadb.com/docs/server/reference/sql-functions/secondary-functions/miscellaneous-functions/get_lock)

## Localized off-plan WhatsApp greetings

The `localized-whatsapp-0229` forward and `localized-whatsapp-recovery-0230` recovery profiles apply the same five draft greetings for UAE Arabic, German, French, India Hindi and Taiwan Traditional Chinese to the exact R6 package pair. Each changes two WhatsApp links per native template and the two plugin version declarations. Both preserve the approved destination, the public `/enquire/off-plan/` reference, English fallback, form fields, layout and existing consent and measurement code. Each URL has just one fixed `text` parameter. The new package versions make the changed release identity visible to existing cache and readback controls.

Use `compose_country_review.py BASE_ZIP OUTPUT_ZIP --profile localized-whatsapp-0229` with the exact `0.2.26` archive. Its result SHA-256 is `6588819c1b559a9ce2686f01dc38da3f85aaebb6ae8a9f644110174cba6283c7`. The recovery profile starts from exact `0.2.27` and produces `9dd71b76a657c6700430bdb357d5841519d6cd668368331120d1ca4510eacdee`. The separate `0.2.28` replay candidate retains its own review. The forward and recovery copies need market language review, deployed direct readback and the remaining activation gates before use.

Use `--profile localized-whatsapp-direct-recovery-0230` to reproduce the same recovery ZIP directly from the exact localized `0.2.29` forward. It retains all localized template bytes and reuses the original recovery changes against their pinned preimages. The composer compares every resulting member against the reviewed `0.2.30` roster.

## Paid-click attribution boundary

Use forward `0.2.20` for the country Ads review and recovery `0.2.22` r3 for the intake-only return path. In forward `0.2.20`, the Germany local-language route and three English country aliases require an exact click-free Ads iframe query. The canonical and India paths may pass a consented click ID to the canonical frame. The frame runs with `sandbox allow-scripts` and an opaque origin. Google documents first-party cookie and local storage for Conversion Linker and advises against iframe conversion tags for accurate measurement. Adding a click ID to the same iframe URL would leave that provider behavior unverified. [Conversion Linker](https://support.google.com/tagmanager/answer/7549390) · [Google Ads iframe guidance](https://support.google.com/google-ads/answer/9148089?hl=en)

Retain one accepted-enquiry destination and an immutable receipt transaction ID. Verify that any proposed design keeps full URLs, form data and click identifiers out of unrelated payloads, preserves existing decisions on retries, and honors refusal, withdrawal and QA exclusions. Before activation, inspect the rendered page, current GTM inventory, eligible route, consented request fields and the configured Ads action. A synthetic fixture may inspect local behavior with vendor traffic blocked. Record genuine Ads-side attribution and deduplication from an eligible real receipt and its Google diagnostic, separately from the prelaunch configuration checks. The approved delivery TEST remains excluded.

Google's multi-source website conversion beta is an option to assess separately. A click ID can satisfy its attribution-identifier requirement without contact matching. Verify eligibility for the exact action and require explicit approval for this transport, a revised disclosure and a plan to avoid browser/server duplication before implementing it. Current release artifacts retain the native action policy. [Google multi-source conversion requirements](https://support.google.com/google-ads/answer/16542291?hl=en) · [API transaction handling](https://developers.google.com/data-manager/api/devguides/events/google-ads/online/send-events#how-google-handles-multi-source-data)

Google ignores an uploaded click ID when the transaction already matches a browser event in the same action. An unmatched event uses its supplied identifier for an attribution attempt. The same-action transaction ID therefore handles duplicate receipts, while paid attribution requires evidence from the selected producer. The beta requires a manually coded website tag with an active transaction ID. Its account-specific eligibility and data governance remain separate release checks. [Google multi-source event handling](https://support.google.com/google-ads/answer/16542291?hl=en#zippy=%2Chow-google-handles-your-uploaded-conversion-data) · [Google beta FAQ](https://support.google.com/google-ads/answer/17111689?hl=en)

### Canonical runtime query review 0.2.23

The held `canonical-runtime-query-0223` profile matches the original query with WordPress's parsed values before issuing a runtime lease. Repeated names and raw fields that the PHP parser collapses now fail closed. Unique supported click identifiers retain their exact decoded values. The profile changes the two version declarations and `includes/measurement-runtime.php` in the pinned `0.2.20` forward archive. Regional measurement stays click-free and the signed intake, consent and recovery contracts retain their existing shapes.

Reproduce the 53-member private review with `compose_country_review.py BASE_ZIP OUTPUT_ZIP --profile canonical-runtime-query-0223`. Use the original `0.2.20` base SHA-256 `b7d9dedcdd7bf8c5f716824d0629bb7dc8ff6b70326c19006b5b65459100a2c0`. The resulting SHA-256 is `2e2be65e1274d1b6ed0d9175c27f12cde38b543d2d5ac1515992df8f9c8391a1`. Version-specific hosted readback, independent review and live Google attribution remain open.

## Arabic and Hindi native intake review 0.2.24

The held `regional-intake-0224` profile gives the two planned routes, `/off-plan-dubai-ar-ae/` and `/off-plan-dubai-hi-in/`, the native off-plan form and signed intake. English remains the canonical service page. Both variants keep the same field names and option values, verified phone and WhatsApp destinations, and a link to English. Arabic uses right-to-left layout with direction-aware controls. Revision 2 clips the spam-trap control in place within the RTL document to prevent horizontal overflow.

The original country map stays in `bsre_offplan_country_page_ids_v1`. The two new paths use the separate `bsre_offplan_regional_intake_page_ids_v1` option. Exact assigned CMS IDs, matching top-level slugs and published status are required for intake. Review builds and tests use disposable assignments. Both new routes keep optional Google measurement off and forward the canonical signed lead contract with empty attribution.

```text
python -B tools/offplan-lead-first/measurement-release/compose_country_review.py BASE_0223_ZIP OUTPUT_ZIP --profile regional-intake-0224
```

Use base SHA-256 `2e2be65e1274d1b6ed0d9175c27f12cde38b543d2d5ac1515992df8f9c8391a1`. The 59-member revision 2 has SHA-256 `a059b35048a667097efb58d99f7c0143813e49e9f1f0bd4a41674dc1039c1131`. The composer derives the new assets from original pinned members so changed files elsewhere in the same recipe cannot alter their preimages.

Existing package versions ignore the new map. Before any removal or downgrade of the new routes, reconcile pending receipt IDs and confirm an approved route-preserving recovery version or a verified drain. Actual CMS assignment, language and privacy review, operator coverage, hosted cutover, Google attribution and Ads readiness remain separate gates.

## Route-preserving intake recovery 0.2.25

The `0.2.25` version remains scoped to recovery from its reviewed forward package. The French and Traditional Chinese accepted-repeat improvement has a separate forward profile below.

The held `regional-recovery-0225` profile preserves the two new Arabic and Hindi forms, exact assets, CMS assumptions and separate page map from `0.2.24` revision 2. It keeps both forms intake-only. Their original pending requests use the existing signed, idempotent receiver. A linked receipt returns locally on an exact repeat.

The recovery package disables optional advertising on the three English aliases using the existing scope, and carries the r3 lock and linked-receipt code for granted pending captures. It also accepts an acknowledged refusal from the earlier browser when the retained intake capture matches the original body and the alias-derived receipt key. Recovery creates no new capture from a stale decision and restores no optional consent. Germany's local-language choice still uses the dedicated token. The release retains the strict canonical query validator.

```text
python -B tools/offplan-lead-first/measurement-release/compose_country_review.py BASE_0224_R2_ZIP OUTPUT_ZIP --profile regional-recovery-0225
```

The recovery profile uses forward SHA-256 `a059b35048a667097efb58d99f7c0143813e49e9f1f0bd4a41674dc1039c1131` and reproduces 59 members with SHA-256 `8c1c726ffd8d17133ac6be00eaf7da099f52da54578e05dc3b96e89a2bd2b2eb`. The installed version advances to `0.2.25` through native replacement, preserving the database schema. The granted-capture lock still depends on a single hosted database lock domain. Ordinary intake keeps the receiver's idempotency contract. Validate the production preimage, lock domain and exact installed digest under the independent review and change authorization before considering a live switch.

## GTM prepublication readback for the 0.2.35 website candidate

Before the separately authorized tracking cutover, verify the authenticated owned container Versions view and the full export of current live Version 1. Verify the selected Default Workspace 2 and export all of its objects. If the workspace is out of date, obtain a new complete reviewed export after resolving any differences under the applicable change approval. Use the actual current observation time and preserve the original exports privately. [Google publishing and version controls](https://support.google.com/tagmanager/answer/6107163?hl=en) · [Workspace conflict guidance](https://support.google.com/tagmanager/answer/7059647?hl=en)

Pin a `BSRE_OFFPLAN_GTM_PREPUBLICATION_READBACK` JSON object. It contains `scope`, the authenticated `account_id`, `container_id`, `public_id`, `observed_at_utc` in `YYYY-MM-DDTHH:MM:SSZ` format, `live_version_id`, `draft_workspace_id`, `live_export_sha256`, `draft_export_sha256` and `reviewed_forward_archive_sha256`. Use the original capture that already binds the owned container identity. Supply the start of the authorized cutover window in UTC.

For the owned GTM container, the native `exportTime` values in the retained JSON matched the independent UTC download observations. Both export times must fall inside the cutover window and at or before the authenticated readback. A fresh readback timestamp paired with an older export holds the cutover preflight.

```sh
python -B tools/offplan-lead-first/measurement-release/check_gtm_prepublication.py LIVE_EXPORT DRAFT_EXPORT FORWARD_035_ZIP READBACK TRUSTED_READBACK_SHA256 ORIGINAL_CAPTURE NOT_BEFORE_UTC
```

The checker matches the exact reviewed 0.2.35 archive, zero-tag rollback, one guarded bootstrap and one Page View trigger. It returns local evidence only. Hosted notes, independent approval, a separate tracking authorization and postpublication provider diagnostics still govern the cutover. Use the reconciled production TEST record and keep prelaunch diagnostic submissions and conversion events at zero.

## Published GTM export readback

After authorized publication, record the live version shown in the owned container's Versions screen and export that exact version. In a private observation JSON, record `scope` as `BSRE_OFFPLAN_GTM_VERSIONS_LIVE_READBACK`, the original `account_id`, `container_id` and `public_id`, `observed_at_utc` as `YYYY-MM-DDTHH:MM:SSZ`, `live_version_id`, and `live_export_sha256`. Pin the observation and the original native export capture separately. [Google Tag Manager version documentation](https://support.google.com/tagmanager/answer/6107163?hl=en)

```text
python -B tools/offplan-lead-first/measurement-release/check_gtm_publication.py LIVE_EXPORT LIVE_OBSERVATION OBSERVATION_SHA256 ORIGINAL_CAPTURE ORIGINAL_CAPTURE_SHA256
```

The checker matches the version ID, exact reviewed bootstrap and its one page-view trigger. The current empty version, the draft export and a version with changed content all hold. A match checks the saved content against the recorded live version. Verify the observation's source separately and collect delivery and attribution evidence independently.

## French and Traditional Chinese intake repeat 0.2.26

The `regional-replay-0226` profile changes the exact `0.2.24` r2 entrypoint version and country transport. After the existing route, request-body and capture checks, French and Traditional Chinese intake can return the original accepted IDs locally when the receipt is fully linked and `delivery_pending` is explicitly clear. The private receiver still handles unlinked or uncertain delivery. Both paths keep optional measurement denied.

```text
python -B tools/offplan-lead-first/measurement-release/compose_country_review.py BASE_0224_R2_ZIP OUTPUT_ZIP --profile regional-replay-0226
```

The review archive has 59 members and SHA-256 `d48af0e98eaed162500cdf90ed498daa7751c6b75af4470b63facb2ab192c384`. It preserves the existing locale and CMS bindings. The `0.2.25` recovery profile would use the receiver again for these two repeats. Qualify an exact recovery path for `0.2.26` before hosted deployment.

## Regional receipt recovery 0.2.27

The `regional-recovery-0227` profile is an upward version replacement for exact `0.2.26`. It preserves the reviewed `0.2.25` Arabic, Hindi and scoped English recovery behavior and keeps the `0.2.26` local repeat for confirmed French and Traditional Chinese receipts. Pending delivery still uses the signed receiver. The profile preserves locale bindings and the intake record schema.

```text
python -B tools/offplan-lead-first/measurement-release/compose_country_review.py BASE_0226_ZIP OUTPUT_ZIP --profile regional-recovery-0227
```

This composes 59 members with SHA-256 `6ecf1ad37d3002bf6bb59835e700707bb82d00bdeb40e58271e507eb79683623` from forward SHA-256 `d48af0e98eaed162500cdf90ed498daa7751c6b75af4470b63facb2ab192c384`. The native proof uses disposable WordPress, exact pending and linked records and outbound guards. Before any authorized hosted recovery, verify the actual installed bytes, database lock domain, safe restoration and receipt reconciliation.

## Canonical UAE provider evidence review

Use `check_provider_receipt.py` with privately held projections and SHA-256 pins supplied by the reviewer. The canonical UAE evidence must bind the same exact forward archive in the authenticated WordPress configuration and the genuine lead receipt. Select `--forward-version 0.2.29` for the localized release candidate. The default `0.2.26` selection preserves the previous evidence scope. The joined evidence also requires the owned GTM live export and original capture and the approved Secondary Ads action. Configuration alone and the dated `0.2.24` R5 report return `HOLD`.

```text
python -B tools/offplan-lead-first/measurement-release/check_provider_receipt.py CONFIG CONFIG_SHA256 --forward-version 0.2.29 --gtm-export LIVE_EXPORT --gtm-observation LIVE_OBSERVATION --gtm-capture ORIGINAL_CAPTURE
```

For separately authorized review of a genuine event, add `--paid-receipt PAID --paid-sha256 PAID_SHA256 --excluded-test-capture ORIGINAL_DELIVERY_TEST_RECEIPT`. The [projection fields](check_provider_receipt.py) bind the exact UAE off-plan ad, a signed intake receipt and one attributed conversion on the approved native action. Use exact UTC timestamps and SHA-256 digests of the original case-sensitive click identifier and Ads transaction ID across the reviewed observations. Keep the original evidence private. The checker reads the pinned TEST receipt locally to exclude its transaction even if the paid projection mislabels it. Missing evidence or provenance, replay and a scope mismatch return `HOLD`.

## India English provider evidence review

Add `--route india-en --forward-version 0.2.29 --release-review REVIEW --release-review-sha256 APPROVED_REVIEW_SHA256` to the configuration and GTM input command above. Supply a separately pinned business review manifest with the five paused Ads receipts. The reviewed scope must contain the India English route, either alone or alongside other reviewed markets. India evidence binds native CMS page 26865 at `/off-plan-dubai-en-in/` to the same approved Secondary action and owned live GTM version.

The configuration receipt, raw paid evidence and verified paid receipt must carry the same route path and exact SHA-256 pins for the Ads scope, staged readback, destination review and destination receipt. Use the same paid and TEST capture arguments described above. Review the signed intake, the exact reviewed India English ad and one genuine provider conversion before accepting paid attribution. The checker runs offline and sends no conversion.

The three observations support different parts of the evidence review.

- Google Ads API v26 `click_view.gclid` supports the click observation. It supplies a click identifier in the click reporting resource. [Click view field reference](https://developers.google.com/google-ads/api/fields/v26/click_view)
- The browser transaction ID and its network `oid` parameter are send-side evidence that can be compared with the signed receipt. Google says transaction IDs are used to suppress duplicate conversions and are unavailable in Google Ads reports. [Google Ads transaction ID guidance](https://support.google.com/google-ads/answer/6386790)
- Google Ads conversion reporting exposes aggregate metrics segmented by conversion action. Those metrics support action-level observation. One conversion in the aggregate and a matching browser transaction ID leave receipt-level attribution and deduplication unverified. [Google Ads API conversion reporting](https://developers.google.com/google-ads/api/docs/conversions/reporting)

An ordinary aggregate report presented as the per-event provider observation returns `HOLD`. To record a separately pinned aggregate-only projection, use the same `--paid-receipt` and `--paid-sha256` options with schema `bsre.offplan.ads-action-aggregate.v1`. Supply `configuration_sha256` and an `aggregate` object with `account`, `action_id`, `observed_at_utc`, `source_evidence_sha256` and provenance `AUTHENTICATED_GOOGLE_ADS_AGGREGATE_ACTION_REPORT`. The result records the projection digest, leaves paid attribution unmatched and exits with `HOLD`.

An exact paid evidence match requires independently verified originals that correlate the click, receipt and attributed provider event. Availability of a suitable transaction-level provider record remains open. Every result carries `launch_ready: false` and `activation_authorized: false`.
## Scoped Ads local receipt review 0228

Run `compose_country_review.py EXACT_0226.zip PRIVATE_0228.zip --profile scoped-replay-0228` with the pinned `0.2.26` archive. The 59-member output SHA-256 is `89d8ee1dc4203b48f60eb87bcebec8571c50912094720df9417dfcd2641c732e`. The profile changes two version values and the scoped country receive function. [Exact structured profile](SCOPED_REPLAY_0228_REVIEW.json)

Germany German, Germany English, France English and Taiwan English can acknowledge an already confirmed acceptance locally. After the existing route, origin, session CSRF, rate, payload and exact-body capture checks, the stored route and original advertising decision must match. The capture must be accepted with an explicit clear pending flag and two valid linked IDs. The response returns those IDs with both optional measurement purposes denied. A new, pending or staged record, an incomplete receipt, or a request with a different or missing decision continues through the signed relay under the original controls.

The existing intake-only locale behavior, database schema and runtime measurement code stay intact. The saved local acknowledgement records a historical acceptance. Current receiver presence, email reconciliation and hosted acceptance require their own evidence. The held `0.2.26` and `0.2.27` production preflight remains separate.

## Phone-field review archives

The 0.2.31 forward and 0.2.32 recovery review packages correct the off-plan phone pattern for HTML's Unicode-sets mode. Each edits seven templates and the two version markers in the plugin entrypoint. The recovery keeps the corrected templates and retains the prior scoped measurement recovery behavior.

```sh
python -B tools/offplan-lead-first/measurement-release/compose_country_review.py FORWARD_0229.zip FORWARD_REVIEW_0231.zip --profile phone-pattern-0231
python -B tools/offplan-lead-first/measurement-release/compose_country_review.py RECOVERY_0230.zip RECOVERY_REVIEW_0232.zip --profile phone-pattern-recovery-0232
python -B tools/offplan-lead-first/measurement-release/compose_country_review.py FORWARD_REVIEW_0231.zip DIRECT_RECOVERY_REVIEW_0232.zip --profile phone-pattern-direct-recovery-0232
```

The standalone and direct 0.2.32 outputs must match byte for byte. Expected SHA-256 values are `5316e41a4f6341296624e78b1320af3fb2f10060ae87774b58452b337dc522b8` for forward and `c3a32b7b664dfd1e0a3c35ac9cd0bebcce2699ffc104ef94733b1e28d61cbec7` for recovery. Use new private output paths outside Source. The combined hosted and action-time release checks retain their historical package pins. A successor production release requires authorized cutover, recovery and current live evidence.

For the standalone provider review, select `--forward-version 0.2.31` and provide the exact authenticated configuration and GTM evidence. India English also requires its separately approved paused Ads manifest. After eligible campaigns serve, the genuine paid evidence must bind to that same archive, the approved native Ads action and the exact transaction. Supply the original excluded TEST capture for the exclusion check. Results retain false launch and activation flags.

### Regional provider review

For Germany, France or Taiwan English, select `--forward-version 0.2.31` and the exact `--route` path `/off-plan-dubai-en-de/`, `/off-plan-dubai-en-fr/` or `/off-plan-dubai-en-tw/`. Supply an independently pinned business v2 review with the paused Ads inputs and `hosted_route_receipt`. The authenticated WordPress projection includes the hosted page ID and its `country_notice_version`. The separate GTM inputs prove publication for the approved configuration.

For the exact 0.2.35 forward, use the v3 business scope packet. The same command can take `--route /off-plan-dubai-de-de/ --forward-version 0.2.35` for German. It requires a separately reviewed German ad and authenticated WordPress configuration with the exact German native page ID and `bsre-de-offplan-ads-local-notice-v2`. A German configuration receipt pins the reviewed Ads and hosted records independently of Germany English.

The combined release check requires a route-specific SDK observation tied to those provider and hosted records. The optional [HAR inspector](../README.md#current-off-plan-release-review) can extract those network fields after the regional provider review. Regional configuration and clean transport are prelaunch evidence. Genuine paid-click attribution still requires separate evidence.

### Native GTM publication in the combined review

The business v2 manifest pins `gtm_live_export.json`, `gtm_live_observation.json` and `gtm_original_capture.json`. Collect the actual published-version export and the independently observed native Versions readback for the owned container. Keep the original captured workspace and rollback binding. Every selected route's GTM projection cites the same exact observation digest and whole-second UTC time within the hosted cutover review window. Archived paid evidence cites the verified live version.

The version 1 empty rollback export and the workspace draft remain recovery and review evidence. A current business release requires a verified published bootstrap version. Historical v1 review retains its original inputs.
