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

This preview uses public rendered content. An authorized WordPress editor must read back the current editable page, preserve its rollback revision and verify the exact approved placement before saving. Each translated fragment still needs its own verified native notice binding and language review.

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

The command verifies the exact draft pins and builds one WordPress Custom HTML block per locale. The [review manifest](LOCALIZED_NOTICE_REVIEW.json) applies to the three drafts above. Other destinations keep their existing review paths. Enquiries 0.2.31 still links localized forms to the English notice. Publication and use in the forms require language and privacy sign-off, verified native notice IDs and URLs, and a separate scoped change to bind each form and its consent panel to the approved notice.
