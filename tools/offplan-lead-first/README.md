# Off-plan lead-first country package

## WordPress review kit

Assemble the already reviewed WordPress components and the English notice into one private archive. The [operator note](wordpress-review-kit.md) describes the independent roles of the forward archive, scoped recovery, dated preimage and discovery companion. The notice remains a review fragment pending exact editable placement and approval.

```text
python3 -B tools/offplan-lead-first/assemble_wordpress_review_kit.py build WORDPRESS_REVIEW.zip --forward FORWARD.zip --recovery SCOPED_RECOVERY.zip --preimage DATED_PREIMAGE.zip --discovery DISCOVERY.zip
python3 -B tools/offplan-lead-first/assemble_wordpress_review_kit.py verify WORDPRESS_REVIEW.zip
```

Keep the kit private and extract its components for independently authorized actions. The kit verifier confirms the exact member inventory, component roles and bytes. Hosted acceptance and provider publication retain their existing reviews.

For the 0.2.31 forward and 0.2.32 recovery pair, use `--profile phone-pattern` on both commands and the phone-corrected input ZIPs. This v2 kit has its own component names, digests and [review guide](wordpress-phone-review-kit.md). The default profile retains the v1 0.2.29 and 0.2.30 pair and discovery 0.1.2.

For the 0.2.35 forward and 0.2.36 recovery pair, use `--profile german-withdrawal`. For `build`, add `--notice-drafts-dir` pointing to the three exact WordPress article outputs from the [localized notice composer](privacy-addendum/README.md#review-complete-regional-notices). The [v3 review guide](wordpress-withdrawal-review-kit.md) explains the role of each nested file and the remaining hosted checks.

## Current off-plan release review

For the exact joined WordPress package, set the release review schema to `bsre.offplan.current-release-review.v4` and its profile to `joined-retry`. Use the pinned v10 `technical_preflight` receipt. It names the 66-member forward and immediate inverse separately because both report plugin version 0.2.35. The retained 30-member installed preimage has its own role and still requires a fresh hosted readback. Use the immediate inverse only for rollback and keep shared-route measurement off when restoring it. [Joined package](https://github.com/azrsk11-maker/BSRS_G-Ad_Codex-/pull/353)

Use `check_gtm_prepublication.py --profile joined-retry` for the separately authorized capture of current native exports. Use `check_provider_receipt.py --release-profile joined-retry` for matching provider evidence. The existing versions and profiles still select the historical archives. An action showing **Awaiting conversions** can pass the read-only health check with no blocking setup issue after the hosted tracking checks. The prelaunch gate still requires genuine delivery on the installed candidate with zero new test submissions or conversions. First paid receipt attribution remains a separate observation. [Google Ads tracking status](https://support.google.com/google-ads/troubleshooter/13455130?hl=en-GB)

### Validate the paused international schedule

Run `build_paused_schedule_validation.py --request` to print the original advertiser, roster and schedule Search requests. Supply the reviewed UI references as `--roster FILE SHA256` and `--schedule FILE SHA256`, and the complete original Search as `--before FILE SHA256` with `--not-before "YYYY-MM-DD HH:MM:SS UTC"`. The readback must include all 24 campaigns and all schedule criterion statuses. The four paused international campaigns must have no configured intervals and the UAE must retain its neutral seven-day week. The tool then emits a held request for the 28 account-local 10:00–19:00 intervals. [Google Ads schedule fields](https://developers.google.com/google-ads/api/reference/rpc/v26/AdScheduleInfo) · [Validate-only request format](https://developers.google.com/google-ads/api/reference/rpc/v26/MutateCampaignCriteriaRequest)

Use `--validation FILE SHA256` to reconcile the original validate-only result. After any separately approved schedule change, add `--after FILE SHA256` to check the complete original roster, budget resources and schedule criteria again. Original criteria and unrelated campaigns must match, and the only additions must be the 28 reviewed intervals. A matched result is evidence for review. Staff coverage and release authority still require their own proof.

[`check_current_offplan_release.py`](check_current_offplan_release.py) joins separately reviewed receipts for the stated release profile and selected off-plan Search scope. Keep the evidence in a private directory. The authenticated reviewer supplies the independent SHA-256 for the manifest and verifies the actual source evidence. Each manifest entry binds one named evidence file to its exact bytes.

```text
python3 -B tools/offplan-lead-first/check_current_offplan_release.py REVIEW_JSON APPROVED_REVIEW_SHA256
```

The manifest has schema `bsre.offplan.current-release-review.v1`, scope `business` or `fixture`, a UTC `not_before_utc` and `documents` mapping the following names to lowercase SHA-256 values. Store each document as `NAME.json` next to the manifest, with the forward ZIP stored as `hosted_route_forward.zip`. A missing input only holds the affected section and its dependencies.

For the exact 0.2.31 forward and 0.2.32 recovery pair, use schema `bsre.offplan.current-release-review.v2` and add `"profile": "phone-pattern"` inside the independently hash-pinned manifest. Supply the separately pinned v8 technical preflight and current hosted, provider and authority documents for the same pair. The anonymous route checker verifies the required phone rule rendered in each selected published form. Recheck the hosted version and exact recovery separately at cutover. The v1 manifest retains its R7 technical and provider inputs. Each current authority check also uses the capacity evidence described below. India Ads-only evidence continues to use its existing v1 manifest.

For the exact 0.2.35 forward and 0.2.36 recovery pair, use schema `bsre.offplan.current-release-review.v3` with `"profile": "german-withdrawal"` and the pinned v9 technical preflight. Use fresh hosted and provider evidence for 0.2.35. The existing strict phone, lead-and-transaction matching, native GTM, locale and consent checks still apply. The v9 proof also binds the initial upgrade and restore, scoped recovery and three Chrome withdrawal receipts.

The v3 manifest uses `bsre.offplan.approved-privacy-review.v2` and `bsre.offplan.published-privacy-evidence.v3`. For each published German, French or Traditional Chinese route, the reviewed entry includes `page_id`, `locale`, `privacy_url`, `notice_page_id`, `notice_block_sha256` and `notice_variant`. The published document adds `native_notice_readbacks`, keyed by exact notice URL, with the published root WordPress page identity and raw editor block. Reconcile the exact visible public article and the form link with `hreflang`. Use the canonical English disclosure on the other routes. The intake-only French and Traditional Chinese pages have no Ads runtime to retire.

The 0.2.35 provider checker supports UAE, India English, the Germany, France and Taiwan English routes and the German-language route. India and regional routes require their separately pinned v3 scope packet. Use `german-withdrawal` for the matching regional HAR descriptor. Germany English uses the existing `de_provider_configuration` and `de_provider_configuration_receipt`. German uses `de_de_provider_configuration` and `de_de_provider_configuration_receipt`, with its own native page, localized notice policy, reviewed ad destination and granted transport capture. A selected route outside this provider scope remains held. The recovery package stays outside the forward evidence scope. Publication and activation decisions remain separate.

### Verify published country pages outside the paid scope

The v3 German withdrawal profile can verify the six reviewed country aliases when the website cutover includes aliases outside the selected paid destinations. Pin the exact `hosted_route_review`, the original native inventory and anonymous capture, the forward ZIP, and the applicable native draft scope and batch. The hosted route receipt, published privacy, public discovery and scoped rollback must all cover the complete published scope. Hold a broader website release until the required evidence is available.

When extra country aliases are published, save `hosted_website_only.json` with schema `bsre.offplan.hosted-website-only-evidence.v1`. Pin it in the same independently reviewed business manifest. Record the authenticated WordPress readback as `AUTHENTICATED_WORDPRESS_COUNTRY_BINDING_READBACK`, with `observed_at_utc`, `source_evidence_sha256`, `site_origin`, `scope_sha256`, `forward_archive_sha256`, `hosted_route_receipt_sha256` and `hosted_route_review_sha256`. Set `routes` to the exact extra published paths and native page IDs. Record the complete `BSRE_OFFPLAN_COUNTRY_ADVERTISING_BINDING` as `country_advertising_bindings`, using an empty object for an absent binding. Retain the original private acquisition evidence. The binding must contain exactly the selected country advertising paths and native IDs. The archive uses this binding for eligible country aliases and disables Analytics on those aliases. Website-only India English remains held because its renderer uses the shared master measurement setting.

The native inventory collector has a `runtime-bindings` mode for the private acquisition. Use the same independently approved site bootstrap and configuration needed for HTTP. Confirm that any skipped components cannot supply a relevant constant or setting before relying on an absent value.

```sh
wp --path="$approved_wordpress" eval-file --use-include "$reviewed_capture_script" runtime-bindings > "$private_capture"
```

The `bsre.offplan.native-runtime-bindings.v1` record contains the allowed advertising and privacy route maps with their definition state, the country transport flag, and the two stored page maps. It reports only three effective measurement flags when the public configuration function is loaded. A missing function is recorded as unavailable. Verify CLI and HTTP equivalence in the separately reviewed cutover window, reconcile the captured `country_advertising_bindings.routes` against the exact hosted IDs, and pin the original private evidence in `source_evidence_sha256`.

Take the country-binding readback after the public privacy verification and before the independent browser readback. Include every extra website-only alias in `hosted_measurement_checks.routes`. Use an ordinary anonymous browser view and record zero `optional_choice_controls`, `optional_runtime_frames` and `optional_provider_requests`, a null `granted_ads_transport`, and `withdrawal_retired_runtime` false. Keep the existing default denial, private payload exclusion and zero submission and conversion checks. Capture granted Ads transport and provider configuration only on the selected paid routes. A paid selection that includes an intake-only locale still holds at provider configuration.

### Screen the whole-tab denial capture

For the existing default-denial and withdrawal review, retain a private, sanitized Chrome DevTools HAR with all request types and frames. Use a fresh denied page for the `default` observation. For `after_refusal_reload` or `after_withdrawal_reload`, confirm the choice first, clear the capture, then reload the exact owned route. Use an unfiltered network log and bypass the browser cache for the landing document. Avoid form submissions during the capture.

Provide a separately pinned descriptor with schema `bsre.offplan.denied-measurement-har-review.v1`, `scope` of `business` or `fixture`, exact `landing_url`, `phase`, `capture_started_at_utc`, `observed_at_utc` and `whole_tab_unfiltered` equal to true.

```sh
python3 -B tools/offplan-lead-first/inspect_denied_measurement_har.py \
  "$private_har" "$har_sha256" "$private_review" "$review_sha256"
```

The report counts known provider traffic, first-party optional runtime URLs, conversion paths, other cross-origin requests and requests outside GET and HEAD. It omits raw request details. Review flagged requests against the full private capture. The inspector supports the existing independent browser review. Choice persistence, immediate withdrawal and unrecorded or unrecognized traffic require separate observation.

### Collect v3 published privacy evidence

Use the independently reviewed `approved_privacy` and the current `hosted_route_receipt` after authorized publication. When the scope contains a localized notice, capture its exact editor page using the same reviewed read-only WordPress bootstrap and database prerequisites as the [native inventory](#native-wordpress-handover). The collector reads only explicit approved notice IDs that match WordPress configuration and the pinned text. Keep the capture and all hashes private.

```sh
wp --url=https://blackswanrealestate.ae --skip-plugins --skip-themes \
  eval-file --use-include "$reviewed_notice_capture_script" "$approved_privacy" > "$native_notice_capture"
python3 -B tools/offplan-lead-first/capture_published_offplan_privacy.py \
  "$approved_privacy" "$approved_sha" "$hosted_route_receipt" "$hosted_sha" "$anonymous_capture"
python3 -B tools/offplan-lead-first/assemble_published_offplan_privacy.py \
  "$approved_privacy" "$approved_sha" "$hosted_route_receipt" "$hosted_sha" \
  "$anonymous_capture" "$anonymous_sha" "$published_privacy" --native "$native_notice_capture" "$native_sha"
```

For English-only scope use the last two commands and omit `--native`. The public collector fetches only the exact reviewed form and notice URLs, once per unique notice. The assembler binds the independent captures in order and checks the exact form link and notice article before writing `published_privacy`. Capture success establishes matching readback evidence. It does not establish provider transport, publication approval or Ads eligibility.

| Section | Reviewed receipt names and purpose |
| --- | --- |
| Review packages | `technical_preflight` is the exact retained R7 receipt for the two archives and the earlier reconciled, excluded TEST. |
| Ads scope | `ads_scope`, `ads_staged`, `ads_destination_review`, `ads_destinations`, `ads_schedule` and `ads_budget_assignments` bind the same paused account, child scope, ad URLs, staffed schedules and five distinct average daily budget resources. Selected markets retain their shares of the AED2,500 total. |
| Full account roster | Supply the original complete Campaigns → Settings captures already used by the staged and schedule checks as `ads_account_settings` and `ads_account_reference`. Their manifest hashes must match the receipts. The release review compares all 24 campaign IDs and their Paused or Removed states, rechecks the configured pools, matches the current timestamp to the schedule receipt and requires the frozen capture to predate the action window. |
| Search settings and geography | `ads_campaign_details` binds each selected paused Search campaign's Presence setting, enabled AED20 Maximize Clicks cap and planned daily amount to the full native Locations and Location exclusions tables. Each selected campaign requires its one approved country target and both Bangladesh and Pakistan exclusions in the same action window. |
| Positive keywords and URLs | `ads_url_options_capture` uses the v2 capture with `ads_keyword_review` for the exact nonremoved positive keyword IDs, text, match types and states in every selected group. The capture checks URL options on the same account, campaigns, groups, ads and keywords. |
| Keyword state | `ads_keyword_enablement` identifies the exact reviewed criteria to enable. `ads_staged_keywords` and `ads_serving_keywords` prove the complete baseline and the exact serving states for selected and protected sibling criteria. |
| Effective negative keywords | `ads_effective_negatives` captures all current account negatives, selected campaign and ad group negatives, and shared negative lists with their campaign assignments. The keyword gate checks the inventory against the exact positive roster. |
| Hosted routes | `hosted_route_receipt`, `hosted_cutover`, `candidate_delivery`, `approved_privacy` and `published_privacy` link published routes to the verified installed predecessor, installed forward version, reviewed disclosures, scoped recovery and authenticated current delivery evidence. |
| Original hosted route inputs | Business reviews also pin `hosted_native_inventory`, `hosted_anonymous_capture`, `hosted_route_review` and `hosted_route_forward`. Pin `hosted_native_draft_batch` for staged IDs and `hosted_native_draft_scope` when the batch is scoped. Keep the archive private. Both the prelaunch and the archived paid review replay the original route check from these inputs and require the resulting receipt to match in full. [Collection and replay](#hosted-native-route-readback) |
| Public discovery | `hosted_discovery` binds each published native route to a fresh anonymous direct response with explicit noindex and verified exclusion from its public discovery surfaces. |
| Tracking setup | `hosted_measurement_checks` records actual consent and payload checks on the selected hosted routes with Ads paused. The UAE route uses `provider_configuration` and `provider_configuration_receipt`. India English uses `india_provider_configuration` and `india_provider_configuration_receipt`, pinned to page 26865 and the exact reviewed Ads scope. The phone-pattern profile supports Germany, France and Taiwan English through the `de_`, `fr_` and `tw_` variants of the two provider document names. These variants also pin the hosted page receipt and exact advertising policy. Each browser observation carries its own configuration pins. [Regional provider procedure](measurement-release/README.md#regional-english-provider-review) |
| Conversion goals | `ads_conversion_goals` reads the approved native Secondary action and each selected campaign's effective custom goal. It verifies that no selected goal makes accepted enquiries biddable. |
| GA4 imports | `ads_ga4_imports` verifies the Real Estate conversion owner and checks the owned GA4 property's Ads imports for direct and derived accepted-enquiry events. |
| Ads action health | `provider_action_health`, `provider_action_summary` and `provider_action_detail` bind the two authenticated views of the approved action to the exact Ads scope and configured routes. Both views must show `Active` or `Awaiting conversions`, and Details must show no blocking setup issues. |
| Approvals and staff | `authority` binds owner and independent review, the staffing roster, market and issuer evidence, and effective inherited Ads controls. `staffing_capacity` binds independently pinned evidence for the staff and receiver throughput. |

The current typed projections are defined in [the Ads checker](release_review_ads.py), [the hosted and measurement checker](release_review_hosted.py) and [the authority checker](release_review_authority.py). Private evidence and credentials stay outside Source. Raw captures are checked by their existing verifiers before their results are reviewed and put in this manifest.

#### Capture the approved Ads action's health

After the hosted configuration and browser checks, read the Real Estate Conversions Summary and then the exact Details for action `7873290954`. Use the [native capture fields](release_review_provider_health.py) and pin both files in the business manifest. Details supplies the exact action ID and explicitly records whether a blocking issue is present. Set the receipt's `source_evidence_sha256` with `native_pair_digest` over the two manifest pins and use the Details observation time at whole-second precision. Retain the original capture timestamps, including milliseconds when available. The paired status check uses neither historical conversion totals nor a test conversion to establish prelaunch health.

#### Read direct asset associations through Google Ads Search

Generate read-only account, selected campaign, selected group and reviewed RSA association requests with `official_ads_asset_associations.py --scope "$reviewed_scope" --scope-sha256 "$scope_sha" --ad-review "$reviewed_ads" --ad-review-sha256 "$review_sha"`. The tool prints Search request bodies and has no transport or credentials. The initial requests do not filter link status. Their row counts cover direct associations within each requested scope.

Save the original authenticated pages privately under `requests` in a `bsre.offplan.ads-asset-association-search.v1` capture. Include `account_id`, `scope_sha256`, `ad_review_sha256`, exact UTC `observed_at_utc`, and `changes_made` set to false. Each page contains its exact `request`, `http_status` and `response`. Add `--capture` and `--capture-sha256` on a second invocation. Complete pages yield deduplicated detail requests for the linked account-owned asset names. Incomplete pagination, inconsistent IDs and external-account ownership hold the follow-up. Review active fields and their exact destinations or contact identities against the approved scope.

Account-level automated asset controls still require the Google Ads UI. The request outputs carry no acceptance or release authority. [Asset reports](https://developers.google.com/google-ads/api/docs/assets/fetching-assets) · [Automated asset controls](https://developers.google.com/google-ads/api/docs/assets/automated-assets)

#### Read inherited location and feed asset sets

Use `official_ads_asset_sets.py --scope "$reviewed_scope" --scope-sha256 "$scope_sha"` to print three Google Ads Search requests for all statuses at the account and selected campaign and ad-group levels. The command makes no requests. Save each complete authenticated result privately using `bsre.offplan.inherited-asset-set-search.v1`, `phase` set to `links`, `account_id`, the exact `scope_sha256`, `observed_at_utc`, `changes_made` false, and `requests` keyed by the emitted names. Each page uses `request`, `http_status` and `response`.

Add `--links LINKS.json --links-sha256 DIGEST` to prepare follow-up reads. The command deduplicates enabled sets from all three levels, keeps removed links in the counts and emits no follow-up if there are zero enabled links. If follow-up reads are needed, save their complete responses in the same envelope with `phase` set to `details` and supply `--details DETAILS.json --details-sha256 DIGEST`. It checks ownership, IDs, page totals and timestamps, and yields counts for review. The private detail pages include feed URLs, location Place IDs and group parent set references where provided. Review current ownership and eligible destinations, resolving dynamic location groups in the applicable account and Business Profile views. Verify account automation and advertiser status separately. Attach these reviewed records to the inherited-assets evidence. [Asset set types](https://developers.google.com/google-ads/api/docs/assets/overview#asset_types_linked_to_asset_sets) · [Set membership](https://developers.google.com/google-ads/api/fields/v26/asset_set_asset) · [Location assets](https://developers.google.com/google-ads/api/docs/assets/location-assets)

Pin the private `ads_inherited_assets` document for business release reviews. Use schema `bsre.offplan.current-inherited-assets.v2`. Put the initial captures above in `direct_associations` and `asset_set_links`. Put the complete asset detail Search pages in `direct_details.requests`, keyed by the emitted `asset_details_*` names, alongside `direct_details.observed_at_utc`. Use null for `direct_details` only when no assets were linked. Put the original set detail capture in `asset_set_details` or use null when no links point to enabled sets.

Capture the saved controls in Google Ads Assets → Associations → More options → Account-level automated assets → Advanced settings. In `automated_asset_controls`, use `source` set to `AUTHENTICATED_GOOGLE_ADS_AUTOMATED_ASSET_SETTINGS` with the verified `account_id`, exact `captured_at_utc`, and `dynamic_sitelinks`, `automated_locations`, `automated_apps` and `automated_promotions` recorded as `Off` when all four saved controls show that state. A date-range performance table cannot establish a setting. [Google Ads automated assets](https://support.google.com/google-ads/answer/7175034?hl=en)

An enabled sitelink must use a reviewed native route applicable to every affected selected group. This includes inherited account and campaign links. URL templates, suffixes and custom parameters must be empty. The initial owned-funnel review holds unresolved location, feed, lead-form and direct contact assets, and keeps passive approved branding and informational assets within the existing review. Legacy associations outside the selected scope remain governed by their existing configuration.

The reviewer records the exact `authority.ads_review.inherited_assets_sha256` after the last observation and reviews ownership, content and attribution. The business checker replays the complete staged evidence from the original window. Supply the same v2 schema as `ads_serving_inherited_assets` after the serving Settings and destination captures and before the claimed paid click. Its effective route scope must match the reviewed staged scope. Preserve original captures privately. Older v1 evidence remains useful for dated inspection and needs a fresh v2 capture for release.

Supply `ads_campaign_details` as `bsre.offplan.campaign-detail-readback.v2` with the account, `scope_sha256`, `settings_capture_sha256`, `campaigns` keyed by exactly the selected market codes, and `geography`. Capture each selected campaign directly in Google Ads Campaigns → Settings. Keep the observed UTC time, campaign ID and name, paused status, budget and provider read-only indicators. Record the maximum CPC and its enabled state and the Locations targeting text. The approved Presence setting reads “People in or regularly in your included locations.”

For `geography`, capture the full authenticated all-campaign `locations` and `exclusions` tables. Each table records `source`, `account_id`, `campaign_filter`, `campaign_status`, `ad_group_status`, `other_filters`, `captured_at_utc`, `view_total` and `rows`. Use `AUTHENTICATED_GOOGLE_ADS_LOCATIONS_VIEW` and `AUTHENTICATED_GOOGLE_ADS_LOCATION_EXCLUSIONS_VIEW` respectively. Set the three campaign and status filters to `All` and `other_filters` to an empty array after confirming that scope in the UI. Save all pages and use the provider's total, or zero for its explicit empty state. Record each row's exact `campaign_name` and location `name`. Add `target_type` and `criterion_id` only when displayed in the source. The checker matches selected names to the pinned Settings campaign IDs and exact location names to the [Google geography reference](global-localization/GOOGLE-GEO-REFERENCE.json). The initial release accepts exactly Bangladesh and Pakistan in each selected campaign's location exclusions. Further selected exclusions require an updated reviewed scope.

Retain the original table captures privately. Use the original millisecond UTC timestamps in `YYYY-MM-DDTHH:MM:SS.sssZ` when available. The existing `YYYY-MM-DD HH:MM:SS UTC` format also works for whole-second source observations. Both current review and frozen staging replay require v2 evidence from the original action window. Use existing v1 receipts for dated Settings inspection and gather the complete v2 readback during a new staging window. Set `authority.ads_review.campaign_details_sha256` to the new exact `ads_campaign_details` manifest digest.

For paid evidence, also pin `ads_serving_campaign_details` in the same v2 format. Bind its Settings digest to the original `ads_serving_account_settings`, with each selected campaign showing Enabled. Refresh its individual settings, complete Locations and Location exclusions after the serving Settings and ad-group observations and before the attributed click. The frozen review rechecks the exact selected country, Bangladesh and Pakistan exclusions, Presence option and CPC cap. The rollback campaign and ad-group scope report records containment.

The phone-pattern release uses `bsre.offplan.positive-keyword-review.v2`. Add the approved `locale` to every group alongside its existing `campaign_id` and `criteria`. Each group's reviewed positive roster, ads and native destinations must share one exact locale, with an English group and keywords for every selected country. A regional group requires its own reviewed language and destination. The URL capture pins the full keyword review and compares every nonremoved criterion. The historical R7 review also supports its original v1 keyword input.

### Keyword state across staging, serving and rollback

Store the reviewed enabled subset as `ads_keyword_enablement` with schema `bsre.offplan.reviewed-keyword-enablement.v1`, `account_id`, `scope_sha256`, `keyword_review_sha256` and `groups`. For each selected ad group ID, record its `campaign_id` and the exact `enabled_criterion_ids`. The pinned `ads_keyword_review` continues to record the complete selected positive roster, including held criteria.

Use `bsre.offplan.positive-keyword-state-readback.v1` for the observed snapshots. Record `source` as `AUTHENTICATED_GOOGLE_ADS_POSITIVE_KEYWORD_STATE` with `account_id`, `scope_sha256`, `captured_at_utc` and `groups`. Supply the complete group roster from the original `ads_staged_ad_groups` for every selected parent and the UAE parent. Key each group by its ID and record `campaign_id`, `statuses` with `Enabled`, `Paused` and `Removed`, empty `other_filters`, `total` and `rows`. Key `rows` by criterion ID. Each row provides exact `text`, `match_type` and `status`. Retain removed rows and explicit empty views. Capture `ads_staged_keywords` after the staged Settings, group and positive URL readbacks, and capture `ads_serving_keywords` after the corresponding serving Settings and group status observations. Keep the original report pages and precise source times.

Submit the refreshed manifest and `bsre.offplan.current-release-authority.v4` after the final staged keyword observation. Its `ads_review` binds `keyword_review_sha256`, `keyword_enablement_sha256` and `staged_keyword_state_sha256` to the corresponding manifest digests. Frozen replay verifies the same authority and confirms that actual enabled keyword IDs match the exact reviewed subset. For rollback, use the pinned `FILE SHA256` pairs `--staged-receipt`, `--staged-settings`, `--staged-children`, `--staged-keyword-state`, `--rollback-keyword-state`, `--keyword-enablement`, `--keyword-review` and `--keyword-authority`. The keyword check compares all observed rows to staging, including held and sibling states. The existing rollback budget options also apply when budget restoration needs verification.

### Effective negatives

Use `bsre.offplan.effective-negative-inventory.v1` for the authenticated Google Ads negative inventory. Record `source` as `AUTHENTICATED_GOOGLE_ADS_NEGATIVE_KEYWORD_INVENTORY`, `changes_made` as false, the `account_id`, and the `scope_sha256`, `keyword_review_sha256` and `keyword_url_capture_sha256` pins. Record `observed_at_utc` at or after the positive keyword capture, in the same release window.

Each view has `total`, `other_filters` and `rows`. Preserve the reported full total, use an empty `other_filters` list, and key `rows` by current criterion ID. A criterion supplies the unwrapped `text` and normalized `match_type` (`EXACT`, `PHRASE` or `BROAD`). Include the `account` view and a view under `campaigns` and `ad_groups` for every selected ID, including observed zero totals. In the `shared_lists` view, key `rows` by list ID. Each list supplies `attachment_total`, every attached ID in `campaign_ids`, and a `criteria` view if it applies to a selected campaign. Set `criteria` to null for unrelated lists. Keep the underlying native captures private for the reviewer.

The local comparison checks Exact, Phrase and Broad negative matching against the reviewed positive literals in the affected groups. Unclear Han segmentation and lexical conflicts hold the keyword gate. Google matching behaviour, protected-intent review and independent approval remain separate requirements.

#### Read the negative inventory through Google Ads Search

Generate the five initial read requests against the exact reviewed scope. The tool prints request bodies and makes zero network calls.

```sh
python3 -B tools/offplan-lead-first/official_ads_negative_inventory.py queries \
  --scope "$reviewed_scope" --scope-sha256 "$scope_sha"
```

Use an already authorized Google Ads client to run each exact Search request. Save all pages privately in a `bsre.offplan.google-ads-negative-search-pages.v1` JSON object with `account_id`, `scope_sha256`, `observed_at_utc` and a `requests` map. The map uses the emitted request names. Each entry is an ordered array of `{request, http_status, response}` containing the sent method, URL and JSON body, HTTP status and untouched REST JSON. Keep authentication headers outside the capture. A subsequent request adds only the previous response's `nextPageToken` as `body.pageToken`. Record the final observation time after the positive keyword readback and all negative reads.

Rerun `queries` with `--capture "$capture" --capture-sha256 "$capture_sha"` to get any exact shared-list reads. An attached list owned by another customer requires verification that the owner belongs to the authorized manager hierarchy. Pass its verified ID with `--approved-manager` and use that same flag during assembly. Add the requested responses under their emitted names. Assign the complete capture its final digest.

```sh
python3 -B tools/offplan-lead-first/official_ads_negative_inventory.py assemble \
  --scope "$reviewed_scope" --scope-sha256 "$scope_sha" \
  --capture "$capture" --capture-sha256 "$capture_sha" \
  --keyword-review-sha256 "$keyword_review_sha" --keyword-url-capture-sha256 "$keyword_capture_sha" \
  --output "$new_private_inventory"
```

Assembly checks request identity, response totals, pagination, campaign and ad-group lineage, shared-list ownership and member counts. It uses enabled direct negatives and retains paused criteria in the raw capture for review. It fails if a list owner or membership cannot be resolved. The final inventory can be pinned as `ads_effective_negatives` after the reviewer checks its original authentication and native scope. [Google REST Search](https://developers.google.com/google-ads/api/rest/common/search) · [Paging](https://developers.google.com/google-ads/api/docs/reporting/paging) · [Shared sets](https://developers.google.com/google-ads/api/docs/targeting/shared-sets)

#### Verify the selected campaigns' conversion goals

Generate the two read-only Google Ads Search requests using the exact reviewed scope.

```sh
python3 -B tools/offplan-lead-first/release_review_conversion_goals.py \
  --scope "$reviewed_scope" --scope-sha256 "$scope_sha"
```

Keep all Search pages using the same private `{request, http_status, response}` format. Pin `ads_conversion_goals` as `bsre.offplan.ads-conversion-goal-search.v1` with source `AUTHENTICATED_GOOGLE_ADS_CONVERSION_GOAL_SEARCH`, the exact account and scope hash, `changes_made` false, `observed_at_utc` after the paused account readback, and `requests` keyed by the emitted names. Keep credentials outside the capture.

The release review checks the full approved Secondary action and counts each selected campaign's goal row. An attached custom goal must expose its current action membership. One that includes the approved accepted-enquiry action holds release even if the action is Secondary. An independently resolved custom goal that excludes the action passes this check. The gate leaves other campaigns outside its scope and does not establish conversion delivery. [Google Primary and Secondary actions](https://support.google.com/google-ads/answer/11461796?hl=en) · [Custom goals](https://developers.google.com/google-ads/api/docs/conversions/goals/campaign-goals#custom-goals)

#### Check the owned GA4 event for a direct Ads import

Generate and retain the two exact read-only searches with the same private Search page format.

```sh
python3 -B tools/offplan-lead-first/release_review_ga4_imports.py \
  --scope "$reviewed_scope" --scope-sha256 "$scope_sha"
```

Pin `ads_ga4_imports` as `bsre.offplan.ads-ga4-import-search.v1` with source `AUTHENTICATED_GOOGLE_ADS_GA4_IMPORT_SEARCH`. Use the exact Real Estate `account_id` and `scope_sha256`, `changes_made` false, `observed_at_utc` after the paused Ads readback, and `requests` keyed by the emitted names. The first query establishes the recorded Real Estate account as its own effective conversion owner. The second is scoped to the owned GA4 property and keeps the import statuses visible. Enabled `generate_lead` imports hold the release. Hidden and removed alternatives are inactive under Google's definition. [Owned property readback](../../docs/audit/TRACKING_CONFIGURATION_READBACK_2026-11-08.json) · [Conversion account](https://developers.google.com/google-ads/api/docs/conversions/getting-started) · [Conversion action statuses](https://developers.google.com/google-ads/api/reference/rpc/v26/ConversionActionStatusEnum.ConversionActionStatus)

#### Check Analytics rules for imported enquiry aliases

If the owned property has any other enabled imports, add `--analytics-admin` to the scope command above. It prints three GET descriptors and makes zero requests. Using authorized Analytics read-only access, collect the complete responses for the two web stream rule lists and the owned property's audience list. Save the raw request and response per page. Preserve the original query parameters and add the exact `pageToken` from the prior page until the response has no next token. The authenticated capture stays private and excludes credentials.

Add `analytics_admin` to the pinned Ads evidence with `source` set to `AUTHENTICATED_GOOGLE_ANALYTICS_ADMIN_REST`, its UTC observation time at or after the Ads read, and `requests` keyed by `eventEditRules`, `eventCreateRules` and `audiences`. Each value is the ordered list of `{"request": {...}, "response": {...}}` pairs. The guard checks exact resource and stream identity, applies the rule order, and holds a possible duplicate. Rules depending on a non-name condition, regex or runtime rename parameter can require review. An audience trigger with an imported name also requires review. This checks saved provider configuration. Actual receipt and attribution processing have separate acceptance checks. [Edit rules](https://developers.google.com/analytics/devguides/config/admin/v1/rest/v1alpha/properties.dataStreams.eventEditRules/list) · [Create rules](https://developers.google.com/analytics/devguides/config/admin/v1/rest/v1alpha/properties.dataStreams.eventCreateRules/list) · [Audience list](https://developers.google.com/analytics/devguides/config/admin/v1/rest/v1alpha/properties.audiences/list) · [Event processing order](https://support.google.com/analytics/answer/10085872)

In `authority` schema v2, set `staffing.schedule_receipt_sha256` to the reviewed paused Ads schedule receipt's digest and `staffing.time_zone` to `Asia/Dubai`. Under `staffing.coverage_by_route`, record each selected path's exact `locale` and `weekly_coverage`. Give every day Monday through Sunday a list of reviewed shifts with `start` and `end` in 24-hour `HH:MM`, an opaque `responder_ref` for the named responder and a private `coverage_ref`. Contiguous or overlapping shifts are accepted if they cover 10:00–19:00 without a gap for that locale. Earlier v1 evidence needs a current v2 projection before release.

Add a separately hash-pinned `staffing_capacity` document using schema `bsre.offplan.staffing-capacity-evidence.v1`. Bind the exact authority digest, account, reviewed scope, schedule digest, selected daily budget and `staffing.capacity_review_ref`. Set `daily_enquiry_target` to 345, `first_contact_target_minutes` to 30 and provide the current review observation and expiry in UTC. Each of `staff` and `receiver` supplies its own source category, private evidence reference and integer `supported_daily_enquiries`. The accepted staff sources are `OBSERVED_REAL_STAFF_WORKLOAD` and `OBSERVED_STAFF_REHEARSAL`. The receiver source is `AUTHENTICATED_MARKETING_RECEIVER`. The reviewer verifies actual staff response capacity against the contact target and actual usable receiver delivery capacity after existing commitments. Both must support at least 345. Use distinct evidence references. A synthetic receiver test, trigger cadence or an empty queue alone cannot establish receiver capacity. The verifier checks the projection and exact bindings. A separate human review establishes the truth of the underlying evidence.

Use a fresh authenticated Google Ads budget readback to build `ads_budget_assignments` with schema `bsre.offplan.campaign-budget-assignments.v1` and provenance `AUTHENTICATED_GOOGLE_ADS_CAMPAIGN_BUDGET_READBACK`. Include `account_id`, `currency_code`, `observed_at_utc`, `scope_sha256`, `settings_capture_sha256` and the reviewed private `source_evidence_sha256`. Under `assignments`, record each of the five parent campaigns by market with `budget_resource_name`, integer `amount_micros`, `period` and `nonremoved_attached_campaign_ids`. Obtain the complete nonremoved assignment list for each exact budget, including paused campaigns. The configuration matches when each resource belongs to its one intended parent and its own daily amount. Equal visible AED350 figures for Germany and Taiwan provide no resource identity evidence. [Google Ads campaign fields](https://developers.google.com/google-ads/api/fields/v26/campaign) · [Google Ads budget fields](https://developers.google.com/google-ads/api/fields/v26/campaign_budget)

Business release reviews also pin the original v26 Search pages as `ads_budget_assignment_search`. Use `release_review_budget_search.py --discover` to print the reference lookup for the five verified parent IDs. With the returned resource IDs in a local summary, run `release_review_budget_search.py SUMMARY SUMMARY_SHA256` to print the complete attachment query. These commands make no provider calls. The capture uses `schema` `bsre.offplan.ads-budget-assignment-search.v1`, `source` `AUTHENTICATED_GOOGLE_ADS_BUDGET_ASSIGNMENT_SEARCH`, `changes_made` false and the same account, observation time, scope and Settings identifiers as the summary. Set `source_evidence_sha256` in the final summary to the capture digest. Preserve `pages` with their exact request body, HTTP status and REST response. Keep the original readback private and omit authentication headers. The verifier replays the untruncated results and checks currencies, daily amounts, campaign statuses and every attachment to all five budgets.

For business postlaunch reconciliation, retain the complete action-time Settings capture as `ads_serving_account_settings` and the all-status ad-group captures keyed by market as `ads_serving_ad_groups`. Include every selected market and the shared UAE parent. Use the existing capture formats from the activation scope checker. Replaying them against the frozen account reference must reproduce the entire `ads_serving` receipt. This checks all 24 parent statuses, the selected off-plan groups and the paused UAE resale group.

Capture the serving budget assignments at or after the bound original serving Settings capture and at or before the paid click used for attribution. An earlier child readback cannot start the budget evidence window. Match the original Search pages and the same exact budget resource IDs from staging.

Keep the original serving schedule Search as `ads_serving_schedule_search` in the same Settings-to-click window. `official_ads_schedule_inventory.py --request --serving` prints the read-only advertiser time-zone and all-status schedule queries. Reconciliation matches serving parent statuses to the approved scope and requires the exact seven 10:00–19:00 Dubai intervals with neutral bids for each selected parent. Paused and removed criteria cannot supply a live interval. [Google Ads v26 schedule criteria](https://developers.google.com/google-ads/api/fields/v26/campaign_criterion)

Supply the original staged all-status views in `ads_staged_ad_groups`, keyed by the same markets. The review replays those views with the staged Settings capture and compares the rebuilt staged receipt before accepting the serving evidence. Serving and rollback require the prior receipt's staged capture digest and an exact match for every unreviewed group's identity and status. If a dated staged receipt lacks the digests, rebuild it from the retained original captures before using it for a transition.

Retain the all-status Ads views used by the destination checker as `ads_staged_ad_capture` and `ads_serving_ad_capture`. The business postlaunch review replays the originals against the reviewed ad IDs, statuses, and exact desktop and mobile URLs. The rebuilt transition must match `ads_serving_destinations`. An archived replay uses the bounded, observed serving readback time.

Supply `ads_serving_budget_assignments` and the separate `ads_serving_budget_assignment_search` alongside those captures. Bind both to the same serving Settings capture. The observed resources, amounts and assignments must match the verified paused configuration. Only the selected campaign parent IDs may be enabled in that budget readback.

### Account automation readback

Use `python -B tools/offplan-lead-first/official_ads_automation_inventory.py --request` to print a read-only v26 Search request for Real Estate recommendation subscriptions. It selects every subscription in the account, including paused entries. Run the request only through an authorized connection to 573-038-4686 and retain all response pages with no authentication headers. Store the private capture with the schema `bsre.offplan.ads-recommendation-subscriptions.v1`, source `AUTHENTICATED_GOOGLE_ADS_RECOMMENDATION_SUBSCRIPTION_SEARCH`, account ID, UTC `observed_at_utc`, `changes_made: false` and the existing Search `pages` envelope. Verify its SHA-256 and action-time window by passing `CAPTURE.json SHA256 --not-before "YYYY-MM-DD HH:MM:SS UTC"` to the same script. Any enabled subscription holds this part of the review. [v26 fields](https://developers.google.com/google-ads/api/fields/v26/recommendation_subscription) · [Google subscription guidance](https://developers.google.com/google-ads/api/docs/recommendations#retrieve_subscriptions)

Verify the full Auto-apply settings in the advertiser UI or via the subscription API where its coverage is established. Reconcile discrepancies if both are recorded. Inspect Tools → Bulk actions → Rules and Scripts in the advertiser and each authorized manager context capable of operating on this account. For enabled or scheduled items, retain the status, action, cadence, time zone and target scope. Use the relevant manager's time zone for manager rules. If linked-manager or dynamic target coverage is unresolved, leave the automation review open. Check separate Solutions schedules, scheduled uploads and any existing external integration known to write campaign settings. Keep the inspection read-only. Running or previewing a script can have side effects. [Auto-apply settings](https://support.google.com/google-ads/answer/10276359) · [API coverage](https://developers.google.com/google-ads/api/docs/recommendations#recommendation_types) · [Manager rules](https://support.google.com/google-ads/answer/7531615) · [Scripts inventory](https://support.google.com/google-ads/answer/188712) · [Preview behavior](https://developers.google.com/google-ads/scripts/docs/preview) · [Solutions](https://support.google.com/google-ads/answer/14200428) · [Scheduled uploads](https://support.google.com/google-ads/answer/10702433)

Use `official_ads_automation_inventory.py --manager-links --request` to prepare a second read-only Search for the advertiser's direct manager links. Keep the same capture envelope with schema `bsre.offplan.ads-direct-manager-links.v1` and source `AUTHENTICATED_GOOGLE_ADS_CUSTOMER_MANAGER_LINK_SEARCH`. Replay it with `--manager-links CAPTURE.json SHA256 --not-before "YYYY-MM-DD HH:MM:SS UTC"`. The replay separates active and pending direct links. Keep the resulting IDs private. Reconcile them with Access and security → Managers, then establish ancestry and the authority of each applicable manager before inspecting its own automation. Verify the signed-in owner, filters and complete row ranges in each context. Bulk actions owned higher in the hierarchy can be invisible from a client view. [Direct link fields](https://developers.google.com/google-ads/api/fields/v26/customer_manager_link) · [Bulk action ownership](https://support.google.com/google-ads/answer/9254269)

Change History can help identify prior sources. Past inactivity leaves future schedules unresolved. The dated automated-asset settings and the API subscription check cover their own surfaces. Obtain matching action-time UI and manager evidence before accepting the complete automation gate. [Change Event scope](https://developers.google.com/google-ads/api/docs/change-event) · [Manager hierarchy](https://developers.google.com/google-ads/api/docs/account-management/get-account-hierarchy)

Pin the reviewed `ads_automation` summary for the off-plan business release and retain the original source bundle privately for independent review. Use schema `bsre.offplan.ads-automation-review.v1`, method `AUTHENTICATED_CONFIGURATION_READBACK`, the exact account, `scope_sha256`, `settings_capture_sha256`, `source_evidence_sha256`, observation and expiry in `observed_at_utc` and `valid_until_utc`, and zero `production_synthetic_conversions`. The `automation` object uses the six existing zero-count activation safeguards in [release_packet.py](../release-control/release_packet.py). Include scheduled uploads among the applicable writer surfaces and list the active direct managers covered by the review under `reviewed_direct_manager_ids`. Optional `ads_recommendation_subscription_search` and `ads_direct_manager_link_search` documents are replayed if pinned. An available direct-link Search must agree with the reviewed active manager list. These supplements do not establish manager ancestry or replace the native job and writer review. The business report checks the same summary against the live review window and the frozen prelaunch window used for paid receipt review.

### Read the receiver recipient quota

The [manual diagnostic](receiver-quota/inspect.gs) uses the same MailApp quota method as the existing receiver. It produces one execution-log entry containing its schema, UTC observation time and remaining recipient slots. It accesses no workbook, intake records or mailbox contents. [Google MailApp recipient quota](https://developers.google.com/apps-script/reference/mail/mail-app#getRemainingDailyQuota())

After review and authorization to add the separate file to the existing Apps Script project, verify the Marketing trigger owner in the native UI. Run `inspectBsreReceiverMailQuota` from the editor as that account. Preserve the existing manifest, scopes, triggers and deployment. If Google requests a new permission, stop and retain the existing project configuration. Store the aggregate log privately with the verified trigger owner, project and observation time. Use the same time window as the shift and carry-in review.

The result is the remaining recipient quota for that execution. Receiver capacity evidence still needs the same-period queue, existing commitments and actual delivery timing. The current receiver defers a quota-blocked row for 60 minutes. The staff review must account for whether enquiries can meet the 30-minute first-contact target when email is delayed. [Google Apps Script quotas](https://developers.google.com/apps-script/guides/services/quotas)

### Replay a receiver shift for capacity review

Run `reconcile_receiver_shift.py --cadence CADENCE --cadence-sha256 DIGEST --queue QUEUE --queue-sha256 DIGEST --sender SENDER --sender-sha256 DIGEST` on the privately retained, reviewed Version 2 captures. The checker uses the Apps Script execution rows, the post-shift Marketing queue status read and the sender timing projection from the same Dubai day. It rejects crossed windows, incomplete counts and unknown queue states, and emits aggregate observations only. Preserve the original capture hashes and keep the originals outside the repository.

The schedule ceiling assumes up to five attempts per observed trigger run. Sender-state counts do not confirm arrival in the inbox. The three captures provide no opening carry-in, competing quota use or delivery receipt, so this replay cannot establish capacity or authorize a release. For staff timing and case-level inbox reconciliation, use the existing [daily lead operations report](../release-control/README.md).

### Prepare one staff assignment for owner review

The receiver creates the accepted enquiry in the private intake register before notification. The [local assignment builder](staff-assignment/build_assignment.mjs) prepares the existing 20-column staff workbook row for one reviewed off-plan enquiry. The input contract and a fictional example are in the [local tests](staff-assignment/build_assignment.test.mjs).

```sh
node tools/offplan-lead-first/staff-assignment/build_assignment.mjs \
  /private/review.json REVIEWED_SHA256 /private/new-assignment.json
```

The Marketing owner supplies reviewed bytes for an accepted, genuine, unassigned enquiry, confirms current contact permission and checks that no assignment already exists. Supply only the listed enquiry fields, the review time and explicit expiry. A valid input creates one local file with typed literals and no replacement of existing files. Keep those private files outside Source. The output contains no conversion or attribution data.

Before any separately approved production insertion, recheck contact permission, expiry and duplicates against the private intake and exact separate assignment workbook. Use numbers and booleans as typed values and text as literal cells. The file prepares a new version-one assignment and cannot renew or reassign an existing one. Current production binding, authenticated staff access, owner assignment timing and sustained coverage still need evidence.

### Official Google Ads readback

The [MCP ToolsConfig](official-ads-tools-config.yaml) is for the official Google Ads MCP 0.0.6 server. Set `GOOGLE_ADS_MCP_TOOLS_CONFIG` to its absolute path when using an authorized connection. The tool inventory should contain only `search_search` and `metadata_get_resource_metadata`. The YAML controls exposed tools. Google Ads credentials control account access. [Official MCP server](https://github.com/googleads/google-ads-mcp)

`python -B tools/offplan-lead-first/check_official_ads_readback.py queries` prints two structured `tools/call` parameters for the Real Estate customer. The campaign request has no status filter or row limit, so paused and removed rows are included and new campaigns can be detected. The conversion request selects the one approved action by ID. A manager ID is omitted from both request objects. [Campaign fields](https://developers.google.com/google-ads/api/fields/v26/campaign) · [Campaign budget fields](https://developers.google.com/google-ads/api/fields/v26/campaign_budget) · [Conversion action fields](https://developers.google.com/google-ads/api/fields/v26/conversion_action) · [Removed campaign reporting](https://developers.google.com/google-ads/api/docs/reporting/uireports#common_differences)

Preserve the exact call arguments, UTC capture time and authorized account context with the raw response in private evidence. Save the returned flat row arrays for the checker. Use independently retained byte digests for each array and the retained 27 November paused Settings capture, whose SHA-256 is pinned in the verifier.

```text
python -B tools/offplan-lead-first/check_official_ads_readback.py verify
    --campaign-rows CAMPAIGN_ROWS.json --campaign-sha256 RETAINED_CAMPAIGN_DIGEST
    --action-rows ACTION_ROWS.json --action-sha256 RETAINED_ACTION_DIGEST
    --reference ACCOUNT_SETTINGS_READBACK.private.json
```

Run the command as one line. It checks all 24 retained campaign identities and configured states, the five exclusive nonremoved parent-budget attachments and their exact AED amounts, and the account-owned Secondary website action with one conversion per click and AED0 fallback. The returned assignments can support the separate authenticated budget evidence review. Authentication, observation time, hosted tags and consent, Ads diagnostics, provider receipt and deduplication, actual delivery and launch acceptance require their own evidence. The included test rows are synthetic.

In the [URL options v2 review](check_offplan_url_options.py), bind the keyword review to the account, selected scope and campaign for each group. Capture the all-status view with no extra filters. Each nonremoved criterion must match its reviewed ID, exact text, Exact or Phrase match type and Enabled or Paused state. The review requires at least one criterion for each group. The current launch review and archived paid reconciliation require v2 with account auto-tagging enabled, consistent with the provider configuration. Historical v1 URL audits retain their original scope.

The current `bsre.offplan.hosted-cutover-evidence.v3` projection covers the initial `0.2.12` to `0.2.29` installation. Before replacing the plugin, acquire a fresh authenticated Hostinger File Manager export of only `public_html/wp-content/plugins/bsre-enquiries` and verify the active version in WordPress. Run the [existing installed-file comparison](measurement-release/README.md#installed-hostinger-plugin-comparison) against the retained `0.2.12` ZIP. Retain the authentication and acquisition evidence, raw export and exact comparison output privately.

In `hosted_cutover.installed_preimage`, include `site_origin`, `plugin_path`, `active_version`, the raw ZIP's `export_sha256` and the comparison output as `matching_receipt`. Use provenance `AUTHENTICATED_SITE_SCOPED_FILE_MANAGER_SELECTED_FOLDER_DOWNLOAD_ZIP`. Set `source_evidence_sha256` to the reviewed authentication and acquisition evidence, and `observed_at_utc` to the completed export time in UTC seconds. Round fractional completion up to the next second. The completion must fall inside the reviewed action window and precede the actual `cutover_at_utc`. The offline output matches all 30 predecessor files. The independently reviewed acquisition provides the origin evidence.

The separate `rollback` entry records the exact `0.2.30` scoped recovery archive and its route scope. Perform any recovery and its action-time readbacks under the incident procedure below.

For hosted delivery, reconcile one existing genuine receipt accepted on a selected published route after the candidate cutover. The cutover projection pins the separate `candidate_delivery.json` as `candidate_delivery_sha256`. Configuration diagnostics can help inspect an installation while the genuine receipt is pending.

When that delivery document is absent, the checker can report `measurement_diagnostics` separately. Keep the same pinned hosted route, cutover, disclosure, consent, provider configuration and read-only action evidence for the chosen profile. The cutover field `candidate_delivery_sha256` can be null for this diagnostic. Reported transport verifies the reviewed scripts and configuration without submitting another enquiry. The release gate still needs the genuine delivery receipt. Paid attribution is assessed separately. [Google tag verification](https://support.google.com/google-ads/answer/15756111?hl=en) · [Conversion action status](https://support.google.com/google-ads/troubleshooter/13455130?hl=en-GB)

Use `bsre.offplan.candidate-delivery-evidence.v2` for the 0.2.31 phone-pattern profile. R7 retains `bsre.offplan.candidate-delivery-evidence.v1`. Both include `scope_sha256`, `hosted_route_receipt_sha256`, mode `EXISTING_GENUINE_RECEIPT`, equal `destination_before_sha256` and `destination_after_sha256`, and zero `additional_submissions` and `additional_conversions`. Use `AUTHENTICATED_CANDIDATE_DELIVERY_READBACK` as its provenance. Each observation includes `observed_at_utc` and `source_evidence_sha256`.

The `receipt` observation uses `VERIFIED_SIGNED_INTAKE_RECEIPT` and records `accepted_at_utc`, `route_path`, `page_id`, `archive_sha256`, `record_kind` of `GENUINE_ENQUIRY`, and `replayed` as false. Include `lead_id_sha256` and `transaction_id_sha256`, using the original case-sensitive lead and event IDs. Acceptance must follow the cutover and precede the delivery readback. The approved TEST transaction is excluded by its event fingerprint.

Under `destinations`, project the authenticated results for `private_lead_sheet` with provenance `AUTHENTICATED_PRIVATE_LEAD_SHEET_READBACK` and `marketing_inbox` with provenance `AUTHENTICATED_MARKETING_INBOX_READBACK`. Each `matches` list records all exact matches found after acceptance. The checker requires exactly one record at each destination, with matching `lead_id_sha256` and a `target_record_sha256` for the row or message. V2 also requires the destination's own `transaction_id_sha256` to match the same signed receipt. Compute it from the original case-sensitive event ID read at that destination. Retain the raw receipt, row and message privately.

The current hosted privacy gate requires two independently pinned inputs. The reviewer prepares `approved_privacy.json` before reconciling the capture. Its schema is `bsre.offplan.approved-privacy-review.v1`, with `site_origin`, `scope_sha256`, `forward_archive_sha256` and `routes` covering every reconciled public route. Each entry records its landing `page_id` and `locale`, exact `privacy_url`, approved `fragment_locale` and `fragment_sha256`. Compute the fragment hash from the exact approved UTF-8 HTML element, starting at the opening `<section` and ending at the closing `</section>`. The subsequent file newline is outside the element. Use the actual language and destination reviewed for the route. Routes may use the same approved notice.

The per-route approval records a `preference_validity_days` value of 180. It attests that the exact copy discloses separate optional choices, denial of personalization, choice-record retention and closed-enquiry retention with `separate_optional_choices_disclosed`, `personalization_denial_disclosed`, `choice_retention_disclosed` and `closed_enquiry_retention_disclosed` set to true after review.

The `bsre.offplan.published-privacy-evidence.v2` observation binds `approved_privacy_sha256` and `hosted_route_receipt_sha256` to the manifest pins and includes the same site, scope and archive fields. Record the observation with provenance `AUTHENTICATED_WORDPRESS_AND_PUBLIC_DISCLOSURE_READBACK`, `observed_at_utc` and `source_evidence_sha256`. Save direct public GETs with the [anonymous capture policy](check_hosted_native_routes.py). Include that `view`, then put each complete response in `form_responses` keyed by route path or `notice_responses` keyed by the approved absolute notice URL. Each response has `final_url`, `http_status`, `redirect_count` and the exact UTF-8 `body_html` retained from the GET. Keep the raw responses private and within the 2,000,000-byte per-document limit.

The verifier reads the enabled form's notice anchor and compares the first-layer notice section and its Google data-use link with the independently approved fragment. A review draft's whole-file hash grants no approval. The hosted browser evidence establishes computed visibility and the behavior of the rendered consent controls. The earlier v1 privacy records retain their historical scope.

For public discovery, retain the actual direct, navigation, site-search, page XML and RSS observations and check a visible ordinary control in each active representation. Include all relevant templates, search queries and declared or paginated sitemap pages. Verify the optional HTML sitemap, directory, related-content and public REST-search surfaces in the same inventory. An absent optional surface uses a pinned inventory observation. The [discovery projection](release_review_discovery.py) binds each exact route and evidence hash after the hosted route capture. It accepts measured outcomes from the site's approved configuration and records no publication authority.

For `hosted_measurement_checks` v2, verify the granted Ads runtime on every selected published route after that route's provider configuration and the disclosure readback. Use a clean ordinary browser, bypass cache, disable request overrides and choose Advertising Measurement with Analytics and personalization denied. Read the exact frame CSP and `allow-scripts` sandbox. Observe the runtime ready state and successful network responses for the reviewed GTM bootstrap and Ads tag in that frame. Verify their exact tag IDs against the bound provider configuration in the private capture.

Keep a distinct SHA-256-pinned network capture for each route. Under `granted_ads_transport`, record the exact landing URL, native page ID and provider configuration pin. Project only `https://www.googletagmanager.com`, the script paths `/gtm.js` and `/gtag/js`, response status and network source. The transport requires zero provider CSP violations, failed requests, conversion commands and conversion requests. Submit no form and keep query strings, cookie values, click IDs and other private data outside the projection. A blocked SDK dependency requires diagnostic review before any change to the frame policy. [Google Ads CSP requirements](https://developers.google.com/tag-platform/security/guides/csp#google_ads)

Business review manifests pin the original sanitized `<locale>_granted_ads_har.har` and `<locale>_granted_ads_har_review.json` for each selected measurement-enabled route. Use `uae` for the original UAE route and a lowercase locale with underscores for other routes, such as `en_in`, `en_de` or `de_de`. In the manifest keys omit the file extensions. The transport's `source_evidence_sha256` must equal the raw HAR digest. The checker replays the same capture for prelaunch, the no-conversion diagnostic and the frozen prelaunch evidence used to review a later paid receipt. The original grant must occur after the reviewed disclosure and provider configuration. Keep originals outside Git and retain the separate browser observations for consent, overrides and event counters.

The [offline HAR inspector](inspect_granted_ads_har.py) extracts these network fields for canonical UAE and India English. It also supports Germany, France and Taiwan English under the exact 0.2.31 phone-pattern profile. In an authorized browser capture, start a fresh unfiltered Network log before navigation, select Disable cache and Preserve log, and export a sanitized HAR after the checks. Keep the original private because URLs and bodies may still be present. The inspector verifies the exact public page and Ads frame request, both reviewed tag IDs, request order and successful uncached network responses. It rejects visible enquiry submissions and known conversion request paths. [Chrome Network export](https://developer.chrome.com/docs/devtools/network/reference/#save-all-network-requests-to-a-har-file)

```sh
python -B tools/offplan-lead-first/inspect_granted_ads_har.py PRIVATE.har HAR_SHA256 REVIEW.json REVIEW_SHA256
```

For UAE or India, the private descriptor uses schema `bsre.offplan.granted-ads-har-review.v1`, `scope` of `business` or `fixture`, the exact `landing_url`, `page_id`, `configuration_sha256`, `gtm_public_id`, `ads_tag_id`, and `grant_observed_at_utc` and `observed_at_utc` as exact UTC seconds.

For Germany, France or Taiwan English, use `bsre.offplan.granted-ads-har-review.v2` with those fields plus `profile` set to `phone-pattern` and `configuration_receipt_sha256`. Add `--provider-configuration REGION.json --provider-configuration-receipt REGION_RECEIPT.json`. Both private inputs must match the descriptor pins. Use the standalone provider review for the same native page, forward archive, country policy and published GTM setup. The v2 inspector checks the exact reviewed GTM and Ads tag identities and rejects crossed country traces.

Attach the projected `network_fields` only after independent review of the complete browser record. Verify frame association, consent, cache and override settings, executing runtime, console and all provider requests separately. HAR output alone cannot establish those observations or conversion absence. Record the private evidence digest for the combined observation.

Capture the action health evidence from the Real Estate account’s Goals, Conversions, Summary view and the exact action’s detail pane after the current configuration and hosted browser review. Store the original capture privately and include its SHA-256 in the [normalized health projection](release_review_provider_health.py). An action awaiting its first conversions can pass the health check once the setup diagnostics are clear. Reading the status and details sends no conversion. The paid-outcome check still uses a genuine receipt after launch. [Google Ads status definitions](https://support.google.com/google-ads/troubleshooter/13455130?hl=en)

After launch, `ads_serving` and `ads_serving_destinations` link the serving readbacks to the frozen paused scope. The UAE paid proof uses `provider_paid_receipt` and `provider_paid_evidence`. India English uses `india_provider_paid_receipt` and `india_provider_paid_evidence`, reported under `india_english_postlaunch`. The checker rechecks the frozen evidence as of the launch window, which allows later reconciliation without counting archived readbacks as current readiness. The paid proof requires a genuine, deduplicated receipt for an exact reviewed ad. See the [provider review](measurement-release/README.md#india-english-provider-evidence-review). Genuine paid attribution is a postlaunch check.

The combined postlaunch checker revalidates the pinned click, signed receipt and provider projections with the same checks as the standalone provider review. It binds matching click and transaction digests to the exact Ads account, native action and verified live GTM version. The projection requires one attributed conversion, zero duplicates and observations in the correct order. Supply the native GTM publication captures for any business-scope postlaunch review. Matching projections report `AWAITING_ORIGINAL_PROVIDER_ATTRIBUTION` until an independently verifiable original provider receipt source is available. Google Ads standard reports omit transaction IDs. Browser transport and offline ingestion receipts establish different events. [Google Ads transaction IDs](https://support.google.com/google-ads/answer/6386790) · [Data Manager diagnostics](https://developers.google.com/data-manager/api/devguides/diagnostics)

The report may return `MATCHED_RELEASE_EVIDENCE_FOR_REVIEW`, `HOLD` or `SYNTHETIC_FIXTURE_ONLY`. All prelaunch sections must match for a business evidence result. The report is read-only, and publication, tracking, Ads changes, activation and expenditure each use their separate approval and execution record.

### Stop faulty measurement and verify recovery

1. Pause the affected approved off-plan campaigns in account `573-038-4686` first. Read back the campaign and child scope. Preserve the other paused or removed campaigns and the approved budget pools.
2. In the native WordPress **Tools → BSRE Enquiries → Enquiry measurement release controls**, turn off the advertising destination for an Ads-only fault, or the master control for an incident affecting both destinations. Read back the saved controls and the new configuration version. Ads-only shutdown keeps Analytics available on fresh eligible requests when Analytics remains selected. A settings change retires old leases for both purposes, and active frames stop when their next lease check is denied. Verify the deployed behavior without submitting a test conversion.
3. Use the pinned `0.2.30` archive for the route-preserving recovery of the Germany, France and Taiwan English aliases. The recovery package retains canonical UAE measurement when its controls stay enabled. Use step 2 for a canonical measurement stop. Preserve accepted records, outbox evidence and the existing intake destinations.
4. After an approved package replacement, read back effective runtime and asset versions across the serving workers and public routes. Compare the exact installed members and CDN responses. In a two-worker local FastCGI test with timestamp validation deliberately disabled, both workers kept executing the previous entrypoint after replacement. Resetting one worker left the other stale until its own reset. The result identifies a cache verification step. The hosted PHP settings and cache propagation require action-time readbacks.

The exact `0.2.29` and `0.2.30` runtime and settings modules passed 24 local checks with synthetic WordPress boundaries. Advertising-off denied new Ads frames and old Ads leases. Master-off denied optional measurement for both purposes. Re-enabling created a new configuration version with the previous leases still denied. The frame runtime checks exercised the actual PHP handlers. The installed admin workflow, hosted worker and browser behavior still need their deployed readbacks.

## Expanded market localization — 25 November 2026

The [shared service review](service-localization/README.md) adds resale, rental, seller, landlord and hub drafts on the same enquiry design. It includes mandatory English keyword coverage and selected regional languages for every market and service. Only off-plan is in launch scope.

The [35-market package](global-localization/README.md) adds English defaults and local-language reviews without revising the dated five-market campaign records below. Generate the preview index and review CSVs using that package.


Owner scope: [issue 14](https://github.com/azrsk11-maker/BSRS_G-Ad_Codex-/issues/14), 21 November 2026, extended by the owner on24November to include India. Target 345 new enquiries/day; **AED2,500 aggregate average/day before VAT** across UAE, Germany, France, India and Taiwan. No lead-volume or cost forecast is invented. Russia geography is excluded under current Google restrictions.

The operator's initial test allocation was applied once on24November: UAE1,000 / Germany350 / France300 / India500 / Taiwan350. It is not observed market economics. Current four-country readback verifies Maximize Clicks/CPC20 and Presence saved/reopened, Search Partners/Display/AI Max OFF; the UAE CPC20 baseline is earlier evidence. Daily10:00-19:00 Dubai schedule readback remains pending. No budget may be multiplied by country or increased to meet the target without further authorization.

## Current live-readiness boundary - 24 November 2026, 10:58 UTC

[The sanitized readiness summary](LIVE_READINESS_2026-11-24.json) records verified dashboard access and nine editor hashes/sizes matching historical0.2.12 members. Editor text is not fresh raw-host/opcache/served-asset proof. The installed lead client already has approved8663contact and no old5677matcher; no rewrite is indicated. All optional measurement controls are OFF. GTM published version1 is "Empty Container" with0tags/0triggers/5built-in variables; two changes remain unpublished.

The private bounded queue candidate has five existing and four additional focused Source/VM test passes and is NOT installed. Cache-version delta, fresh served-asset identity, reviewed GTM publication/activation and current native acceptance remain required. Four country copy blocks and three form-locale candidates remain uninstalled. A fixed presentation-only locale query on the existing `/enquire/off-plan/` route is a protocol-preserving proposal, not implementation. India remains English; human/source review, Taiwan country applicability, staff-language coverage and genuine intake/consent/delivery/dedup gates remain held. No website/tracking deployment, activation or new native proof follows from this documentation update.

The later post-safeguard full account readback again verified all24unique IDs:21Paused/3Removed/0Enabled and five off-plan pools totalingAED2,500. Native action7873290954 is Secondary/CountOne/AED0fallback; its exact event-snippet destination matches WordPress, but Google reports that it has never received data. No synthetic conversion was sent. The published privacy notice still lacks the approved choice-retention detail and the required Google data-use disclosure link. Direct served-script navigation was blocked by the client; no bypass or fresh served-byte acceptance is claimed. The required local full foundation run reached its600-second bound without a complete report; no unchanged retry was made. The separate scopedCI and existing runtime receipts retain their exact scopes.

Two review-only tools are now executable: [measurement patch/rollback guards](measurement-release/README.md) cover the complete30-member snapshot while proposing only the queue and cache-version changes; [installed-preimage locale derivation](installed-localization/README.md) preserves8663 and exact text inverses for all9translated artifacts. Their10and21focused tests pass after Source integration. They expose no installer and do not implement the native PHP locale hooks. The [English privacy addendum](privacy-addendum/README.md) is an unpublished review draft. ScopedCI now targets74tests; no live/native acceptance is inferred.

## Implemented locally

- `copy.json`: customer-facing German, French, India English and Taiwan Traditional Chinese pages and RSAs. No inventory, pricing, returns or licensing approval is fabricated.
- `keywords.json`:62 authored country-language phrases /124 exact-or-phrase placements. They are neither observed search queries nor admissions to the full14,000-term master. Three narrow Taiwan negative proposals remain unapplied.
- `launch.json`: off-plan-only campaign review contract. Reuse the dated UAE campaign24372566774, only off-plan group204397706154/ad828621612892. Keep resale group204397706314, Owners/Tenants/Brand and all legacy campaigns paused. Actual campaign IDs/budgets are in `native-paused/APPLIED.json`; `launch.json` remains the inert planning contract. Current target readback covers India/France/Germany countries and Taiwan Region. Child entity, language and CMS/URL bindings remain incomplete.
- `compile.py`: deterministic, network-free compiler. It produces four native WordPress Custom HTML blocks, native page field proposals, review CSVs and an inert activation review. It cannot create a page, enable an ad, import conversions or write a Sheet/mailbox.
- `generated/MANIFEST.json`: input and output byte hashes; it excludes its own hash to avoid a cycle.

```text
python -B -m unittest discover -s tools/offplan-lead-first -p test_compile.py -v
python -B tools/offplan-lead-first/compile.py --write
python -B tools/offplan-lead-first/compile.py --verify
```

On Windows use the interpreter specified by the workspace AGENTS.md. Checks cover budget/identity/scope, Unicode double-width RSA limits, escaping, draft/readiness distinctions, duplicate/admission/metric rejection and deterministic output. They do not establish live WordPress or Google acceptance.

## Native WordPress handover

Create native **draft pages in the existing site**, using the proposed title/slug and each `.html` file as a Custom HTML block. No separate site, theme replacement, synthetic writer or new importer plugin is required by these artifacts. Proposed paths are not observed live URLs; inspect occupied paths before creation and retain the actual CMS IDs. The original360-slot register is unchanged; no false canonical ownership is assigned.

**The landing copy is localized; the enquiry form is not yet localized.** Each page explicitly says the next step opens the existing English off-plan form. Mandarin handling was owner-confirmed. German/French staff-language coverage was not independently established; no fluent-staff promise is made. The generated blocks add no form, script, tag or measurement storage. Separate UI-label drafts have not been installed.

Before publication/serving, verify native document language, hreflang/canonical/noindex settings, the actual enquiry journey and consent/privacy, factual claims, country applicability and platform approval. EEA measurement must respect applicable consent; enhanced matching, personalization and qualified imports remain outside this launch. Taiwan overseas-property requirements and applicability need qualified review; translation is not legal clearance. References are in `policy_sources.json`.

## Live action remains separate

The owner authorized off-plan launch within the current scope. This compiler itself creates no actual campaigns or pages. The earlier20-row account baseline and21November browser-access blocker are historical; [the applied receipt](native-paused/APPLIED.json) records24campaigns/21Paused/3Removed/0Enabled and five pools totalingAED2,500. Authenticated dashboard/editor access is now verified; [the current summary](LIVE_READINESS_2026-11-24.json) records four new country safeguards saved/reopened. Neither configuration readiness nor editor hashes prove genuine delivery, served bytes or provider acceptance. Retain resale/other/legacy pauses, finish native page/locale/privacy and campaign bindings, and perform final full-account readback before enabling. Do not replay the applied Add batch, old leads or synthetic production conversions, share the original workbook or introduce CRM synchronization.

The earlier six-verified/94-incomplete roadmap is preserved. The full libraries, qualification intelligence and broader content architecture move behind this focused lead-first work; they are not marked complete or deleted. GitHub review/protection and separate production-change controls remain effective.

## Offline form-localization tooling and verified market references

[The form text compiler](form-localization/README.md) adds85 German/French/Traditional-Chinese strings per locale, guarded form-only previews, string-only client variants and inert PHP-template metadata. Its21 focused tests and34 independent offline probes passed. [Review evidence and scope](form-localization/REVIEW.json) retain the exact reviewed hashes and three resolved findings. It changes no pinned fixture, installed runtime, producer, destination or consent state. Outputs are generated outside the checkout and remain uninstalled; labels are not a fully localized production journey. Source route/asset resolution, privacy documents, approved contact binding, language review and live acceptance remain required. The scoped CI explicitly checks this tooling and its fixture inputs; no native runtime suite is claimed as rerun.

[The targeting reference](country-target-reference.json) records the five exact top-level entries in [Google's official geo-target catalog](https://developers.google.com/google-ads/api/data/geotargets), dated6October2026, captured21November and extended by a cached India-entry extraction24November: UAE2784, Germany2276, France2250, India2356, Taiwan2158. Taiwan is catalog type Region with no parent; the child Province9075967 is not the requested whole-market target. These global reference IDs alone do not establish account targeting or country/legal eligibility. The24November authenticated readback now verifies India/France/Germany country targets and the intended Taiwan Region on the actual paused shells; language, child entity and CMS/URL bindings remain incomplete. `launch.json` remains an inert planning artifact.

## Historical India preparation - 24 November 2026, before apply

The owner explicitly added India within the sameAED2,500aggregate average/day. India preparation uses English(en-IN,Google language1000), matching the existing English enquiry workflow; no Hindi or other Indian-language coverage is inferred. The operator proposed UAE1,000/DE350/FR300/IN500/TW350 for initial testing; that allocation was subsequently applied once as recorded below. It is not a country split supplied by the owner or a performance forecast. The compiler itself never changes live budgets.

### Media spend planning

The five budgets in the launch plan match the 24 November paused-account readback. For ordinary Search campaigns, Google uses up to twice the highest average daily budget set that day and a standard monthly limit of 30.4 times the average daily budget. This table assumes the five budgets stay constant for a full calendar month. All amounts are AED before VAT. [Saved budget readback](native-paused/APPLIED.json) · [Google Ads spending limits](https://support.google.com/google-ads/answer/10486637?hl=en)

| Market | Average daily budget | Ordinary daily billed limit | Standard full-month billed limit |
| --- | ---: | ---: | ---: |
| UAE | 1,000 | 2,000 | 30,400 |
| Germany | 350 | 700 | 10,640 |
| France | 300 | 600 | 9,120 |
| India | 500 | 1,000 | 15,200 |
| Taiwan | 350 | 700 | 10,640 |
| **Five-campaign total** | **2,500** | **5,000** | **76,000** |

Meeting the target of 345 enquiries per day at the full average allocation would require about AED7.25 per enquiry before VAT. The projection does not supply a realised cost per lead or an account invoice amount. For the actual release month, use the current budget report, billable month-to-date spend and budget-change history. Include existing account exposure and taxes separately. Staffed hours can influence when ads run, while Google still uses calendar days for its monthly budget pacing. [Google Ads budget changes](https://support.google.com/google-ads/answer/10487143?hl=en)

The package now contains4country-page drafts,62authored phrases/124exact-or-phrase placements and76RSA assets. All forms remain the existing English funnel until separate native integration. The three non-English form-language candidates retain their original offline-only scope. India reference2356 was extracted from the same pinned official catalog, with no new download or account/policy acceptance. The later paused construction is recorded below; actual launch still needs the remaining live settings, intake/privacy/country/platform gates.

[The provider-native paused campaign batch](native-paused/README.md) is a distinct reviewed artifact. Its pre-apply Google preview accepted5changes/0errors; the batch was subsequently applied once and all five remainPaused at totalAED2,500average/day. It is not the review-only keyword/RSA CSV format, a replay, an activation or native runtime acceptance.

[The five-market review receipt](INDIA_REVIEW.json) records42preservation checks,17independent CSV checks and9native follow-up checks. Source22unit tests passed; new country-language guards were rechecked separately. These engineering results preserve all live/human/country acceptance boundaries.

## Live paused construction —24November2026

After scoped CI at16daa4dc passed43tests and nativePreview accepted5/5changes, the reviewed batch was applied once. [Live readback](native-paused/APPLIED.json) now binds UAE24372566774/AED1000,DE24546407422/AED350,FR24546407401/AED300,IN24540258368/AED500,TW24546407404/AED350. All five remainPaused; the account has21Paused/3Removed/0Enabled. This created four empty campaign shells and changed the UAE paused budget; the later four-country CPC20/Presence/network/AI Max readback is recorded in `LIVE_READINESS_2026-11-24.json`. Languages, schedules, positive adjustments, child entities, actual destinations, inherited assets and exclusions remain unfinished. No site/tracking change or activation occurred. Never replay the Add batch. The compiler retains inert proposed IDs separately; APPLIED.json is the actual dated identity map.

## Planner provenance and localized exclusion review

Use the existing native Planner export parser for private UTF-16 exports. Bind the selected market, language and search network to separate observed acquisition evidence. Join supplied seeds to their exact held placements. Historical estimates retain their original scope and empty cells. The German capture supplied four seed rows for eight held placements and zero related ideas. Live bids, admission and deployment have separate evidence and approval requirements. [Google Keyword Planner metrics](https://support.google.com/google-ads/answer/3022575?hl=en)

Use `planner_historical_readback.py PLAN PLAN_SHA256 CAPTURE CAPTURE_SHA256` to reconcile one saved v26 REST response with the prepared historical packet. Keep both JSON files and the output private. The capture records `schema` (`bsre.private.offplan-historical-metrics-capture.v1`), `source` (`AUTHENTICATED_GOOGLE_ADS_V26_HISTORICAL_METRICS`), `plan_sha256`, `locale`, `observed_at_utc` (`YYYY-MM-DDTHH:MM:SSZ`), `request` (`method`, `url` and exact JSON `body`), `http_status`, `response` and `changes_made` (`false`). Record the response body as received. Exclude credentials, headers and access tokens. Independently verify the capture's provider provenance before using the output as research evidence.

For the purchased-property variant review, use the pinned `bsre.private.offplan-purchase-variant-historical-requests.v1` packet and the same capture command. Each of the four English requests carries the same candidate terms plus known purchase terms from its own market for comparison. The report keeps one metric per provider group and marks whether each candidate shares a group with a reviewed term, returns without one, or is omitted. Returned null and explicit zero remain distinct. Treat a group returned without a reviewed term as evidence about that response only. The packet records no keyword admissions, uploads or launch authority. [Google's historical metrics and variant grouping](https://developers.google.com/google-ads/api/docs/keyword-planning/generate-historical-metrics)

The output links every requested literal and its two original placements to one result group or an explicit provider omission. Group metrics appear once, even when several seeds are covered. An absent value is `null`, an explicit zero stays zero, and omitted months are absent from the monthly list. Saved UAE criterion IDs remain strings and draft row numbers remain integers. Top-of-page bid ranges stay separate from CPC. The command uses local data and records zero provider calls, admissions or uploads. [Google Ads historical metrics](https://developers.google.com/google-ads/api/docs/keyword-planning/generate-historical-metrics) · [v26 result](https://developers.google.com/google-ads/api/reference/rpc/v26/GenerateKeywordHistoricalMetricsResult) · [Monthly volume](https://developers.google.com/google-ads/api/reference/rpc/v26/MonthlySearchVolume)

The opt-in reviewer reads two UTF-8 lines from stdin, with the exact negative literal first and the query second. In PowerShell, supply the two lines from an approved private file.

```powershell
Get-Content -LiteralPath $privatePair -Encoding utf8 | python -B tools/keyword-system/negative_review_match.py PHRASE
```

The reviewer preserves word-internal marks and reports a hold for ambiguous unsegmented Han text. The output contains a local verdict and explicit provider and deployment status fields. The frozen matcher and corpus keep their existing identity. Verify applicability and exact scope separately. The eight existing UAE Buyers proposals still require review because their saved campaign scope reaches the paused Resale Buyers child. [Google negative matching](https://support.google.com/google-ads/answer/2453972?hl=en) · [Google exclusion scope](https://support.google.com/google-ads/answer/6238816?hl=en)
## Read-only native draft inventory

The [WP-CLI collector](capture_native_draft_inventory.php) produces the normalized capture. Use an already authorized, read-only single-site WordPress environment with an approved bootstrap, WP-CLI 2.8 or later, InnoDB tables on MariaDB, and no external object cache. Review must-use plugins and drop-ins before invoking WP-CLI because standard skip flags still allow must-use plugins. The collector starts its own read-only snapshot after WordPress loads. Keep the JSON and hash private.

```sh
wp --path="$approved_wordpress" --skip-plugins --skip-themes --skip-packages \
  eval-file --use-include "$reviewed_capture_script" > "$private_capture"
```

The capture includes all native page statuses without a UI, REST, or `post_status=any` filter. It limits the fields and output size, verifies the selected site and transaction, and closes the snapshot before emitting a complete receipt. It includes only a password flag and excludes page bodies, titles and unrelated options. WordPress bootstrap, hosted rewrites and caches outside this scope require separate verification. [WP-CLI documentation](https://developer.wordpress.org/cli/commands/eval-file/) · [MariaDB snapshot documentation](https://mariadb.com/docs/server/ha-and-performance/standard-replication/enhancements-for-start-transaction-with-consistent-snapshot)

Run `check_native_draft_readback.py CAPTURE.json SHA256` on a private, hash-pinned normalized capture of the authenticated Real Estate WordPress page inventory. The capture must use schema `bsre.offplan.native-draft-readback.v1`, the exact `site_origin`, and `captured_at_utc` in `YYYY-MM-DD HH:MM:SS UTC` on the current Dubai date. The `view` matches the [complete all-status view fields](check_native_draft_readback.py) and includes the independently observed `row_count`. Include every native page across all statuses and parents, including trash, automatic drafts and custom statuses. Public HTTP responses leave draft occupancy unknown.

The `pages` array supplies each native page's integer `id` and `post_parent`, `post_name`, `post_status`, relative `page_uri` without enclosing slashes, `page_template` (empty for the default), `password_protected` and authenticated `public_permalink` (or null). The list fields `bsre_service_meta`, `bsre_parent_meta` and `prior_slugs` carry all relevant metadata values, including both `_wp_old_slug` and `_wp_desired_post_slug` for the last field. The `options` object contains the integer `bsre_parent_draft`, the extracted `bsre_draft_pages_offplan_id`, and both `bsre_offplan_country_page_ids_v1` and `bsre_offplan_regional_intake_page_ids_v1` maps. Represent missing alias options as empty objects after confirming their absence.

The verifier checks the eight exact new alias slugs, preserves the observed India draft `26865` and verifies the registered canonical page `26751` with its hub `26750`. Duplicate IDs, occupied destinations, protected-page differences and existing alias bindings return `HOLD`. The receipt records native page evidence only. Planning-slot ownership, rewrites outside the page inventory, draft approval and publication remain separate checks.

Keep a clean preflight capture and its SHA-256 before any separately authorized draft creation. Collect a second complete inventory after the approved drafts have been saved, later on the same Dubai date. Reconcile the captures locally and keep the receipt private because it contains the new CMS IDs.

```sh
python3 -B check_native_draft_batch.py BEFORE.json BEFORE_SHA256 AFTER.json AFTER_SHA256 > PRIVATE_RECEIPT.json
```

The default command checks all eight aliases and keeps the historical receipt format. For a separately reviewed selection of the planned aliases, add `--draft-scope SCOPE.json SCOPE_SHA256`. The private descriptor uses schema `bsre.offplan.native-draft-scope.v1`, the exact `site_origin` and unique approved paths in `draft_routes`. This scope applies to the initial batch from a clean alias inventory. Its v2 batch receipt pins the reviewed scope.

The batch checker preserves every preexisting row's captured fields and both empty alias maps. New records must match the planned root slugs for the selected batch and use draft status, the default template, no password and no public permalink, previous slugs or service or hub markers. Success exits `0`. A mismatch or missing evidence emits `HOLD` and exits `3`. Verify title and body hashes, editorial approval, CMS ownership and G055, hosted rewrites and publication authority separately. Both Python checkers read local captures only.

### Check selected root slugs before publication

With the same approved read-only bootstrap, run the collector's `publish-slugs` mode close to the planned write. Use a private JSON array of the reviewed batch receipt's selected `drafts` entries, each with only `path` and `cms_page_id`. Include the existing India binding `/off-plan-dubai-en-in/` → `26865` when reviewing India. Use the SHA-256 of that exact selection file.

```sh
wp --path="$approved_wordpress" --skip-plugins --skip-themes --skip-packages \
  eval-file --use-include "$reviewed_capture_script" publish-slugs "$private_selection" "$selection_sha256" > "$private_receipt"
```

A successful receipt pins the selection and confirms that each ID is the exact unprotected root draft and that no other root page or attachment occupies its slug at the database's own collation. All occupant statuses are included, including trash. A missing or changed draft, SQL failure or collision exits nonzero without a receipt. Review the selected IDs against the latest draft inventory before using the result. The snapshot does not exercise publish filters or hold the database state through a later write. Recheck the actual native permalink and anonymous hosted route after an authorized publication. [WordPress slug uniqueness](https://developer.wordpress.org/reference/functions/wp_unique_post_slug/)

## Hosted native route readback

After separately authorized publication, capture a fresh complete [native inventory](capture_native_draft_inventory.php). Keep the existing pinned draft batch result for any newly published mapped route. For a v2 batch, pass the same pinned `--draft-scope SCOPE.json SCOPE_SHA256` to the hosted checker. The canonical UAE route and the fixed India English ID are already identified by their own native bindings. Use a private reviewed route file with schema `bsre.offplan.hosted-route-review.v1`, `site_origin` set to `https://blackswanrealestate.ae`, the exact `forward_archive_sha256`, and a `public_routes` object mapping each reviewed route to its full first-party plugin script and stylesheet URLs with the reviewed version query. Include the canonical UAE route. Derive expected asset URLs from the exact approved rendering, separately from the hosted observation.

```text
python -B capture_hosted_native_routes.py REVIEW REVIEW_SHA256 WEB_CAPTURE
python -B check_hosted_native_routes.py INVENTORY INVENTORY_SHA256 WEB_CAPTURE WEB_SHA256 REVIEW REVIEW_SHA256 ARCHIVE ARCHIVE_SHA256 --draft-batch BATCH BATCH_SHA256
```

Omit `--draft-batch` before alias staging when the review selects only the existing native bindings. Capture public evidence after the authenticated inventory on the same Dubai date. The collector makes direct GETs to ten fixed public paths and fetches only matching reviewed first-party plugin assets, once per URL. It follows zero redirects, executes zero scripts and submits zero forms. It retains normalized observations and response hashes. A mismatch returns `HOLD` with exit `3`. An identity receipt confirms selected CMS IDs, same-origin intake endpoints, exact public canonicals, locale and matching served asset bytes. Held routes must remain non-interactive and unavailable. The receipt carries no authority for publication, tracking or campaign activation. Private captures and archives stay outside Git.

## Read-only Ads account settings verification

Use `check_ads_settings_readback.py CAPTURE.json SHA256` to compare a private, complete Ads Settings capture with the five prepared campaign IDs and their per-campaign allocations. For subsequent prelaunch readbacks, supply `--reference BASELINE.json --reference-sha256 SHA256` to detect identity and status drift across all 24 paused or removed campaigns. The checker records the displayed schedule and keeps readiness at `HOLD`. Effective inherited settings, reviewed assets and serving children require dedicated readbacks.

### Staffed schedule reconciliation

Run `check_staffed_schedules.py CAPTURE.json SHA256 --reference BASELINE.json --reference-sha256 SHA256` on an all-status Ads Settings capture. It verifies the same five paused IDs, all 24 account statuses and the approved AED2,500 aggregate average daily allocation. It reports the recorded all-day schedules and the shared reviewed week of 10:00–19:00 Dubai time, seven days per week with zero bid adjustments. The 27 November grid showed the reviewed hours for UAE and all-day for Germany, France, India and Taiwan.

Use `official_ads_schedule_inventory.py --request` to prepare the exact v26 advertiser time-zone and five-parent schedule Searches. These are read-only descriptors. For replay, save the same UTC, account and no-change envelope used in the automation review, with schema `bsre.offplan.ads-staffed-schedule-search.v1`, source `AUTHENTICATED_GOOGLE_ADS_STAFFED_SCHEDULE_SEARCH` and a `pages` object containing the `time_zone` and `schedule` Search page arrays. Pass `CAPTURE.json SHA256 --not-before "YYYY-MM-DD HH:MM:SS UTC"`. A missing enabled week, extra row, different time zone or unverified bid adjustment holds that schedule evidence. The check requires an explicit neutral `bidModifier` and leaves staffing capacity and release authority open. Reconcile with the native settings grid and complete parent roster. [Criterion fields](https://developers.google.com/google-ads/api/fields/v26/campaign_criterion) · [Interval semantics](https://developers.google.com/google-ads/api/reference/rpc/v26/AdScheduleInfo)

The independently reviewed manifest can pin those original Search pages as `ads_schedule_search.json` under `ads_schedule_search` alongside the native schedule and authority evidence. The current and frozen prelaunch reviews replay both Searches when supplied and require an exact provider week for each selected parent. A manifest with complete authenticated native Settings and weekly detail can omit the Search attachment. The Search observation must fall within the same Dubai-day verification window, and the authority observation must be at or after it.

Frozen business paid review also checks the attributed click against that pinned Dubai week. The daily opening boundary is included and the closing boundary is excluded. The enquiry receipt and provider attribution can be processed after the shift. This compares the click with the reviewed prelaunch schedule.

Capture the account time zone and exact weekly rows from the authenticated Ads account. Google's schedule uses the account time zone. Keep one private original readback with the observed zone and complete weekly view. In the normalized detail use `format` set to `OFFPLAN_AD_SCHEDULE_DETAIL_V1`, `account_id`, `account_time_zone`, the complete Settings digest as `settings_sha256`, the review-source digest as `original_source_sha256`, and the end of the readback as `captured_at_utc` in the same UTC format as the Settings grid. Set `readback_sources` to `{"time_zone":"Google Ads account settings","weekly_rows":"Google Ads Ad schedule, all days"}`. Each item in the `campaigns` array has its exact `campaign_id` and a `schedule` array of observed `day`, `start`, `end` and integer `bid_adjustment_percent` fields. Use full English weekday names and 24-hour account times. [Google Ads schedule reference](https://support.google.com/google-ads/answer/6372656)

Use `--detail DETAIL.json --detail-sha256 SHA256 --original-detail ORIGINAL --original-detail-sha256 SHA256 --not-before-utc "YYYY-MM-DD HH:MM:SS UTC"` to check the detailed readback. Use the independently recorded start of the current verification window. The original file is limited to 96 KiB. A match requires both readbacks inside that window, the observed Dubai account zone, an exact row for each day, zero adjustments and a consistent grid. The command keeps launch on hold and records the grid, detail, original and frozen baseline hashes. A scope-only activation receipt leaves the staffed weekly schedule unverified. Check exact per-campaign schedule parity independently for the selected campaigns before activation. After any separately approved paused change, repeat the readback before release.

For staged review, run the schedule and activation-scope checks with the same current Settings file and verification window. Match `capture_sha256` in the schedule receipt with `settings_capture_sha256` in the activation receipt. Require `EXACT_WEEK_MATCHED` for each selected parent. After any approved serving transition, use a fresh action-time readback.

Google Search now matches using ad and landing-page language together with user preferences. The activation review carries the existing copy locale without emitting campaign language criteria. Every market requires an exact reviewed English RSA, keyword set and native destination, plus the approved regional variants. The [localization catalogue](global-localization/README.md) defines those content variants. The earlier campaign-only CSV and its language cells are retained as dated evidence. [Google Ads language criteria](https://developers.google.com/google-ads/api/docs/targeting/criteria#language_targeting_criteria)

### Configured ad destination readback

Keep the reviewed [activation scope](native-paused/README.md#five-market-activation-scope-readback), its matched staged receipt, and the destination review and Ads capture private. Use the independently recorded `--not-before` time from the current staged verification window. Complete all selected group Ads views after the staged scope readbacks and within the same Dubai date. Record the exact bytes and SHA-256 of each input.

```sh
python3 -B check_offplan_ad_destinations.py CAPTURE.json CAPTURE_SHA256 \
  --review REVIEW.json --review-sha256 REVIEW_SHA256 \
  --scope SCOPE.json --scope-sha256 SCOPE_SHA256 \
  --staged STAGED.json --staged-sha256 STAGED_SHA256 \
  --not-before "YYYY-MM-DD HH:MM:SS UTC" > PRIVATE_RECEIPT.json
```

The review has `schema` set to `bsre.offplan.ad-destination-review.v1`, `account_id`, `scope_sha256` and an `ads` array. Each reviewed row names its `ad_id`, `country`, `campaign_id`, `ad_group_id`, `locale` and exact `final_url`. Cover every selected group and the reviewed English ad in every selected country. Use the canonical `/enquire/off-plan/` path for UAE English and the exact native `/off-plan-dubai-<lowercase-locale>/` paths for the other supported market/locale pairs on the Real Estate site.

The capture has `schema` set to `bsre.offplan.all-ad-destination-readback.v1`, `account_id`, `staged_sha256`, `changes_made` set to false and one item per selected group in `views`. Each view has `source` set to `AUTHENTICATED_GOOGLE_ADS_ADS_VIEW`, its observed `campaign_id` and `ad_group_id`, `ad_statuses` set to `["Enabled", "Paused", "Removed"]`, empty `other_filters`, `captured_at_utc`, independently observed `view_total` and all rows from all result pages in `ads`. Each row has `ad_id`, `campaign_id`, `ad_group_id`, `explicit_status`, `final_urls` and `final_mobile_urls`. Record the saved ad status separately from the inherited parent status. For a reviewed paused ad, record the literal desktop URL as a one-item array. Record the explicitly observed empty mobile field as `[]`, or its identical URL as a one-item array. Use null for uncollected URL fields of other paused or removed ads.

A staged match exits `0` and binds the four input hashes, account, verification-window start, latest view time and counts to the configured ad destinations. Incomplete views, changed URL literals, missing reviewed ads or any enabled ad in the selected groups emit `HOLD` and exit `1`. Hosted redirects and delivery, inherited assets and URL overrides, hosted measurement, and launch authority retain their own open gates.

For a separately authorized transition, the destination review must list the exact ad IDs approved for the transition. Leave unselected ad variants out of the review and keep them paused. Keep the complete staged capture and its receipt. Once the corresponding fresh parent and group activation-scope receipt matches, capture all ad statuses for every selected group again. Use the same independent action-window start as the parent and group check. Add `stage`, `activation_sha256` and `staged_ad_receipt_sha256` to the current ad capture and retain the original `staged_sha256`.

Pass the current ad capture in the positional arguments and add the following options to the same command. Use `rollback` after the pause in place of `serving`.

```sh
--stage serving --activation CURRENT_SCOPE_RECEIPT.json --activation-sha256 CURRENT_SCOPE_SHA256 \
--staged-ad-capture STAGED_ADS.json --staged-ad-capture-sha256 STAGED_ADS_SHA256 \
--staged-ad-receipt STAGED_ADS_RECEIPT.json --staged-ad-receipt-sha256 STAGED_ADS_RECEIPT_SHA256
```

The current ad views must follow the matching activation-scope observation. Keep the exact same roster and normalized URL fields, including explicitly uncollected nulls on untouched rows. Serving requires the reviewed ads alone to be explicitly enabled. Rollback requires the original ad statuses restored. The checker records configured states and leaves actual serving, landing-page delivery and approval open.

### Validate paused Search ad groups

For the first paid profile, run `project_first_paid_group_scope.py --csv <held-seven-group.csv> --scope <held-seven-group.json> --out <new-private-directory>`. It checks both original file digests and retains the five reviewed group identities for `de-DE`, `en-DE`, `en-FR`, `en-IN` and `en-TW`. The original packet retains `fr-FR` and `zh-Hant-TW` for later scope decisions. Pass the projected CSV, scope and their manifest digests to the existing group validator and saved-ID checker. Both profiles use the same four-parent all-status read. Keep generated packets and provider receipts private.

The group projector, saved purchase handoff and RSA review use the same paid locale list in this checkout. Rebuild the packet here from the retained originals before preparing the keyword and ad reviews. A changed packet digest requires matching reviewed source before either consumer can use it.

Use `build_paused_group_validation.py` with the exact `--csv FILE SHA256`, `--scope FILE SHA256`, `--campaign-roster FILE SHA256`, `--before FILE SHA256` and `--not-before "YYYY-MM-DD HH:MM:SS UTC"`. It replays the complete current all-status Search baseline in the existing group checker and holds if a chosen parent already has any groups. The baseline must be the original Search capture. Use the current roster and preserve the protected UAE parent.

The output describes a held request with validation enabled, partial failure disabled and only paused Standard Search group creates. With separately authorized provider access, retain the exact original validation request and response, account, UTC start and completion, HTTP status and false change flag under the emitted capture schema and source. Run again with `--validation FILE SHA256` to match a successful response with no mutation results or errors. The tool performs no connected request. Review the operator's approval, provider Preview and post-creation saved IDs separately. [Google Ads validation-only behavior](https://developers.google.com/google-ads/api/docs/concepts/api-structure#mutate_validation)

For the exact [first paid group packet](https://github.com/azrsk11-maker/BSRS_G-Ad_Codex-/pull/354), `project_saved_purchase_groups.py` accepts the pinned original Settings roster, Search before capture, group validate-only response and Search after capture from the same action window. It writes held keyword inputs only after the original chain agrees. Use the saved English scope and the three complete market snapshots with the existing positive-keyword inventory and validation commands. Germany's snapshot retains the German sibling. Keep the original provider captures, authorization and any Apply receipt with the private manifest. If the keyword action window moves to another Dubai day, reuse the saved ID verification and collect fresh group snapshots for the keyword checks.

To reconcile the actual five-group Apply, add `--group-apply ORIGINAL_CAPTURE SHA256 --apply-approval OWNER_APPROVAL SHA256`. The second pin identifies the separate approval for the exact request and its execution window. The checker compares the Apply request with the validated request, verifies the response returned all five group IDs from the original after Search and records the linked evidence in the v2 handoff. A v1 handoff provides held keyword inputs based on Search and validation alone. The verifier runs offline and records its evidence match independently of permission to change Ads. [Google Ads mutate request](https://developers.google.com/google-ads/api/reference/rpc/v26/MutateAdGroupsRequest) · [Google Ads mutate response](https://developers.google.com/google-ads/api/reference/rpc/v26/MutateAdGroupsResponse)

### Review RSA copy for the first paid locales

Run `project_first_paid_rsa_copy.py` with the pinned five-group scope, original held ledger and isolated paid-route receipt. The output lists the options without choosing copy. Supply `--choices` with one exact held variant per locale to produce a private held review for rehearsal. The chosen text and pin values come from the original ledger. A supplied choice records rehearsal scope. Record copy approval and hosted destination verification separately.

The five-locale ad batch requires the complete saved five-group scope and DE, FR, IN and TW native group readbacks. Use `check_paused_rsa_inventory.py` to prepare the original all-status Search. Give the original empty capture and its SHA-256 to `build_paused_rsa_validation.py --before FILE SHA256`. Pass a later original validate-only response to `--validation FILE SHA256` to match it against the exact prepared request. Keep copy, provider captures and prepared request bodies private.

### Paused purchase keyword Search readback

Use `check_paused_keyword_inventory.py` for the 18 reviewed English Exact and Phrase additions under the three saved Germany, France and India groups. Supply the frozen group `--scope FILE SHA256`, the held `--purchase-review FILE SHA256`, a native `--children MARKET FILE SHA256` for each of those three parents, and `--not-before "YYYY-MM-DD HH:MM:SS UTC"`. The current group proposal has no saved criteria or group IDs.

Use `--request` to produce one grouped v26 Search descriptor offline. With a separately authorized read-only client, keep all original result pages privately. Put each phase in the emitted capture schema and source, along with the account ID, false `changes_made`, UTC start and completion, and ordered `pages` containing exact request, HTTP status and response. Save the original returned field mask and totals. [Google Search pagination](https://developers.google.com/google-ads/api/docs/reporting/paging) · [Criterion field reference](https://developers.google.com/google-ads/api/fields/v26/ad_group_criterion)

Replay `--before FILE SHA256` to verify a complete all-status empty positive-keyword baseline for the three groups. After a separately authorized addition, include `--after FILE SHA256 --after-not-before "YYYY-MM-DD HH:MM:SS UTC"`. The after window must begin after the baseline ends. The checker requires all 18 paused positives and their unique group-and-criterion resource names, exact literals and match types, paused parents and groups, and empty criterion-level URL overrides. A nonempty baseline holds these first additions. Separate effective URL and negative checks, approvals and live activation retain their existing evidence requirements.

Use `build_paused_keyword_validation.py` with the same scope, purchase review, children, action window and original `--before FILE SHA256` to prepare the held v26 validation request. It uses the exact 18 paused positive placements and includes neither bidding nor URL settings. With separately authorized provider access, retain the original response as described for group validation and replay it using `--validation FILE SHA256`. A matching response has no saved criteria and leaves provider Preview and Apply authority open. [Google Ads keyword validation request](https://developers.google.com/google-ads/api/reference/rpc/v26/MutateAdGroupCriteriaRequest)

### Static Search URL options

Google can use a positive keyword's final URL ahead of the ad URL and resolve a tracking template or suffix from a different level. Capture the exact account, selected campaigns and groups, reviewed RSAs and every positive keyword in those groups before release. Keep the original authenticated readback private. For API captures, retain the selected fields, returned field mask, IDs and independently reconciled totals across every result page. Normalize a field to empty only when the source confirms that its value was read. [Serving URL rules](https://developers.google.com/google-ads/api/docs/ads/upgraded-urls/serving-url-rules) · [Supported fields](https://developers.google.com/google-ads/api/docs/ads/upgraded-urls/supported-entities)

```sh
python3 -B check_offplan_url_options.py CAPTURE.json CAPTURE_SHA256 \
  --configured DESTINATION_RECEIPT.json --configured-sha256 RECEIPT_SHA256 \
  --review DESTINATION_REVIEW.json --review-sha256 REVIEW_SHA256 \
  --scope ACTIVATION_SCOPE.json --scope-sha256 SCOPE_SHA256 \
  --not-before "YYYY-MM-DD HH:MM:SS UTC"
```

Use [the v1 capture fields](check_offplan_url_options.py) and the same action-time window as the paused destination check. Start the URL-option readback after the staged destinations have been observed. Use the staged destination receipt with the current window and timestamps. In the customer options record the separately observed account auto-tagging boolean, blank tracking template and blank suffix. Use exact ID-keyed maps for campaigns, groups and reviewed ads, with the source relationship and type fields, blank template and suffix and empty custom parameters. Record AI Max off and group and ad types `SEARCH_STANDARD` and `RESPONSIVE_SEARCH_AD`.

Each group needs a complete all-status positive-keyword view, including the observed group and campaign IDs, total and criterion IDs. Its filter selects only `KEYWORD` and `negative=false` within the group. Record literal empty desktop and mobile URL arrays, blank template and suffix and empty custom parameters for each non-removed row. Missing or configured fields hold this no-override configuration for review. The command performs no account write. Separately review inherited sitelinks at account, campaign and group levels, the account's dynamic sitelink setting, actual hosted redirects, and telemetry acceptance. [Sitelink inheritance](https://support.google.com/google-ads/answer/2375416) · [Dynamic sitelinks](https://support.google.com/google-ads/answer/6058574)

### Replay the original UAE URL-option Search evidence

Use `official_ads_url_inventory.py --request` to render five read-only Google Ads Search requests for the advertiser, UAE Buyers campaign, ad groups, ads and positive criteria. Acquire each complete response using an authorized connection. Preserve original request and response pages, total counts and field masks. Keep credentials out of the private capture. [Google Ads Search](https://developers.google.com/google-ads/api/rest/common/search)

```sh
python3 -B official_ads_url_inventory.py CAPTURE.json CAPTURE_SHA256 \
  --not-before "YYYY-MM-DD HH:MM:SS UTC"
```

The replay validates the scope, freshness, pagination and selected fields before projecting the source rows for review. It retains mobile and desktop URLs, templates, suffixes, custom parameters and the protected resale rows. Exact selected URL fields can use ProtoJSON defaults when the provider omits them. The current staged-destination and URL-option checks still require their own action-window receipts. [ProtoJSON defaults](https://protobuf.dev/programming-guides/json/)
