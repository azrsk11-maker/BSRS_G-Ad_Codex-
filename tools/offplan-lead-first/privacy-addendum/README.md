# Unpublished privacy addendum review copy

`NOTICE_ADDENDUM.en.html` is the primary English review copy for the existing enquiry notice. Five regional drafts follow it for the current off-plan markets. The [review manifest](REVIEW.json) pins all six fragments and records pending language and privacy review.

| Market | Regional review draft |
| --- | --- |
| UAE | [Arabic](NOTICE_ADDENDUM.ar-AE.html) |
| Germany | [German](NOTICE_ADDENDUM.de-DE.html) |
| France | [French](NOTICE_ADDENDUM.fr-FR.html) |
| India | [Hindi](NOTICE_ADDENDUM.hi-IN.html) |
| Taiwan | [Traditional Chinese](NOTICE_ADDENDUM.zh-Hant-TW.html) |

From the repository root, run `python3 -B tools/offplan-lead-first/privacy-addendum/verify_drafts.py`. The check verifies draft hashes, language and heading markup, the Arabic reading direction, both link targets and the numeric retention periods. Reviewers should use the exact pinned bytes, check the user-facing control label and verify the translated meaning and local disclosure placement.

Publication requires verified consent, withdrawal and retention behavior, operational monthly review of enquiries and matching Marketing email copies, and approval of the exact wording and placement. Use one reviewed fragment per localized notice page so its heading ID is unique. The Google data-use link belongs in the consent disclosure or the first layer of the linked policy. [Google disclosure guidance](https://www.google.com/about/company/user-consent-policy-help/) · [Google Business Data Responsibility](https://business.safety.google/privacy/)

## Review English placement

Use a saved public [WordPress Pages response](https://developer.wordpress.org/rest-api/reference/pages/) for the existing enquiry notice, page `26761`, and its separately checked capture SHA-256. The offline composer inserts the pinned English fragment immediately before the observed “Your choices” heading and preserves the surrounding rendered content byte for byte. Review this first-layer placement in the generated HTML:

```sh
python3 -B tools/offplan-lead-first/privacy-addendum/preview_placement.py "$capture" \
  --expected-sha256 "$capture_sha256" --output "$review_html"
```

The default preview uses public rendered content. For the authenticated code-editor body of page `26761`, add `--editable-body` and supply the independently recorded digest of the exact reviewed preimage. The editor review mode uses the same placement and preserves every original byte. Retain the unmodified body as the rollback copy. The generated file is a review candidate. Publication still requires approval of the exact wording and placement, and each translated notice still requires its own verified native binding and language review.

## Review complete regional notices

The German, French and Traditional Chinese drafts translate the page 26761 editor article, SHA-256 `03386137831a9666286786c69ad53d0db03124e2d6d221f6025dfbabfa4d1113`. Each retains the original enquiry, provider, receipt, contact and retention sections. The notice date identifies the original English text. These drafts add one first-layer section written for the exact planned Enquiries 0.2.31 route:

| Route | Draft disclosure |
| --- | --- |
| `/off-plan-dubai-de-de/` | Advertising measurement only when offered. The German panel provides allow and decline or withdraw controls. |
| `/off-plan-dubai-fr-fr/` | Intake with optional measurement off. |
| `/off-plan-dubai-zh-hant-tw/` | Intake with optional measurement off. |

```sh
python3 -B tools/offplan-lead-first/privacy-addendum/preview_localized_notices.py --out /path/to/private/review
```

The command verifies the exact draft pins and builds one WordPress Custom HTML block per locale. The [review manifest](LOCALIZED_NOTICE_REVIEW.json) applies to the three drafts above. Other destinations keep their existing review paths.

### Review the Hindi intake notice

The [Hindi draft manifest](HINDI_NOTICE_REVIEW.json) pins the same English source article and the separate Hindi text, including an intake-only disclosure. Create the Hindi WordPress editor block beside the three existing drafts with:

```sh
python3 -B tools/offplan-lead-first/privacy-addendum/preview_localized_notices.py \
  --out /path/to/private/review --include-hindi-draft
```

Review the exact rendered wording with a fluent Hindi reviewer and the privacy owner. Compare the contact choices, intake records and monthly review after 12 months from closure against the English source. The current release packages keep the Hindi intake page's English fallback until the localized text, native notice binding and hosted behavior are approved.

### Review the UAE Arabic intake notice

The [Arabic draft manifest](ARABIC_NOTICE_REVIEW.json) pins the same English article, an Arabic translation and a first-layer disclosure for the Arabic off-plan intake form. Both wrappers set right-to-left reading direction. Create the exact WordPress editor block with:

```sh
python3 -B tools/offplan-lead-first/privacy-addendum/preview_localized_notices.py \
  --out /path/to/private/review --include-arabic-draft
```

Have a fluent Arabic reviewer and the privacy owner check the exact block and its proposed native notice path, `/property-enquiry-privacy-notice-ar-ae/`. The form-specific disclosure states that optional analytics and advertising measurement are off for this form. It retains separate choices for responding to the enquiry and receiving news or offers. Review the effective date, the shared enquiry reference, and the monthly review of closed enquiries and corresponding email copies 12 months after closure. The existing general measurement addendum covers consent-choice retention if that capability is later offered. A native notice ID, form link and hosted behavior require separate verification.

### Review the native binding candidate

The private `localized-privacy-0233` archive profile builds from the pinned Enquiries 0.2.31 review package. It adds `BSRE_OFFPLAN_LOCAL_PRIVACY_PAGE_IDS`, a server configuration map from the enquiry paths in the table to approved native notice IDs. Each optional entry must identify a published root WordPress page using the default template, without a password, at the exact expected same-origin permalink. Its raw saved block must match the composed draft bytes. The intended notice slugs are `property-enquiry-privacy-notice-de-de`, `property-enquiry-privacy-notice-fr-fr` and `property-enquiry-privacy-notice-zh-hant-tw`. No native IDs are assigned in Source.

The German form and its optional Ads panel use the same verified notice. Prior German grant receipts use a different policy version. If the localized notice fails its checks, the intake form can use the English notice with its language label. The German panel stays off and the server rejects new positive choices. The existing revocation path remains available to an already open session. French and Traditional Chinese remain intake-only. The English routes keep their current notice scope.

Use only private review output paths for the composer:

```sh
python3 -B tools/offplan-lead-first/measurement-release/compose_country_review.py \
  path/to/exact-0.2.31.zip path/to/private-0.2.33-review.zip --profile localized-privacy-0233
```

Publication requires exact language and privacy approval, editor readback of the saved notice blocks and IDs, and hosted checks of the form links, German panel and consent behavior. The candidate does not register the notice pages, change live configuration or replace the existing rehearsal and release checks.

### Review the localized measurement recovery package

The `localized-privacy-recovery-0234` profile takes the exact 0.2.33 candidate. It preserves all three notice bindings and the corrected phone patterns. It reuses the prior scoped intake and same-ID recovery changes and adds the German v2 notice to their route list. Advertising runtime is disabled on four routes. The existing signed German withdrawal handler remains available to an open session while the route and intake guards pass. UAE and India keep their existing settings and scope.

```sh
python3 -B tools/offplan-lead-first/measurement-release/compose_country_review.py \
  path/to/exact-0.2.33.zip path/to/private-0.2.34-review.zip --profile localized-privacy-recovery-0234
```

Treat this as a scoped measurement stop. Before re-enabling any stopped route, review the consent epoch and verify that earlier grants cannot resume without current permission. Hosted recovery authorization and verification remain separate.

### Review withdrawal during the hold

The `german-withdrawal-0235` and `german-withdrawal-recovery-0236` profiles build from the exact 0.2.33 and 0.2.34 archives respectively. Both show the same German withdrawal control to visitors with a valid signed preference when the published German page has advertising paused or intake held. A new lead-intake session and an available localized notice are unnecessary for this withdrawal. The control uses its own same-origin POST and CSRF token. It signals other tabs before the request and retains the pending marker until denial is acknowledged. The ordinary German choice control still serves eligible 0.2.35 pages.

The action records denial through the existing consent repository. The package adds no grant path and no new click or lead fields. Published page ownership and the signed preference remain prerequisites. Verify held-page cache isolation, the exact endpoint and language links during hosted acceptance.

For repeatable recovery review, compose the exact 0.2.35 forward ZIP with `--profile german-withdrawal-direct-recovery-0236`. It reproduces the 0.2.36 recovery archive byte for byte and retains the two withdrawal files. The [v3 kit](../README.md#wordpress-review-kit) accepts that exact pair and the three reviewed article drafts.
