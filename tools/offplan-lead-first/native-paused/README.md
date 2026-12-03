# Five-market paused campaign batch

**Already applied24November2026. Do not upload this Add batch again.** [Actual IDs/statuses/budgets](APPLIED.json) record all five poolsPaused atAED2,500total average/day. The full account readback is24campaigns:21Paused/3Removed/0Enabled. New campaign settings, children and destinations remain unfinished.

This is a provider-native campaign CSV, separate from the keyword/RSA review CSVs. It changes only the retained UAE Buyers campaign budget toAED1,000 while keeping itPaused, and adds distinct Paused off-plan campaign shells for Germany350/France300/India500/Taiwan350. The five proposed average daily pools totalAED2,500. No old service/legacy campaign or resale group is enabled. The owner authorized this off-plan five-market scope; country weights are an operator proposal without invented economics.

Google native Preview returned5successful changes/0errors on24November2026. The downloaded result preserved all five Paused statuses and marked every row `# OK`. [Context](CONTEXT.json) binds exact33headers, input/output hashes and the account. Preview is not application, launch, platform/legal approval, language review or functioning destinations. No ads, keywords, lead records, contact data or final URLs are in this batch.

Only use the batch in account573-038-4686 after reviewing the exact current preview. This is a one-shot Add/Edit batch: after Apply, reconcile the provider result and actual campaign IDs before any further upload. Do not replay it or the historical generators. All four new Campaign IDs are deliberately blank before creation. Preserve the original reviewed bytes as evidence after application rather than editing them into a replay file.

## International paused-child CSV preflight

The [official workbook references](CHILD_TEMPLATES.json) pin the Google Ads web templates for ad groups, responsive search ads and keywords. The [preflight](../check_native_paused_children.py) checks a narrow projection of those headers and every row's explicit `Paused` status before Preview. Blank status can default to Enabled. Keep these child files separate from the existing campaign batch and from Google Ads Editor imports. [Web bulk upload templates](https://support.google.com/google-ads/answer/10702525)

```sh
python3 -B check_native_paused_children.py groups CHILDREN.csv CSV_SHA256 SCOPE.json SCOPE_SHA256 --children DE DE_READBACK.json DE_SHA256 --not-before "YYYY-MM-DD HH:MM:SS UTC"
```

Run from `tools/offplan-lead-first` with `groups`, `ads` or `keywords` matching the one entity type in the file. Use the exact header order defined by the verifier. Record `bsre.offplan.native-paused-child-batch-scope.v1`, the Real Estate `account_id` and the exact approved `groups` rows with `country`, `locale`, `campaign_id`, `ad_group_name` and `ad_group_id`. Each market requires its English group. The held Hindi variant and the existing UAE groups are outside this batch. Pin the CSV, scope and readbacks by SHA-256.

Repeat `--children MARKET FILE SHA256` for each selected market. Record a fresh authenticated `bsre.offplan.all-ad-group-readback.v1` for the exact parent. It includes `account_id`, `campaign_or_ad_group_changes` set to false for the observation, the observed parent's `campaign_state`, UTC `captured_at_utc`, provider `view_total` and complete `ad_groups` rows. Record each row's `campaign_id`, `ad_group_id`, exact displayed `ad_group_name` and `explicit_status`. The `view` records the exact `campaign_id`, `ad_group_statuses` as `["Enabled", "Paused", "Removed"]` and an empty `other_filters`. Start the window at the current action's evidence collection, on the same Dubai day as verification. For ads and keywords, capture saved groups after their separately authorized creation.

Set `ad_group_id` to null for group creation. The check requires that the proposed names are absent from each selected parent's complete all-status view. For ads and keywords, keep the exact reviewed country, locale and name and supply the observed paused group ID for each. The CSV carries only the saved group ID and offers no keyword URL overrides or other editable columns.

For the held Germany, France and India English purchase shortlist, add `--purchase-review REVIEW.json SHA256` to the `keywords` command. Use the digest recorded for the exact private purchase review. This compares all 18 placements with the held literals, match types, English routes, parent IDs and group names, with the CSV bound to the group's saved ID from the scope. Combine it with current `--children` captures when those IDs exist. A successful comparison reports `keyword_review_verified` and the placement count. Keyword and creative approval, destination acceptance, Preview and Apply remain separate. The existing shape-only check remains available for other reviewed batches.

### Exact responsive search ad copy check

Supply `--rsa-review REVIEW.json SHA256` to the `ads` command with the current `--children` captures and `--not-before`. The private manifest uses schema `bsre.offplan.paused-rsa-copy-review.v1` and the fields `schema`, `account_id`, `status` (`HOLD`), `apply_authorized` (`false`) and `ads`. Include one entry per selected group with `country`, `locale`, `campaign_id`, `ad_group_name`, `final_url`, `source_sha256`, `headlines` and `descriptions`. Take the copy and position requirements from the same exact source variant. Keep the original source digest in `source_sha256` and pin the complete review file separately. The saved group ID comes from the separately verified scope and native readback.

For a review that requires pins, the offline v26 builder takes the same pinned exact ad review, group scope and paused readbacks. It preserves asset order and `pinnedField`, requires a fillable set of headline and description positions, and prepares only `PAUSED` create operations with `validateOnly=true` and `partialFailure=false`. It contains no network or credential handling. [Google v26 request](https://developers.google.com/google-ads/api/reference/rpc/v26/MutateAdGroupAdsRequest) · [RSA pinning](https://developers.google.com/google-ads/api/docs/responsive-search-ads/overview)

```text
python3 -B build_paused_rsa_validation.py --scope SCOPE.json SCOPE_SHA256 --rsa-review REVIEW.json REVIEW_SHA256 --children DE DE_READBACK.json DE_SHA256 --not-before "YYYY-MM-DD HH:MM:SS UTC"
```

Repeat `--children` for every selected market. A hold has no request body. A valid local result remains held with provider preview, hosted destinations and Apply authorization unset. Use only reviewed copy and native identifiers. Obtain separate authorization for any provider validation and verify the provider readback before preparing a live save.

Write the headlines and descriptions as ordered lists of objects with `text` and `pinned_field`. Use `null` for an unpinned asset. The manifest can record the Google Ads positions `HEADLINE_1` through `HEADLINE_3` and `DESCRIPTION_1` or `DESCRIPTION_2`. The existing web CSV projection has no position columns. The checker holds any pinned review through that CSV format. Keep the exact pinned variant available for a separately reviewed pin-capable path. [Google Ads RSA assets and pinning](https://developers.google.com/google-ads/api/docs/responsive-search-ads/overview)

A match reports `rsa_copy_matches_review`, the review digest and the number of ads compared. The check compares the supplied review with the ordered CSV text and observed paused group scope. Independent copy approval and original source provenance remain separate. With or without this option, the checker leaves import readiness on hold.

### Before and after a paused RSA creation

Use `check_paused_rsa_inventory.py` with the same pinned `--scope`, `--rsa-review`, `--children` and `--not-before` inputs as the v26 validation builder. Use `--request` to print one read-only v26 Search request for all selected saved groups. It reads all three ad statuses and every ad type within that scope. The reconciler checks each returned group and parent pair. Retain the original response pages, including a zero-row result. [Google Ads v26 ad fields](https://developers.google.com/google-ads/api/fields/v26/ad_group_ad)

Save each phase as a private `bsre.offplan.paused-rsa-search-capture.v1` JSON object with `schema`, `source` (`AUTHENTICATED_GOOGLE_ADS_PAUSED_RSA_SEARCH`), `account_id`, `changes_made` (`false`), `started_at_utc`, `completed_at_utc` and `pages`. Preserve each page’s original `request`, `http_status` and `response`, including the field mask, total and pagination tokens as emitted. A terminal zero-row response with the matching field mask can omit the default zero count. [Google Ads Search pagination](https://developers.google.com/google-ads/api/docs/reporting/paging)

Use `--before FILE SHA256` to verify an empty baseline for every chosen group in the current action window. After a separately authorized creation, replay the same original before capture together with `--after FILE SHA256 --after-not-before "YYYY-MM-DD HH:MM:SS UTC"`. Set the after window after the provider has finished and after every before capture. The check requires exactly one new explicitly paused RSA per group, the exact desktop destination, no divergent mobile destination or ad-level URL overrides, and the exact text-and-pin pairs. It reports the provider order as one-based positions in the reviewed arrays.

The reconciler leaves approval, provider Preview, inherited URL settings, publication and activation to their existing checks. Resolve a missing or extra observation before another provider action.

### Account-wide alternative for empty parents

For `groups` only, an account-wide readback can replace the separate scoped child captures when every selected paused parent has zero ad groups. Pass both `--account-groups INVENTORY.json SHA256` and `--campaign-roster SETTINGS.json SHA256` in the current action window. Use the complete native Campaigns Settings roster and a `bsre.offplan.native-account-adgroup-inventory.v1` capture of the all-status Ad groups table. Record the full provider range, exact filter controls, readback time, and each visible campaign and ad-group ID until the distinct count matches the range. Retain complete original observations. The check also reconciles both protected UAE groups and holds any existing group under a selected parent, regardless of its displayed status. Ads, keywords and post-Apply reconciliation keep their original scoped inputs. The result leaves Preview and Apply approvals open.

The original positional command remains available for historical file inspection. It reports `MATCHED_PAUSED_CHILD_CSV_SHAPE_ONLY` with import readiness on hold. With the complete current readbacks the command can report `MATCHED_PAUSED_CHILD_CSV_AND_NATIVE_SCOPE`. Provider Preview, exact keyword and copy approval, live destination acceptance and separate permission still govern the import. Inspect any authorized Google Ads Preview for the exact selected identities, intended Standard Search groups, explicit paused additions and zero extra rows or errors. Reconcile an unexpected provider action or ambiguous write before another attempt. [Google Ads Preview and apply](https://support.google.com/google-ads/answer/10702433)

`Max CPC Bid Limit for Target IS` remains blank: that field does not set the Maximize Clicks cap. Before serving, verify/set CPC20, geographic presence, AI Maxoff, GoogleSearchonly, positive adjustments0 and daily10:00–19:00Dubai coverage; resolve actual native pages, consent/privacy/contact/delivery and all applicable release gates. Original resale group204397706314 and every non-offplan/legacy campaign remain paused; Removed stays removed. No Source merge or greenCI itself authorizes activation.

## Reconcile saved international groups after Apply

After a separately authorized group-only Apply, use the original reviewed CSV and null-ID scope. Supply a pinned `bsre.offplan.all-ad-group-readback.v1` for each selected parent from before the action and another from after it. Repeat both `--before` and `--after` for every market in the scope. Start `--not-before` with the current action's evidence collection on the Dubai day of verification. Set `--after-not-before` to the start of the post-Apply evidence collection, after the last before capture and after the provider finishes the Apply.

```sh
python3 -B check_native_paused_child_apply.py CHILDREN.csv CSV_SHA256 SCOPE.json SCOPE_SHA256 \
  --before DE DE_BEFORE.json DE_BEFORE_SHA256 --after DE DE_AFTER.json DE_AFTER_SHA256 \
  --not-before "YYYY-MM-DD HH:MM:SS UTC" --after-not-before "YYYY-MM-DD HH:MM:SS UTC" \
  --saved-scope-output /private/SAVED_GROUP_SCOPE.private.json
```

The [reconciler](../check_native_paused_child_apply.py) requires paused parents, all prior child rows, and exactly the reviewed new paused child names under their expected parents. On a match it creates a new private scope with observed saved IDs for later ads and keywords preflights. Keep it outside Source and retain its SHA-256 from the receipt. Those later preflights still need fresh native views. A mismatch returns `HOLD` without creating a scope file. Retain the native Preview, applied upload details, and complete campaign settings and budget evidence for their corresponding checks.

### Native Standard Search type and ID readback

Use `check_paused_group_type_readback.py` with the exact group `--csv FILE SHA256`, null-ID `--scope FILE SHA256`, current complete paused `--campaign-roster FILE SHA256` and `--not-before` UTC. Use `--request` to print a single read-only v26 Search for the selected international parents. It selects the native group type and all statuses without a type or name filter. The query excludes the UAE parent and rejects either protected UAE group identity in the resulting scope. The input Settings roster must include the protected UAE campaign as paused. [Google Ads v26 ad-group fields](https://developers.google.com/google-ads/api/fields/v26/ad_group)

Capture each phase as a private JSON object using schema `bsre.offplan.paused-group-type-search.v1` with `schema`, `source` (`AUTHENTICATED_GOOGLE_ADS_PAUSED_GROUP_TYPE_SEARCH`), `account_id`, `changes_made` (`false`), `started_at_utc`, `completed_at_utc` and `pages`. Preserve the original request, HTTP status, response, field mask and page tokens for every page. The before Search follows the pinned roster and must report zero groups. Run with `--before FILE SHA256` to verify that baseline.

After separately authorised creation, rerun with the original `--before` and `--after FILE SHA256 --after-not-before "YYYY-MM-DD HH:MM:SS UTC"`. The after window starts after the complete before capture and the provider operation. A match requires one exact-name paused `SEARCH_STANDARD` group per reviewed slot, each under its exact paused parent. The receipt includes the native type per saved ID and two kinds of private artifacts. Save `saved_scope.utf8_json` as the next `--scope` file and each `native_group_readbacks[MARKET].utf8_json` as its `--children` file. Preserve the supplied text as UTF-8 including its final newline and use the accompanying SHA-256. Both the pin-preserving validation builder and the RSA inventory accept these artifacts. Resolve mismatches before taking another provider action.

## UAE child prelaunch verification

Run `python -B tools/offplan-lead-first/check_uae_readback.py /path/to/private-readback.json` on a fresh, reconciled `bsre.offplan.uae-child-readback.v1` projection. It compares all enabled and paused UAE off-plan keyword rows and the single RSA to the pinned review evidence, checks the explicit resale pause, and screens the observed direct, account-level and shared exclusions. A match validates the saved scope. Fresh browser evidence, independent review, and the wider release gates still control activation.

For an authorized UAE release, pin fresh all-campaign and exact-parent all-status ad-group readbacks at each stage. The child capture uses `bsre.offplan.uae-all-ad-group-readback.v1`, with the account, UTC time, `campaign_or_ad_group_changes` false, provider `view_total`, and `ad_groups` rows containing `campaign_id`, `ad_group_id` and `explicit_status`. Its `view` records the exact `campaign_id`, `ad_group_statuses` as `["Enabled", "Paused", "Removed"]`, and empty `other_filters`. Use the complete frozen paused settings capture as the reference.

```text
python -B tools/offplan-lead-first/check_uae_activation_scope.py staged CAMPAIGNS CAMPAIGNS_SHA256 CHILDREN CHILDREN_SHA256 --reference PAUSED_REFERENCE --reference-sha256 REFERENCE_SHA256 --not-before "YYYY-MM-DD HH:MM:SS UTC"
```

`staged` checks the paused parent and enabled off-plan group. `enabled` checks the single enabled parent and off-plan group. If scope deviates during an authorized release, pause the UAE parent first and confirm containment. `rollback` also validates restoration of the off-plan group to Paused. All three stages require the resale group explicitly Paused and exact remaining campaign identities and statuses. Save captures within the applicable stage window. This check confirms entity scope. Separate readbacks cover individual ads, keywords, budgets, settings and live serving.

## Five-market activation scope readback

The reviewed scope file uses schema `bsre.offplan.activation-scope.v1`, the exact `account_id`, and a `markets` object keyed by the market codes eligible for that run. Each selected entry records its `campaign_id` and list of `offplan_ad_group_ids`. Verify these identities against the approved review before using them. Supply the full UAE child capture described above for every run. Use the same capture fields with schema `bsre.offplan.all-ad-group-readback.v1` for other selected markets. Keep raw captures and file hashes private.

```text
python -B tools/offplan-lead-first/check_offplan_activation_scope.py staged CAMPAIGNS CAMPAIGNS_SHA256 --reference PAUSED_REFERENCE --reference-sha256 REFERENCE_SHA256 --scope REVIEWED_SCOPE --scope-sha256 SCOPE_SHA256 --children AE UAE_CHILDREN UAE_SHA256 --not-before "YYYY-MM-DD HH:MM:SS UTC"
```

Repeat `--children MARKET FILE SHA256` for each other selected market. Save the `staged` match receipt and use `--prior FILE --prior-sha256 SHA256` for `serving`. Use the staged or serving receipt to verify `rollback`. Keep the same scope and reference pins and start the new observation window after the latest prior capture. The receipt records the earliest and latest timestamps across the Settings and all required child captures, including the protected UAE child capture in foreign-only scope. Both timestamps must fall within the applicable action window. Summaries without the earliest timestamp remain historical evidence. Pause affected parents promptly when containment is needed, then capture rollback evidence.

Keep the original complete staged child files alongside the receipt. A new serving or rollback check requires the staged capture digest and the same unreviewed group identities and statuses. Rebuild a dated receipt that lacks the digests using its retained original captures before verifying a new transition.

The verifier compares the complete account roster, the five fixed budget amounts, visible Search settings and exact enabled group scope. Its enabled daily total describes the configured amounts of the enabled parents. Action-time approvals, budget resource identities, ad and keyword review, native page and tracking acceptance, staff capacity, and actual serving use separate evidence.

For budget restoration, add all six options below to the `rollback` command. Use the original staged receipt and Settings capture from the same activation scope, even when `--prior` names its serving receipt. Save the original Search pages and assignment summary for each stage in the [business review format](../README.md#current-off-plan-release-review). Each Search must follow its corresponding Settings capture. The staged Search must precede the next stage and the rollback Search must read back all five original resources after the rollback Settings capture. Both Searches must show the five assigned parents paused with no additional attachments.

```text
--staged-receipt STAGED_RECEIPT.json SHA256
--staged-settings STAGED_SETTINGS.json SHA256
--staged-budget-assignments STAGED_BUDGETS.json SHA256
--staged-budget-search STAGED_SEARCH.json SHA256
--rollback-budget-assignments ROLLBACK_BUDGETS.json SHA256
--rollback-budget-search ROLLBACK_SEARCH.json SHA256
```

Supply the [required keyword rollback packet](../README.md#keyword-state-across-staging-serving-and-rollback) for the combined result. Successful keyword restoration returns `MATCHED_OFFPLAN_ROLLBACK_KEYWORD_RESTORATION`. When no budget inputs are supplied, `budget_restoration.status` reads `AWAITING_NATIVE_BUDGET_READBACK`. Verify budget restoration only when that field reads `MATCHED_OFFPLAN_ROLLBACK_BUDGET_RESTORATION`. An incomplete or conflicting proof exits 1 and reports `HOLD` while retaining the verified campaign and ad-group containment result. Use the [ad destination verifier](../README.md#configured-ad-destination-readback) for the individual rollback ad statuses.
