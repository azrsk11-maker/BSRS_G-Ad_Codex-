# Emaar South, Palm Jumeirah and Palm Jebel Ali buyer guide evidence

These three existing B2_TO_100 briefs have private WordPress block drafts and source records. The recovered original 300-brief register has SHA-256 `76e49ccb094a1af0f13d9447f263e8e8d1d314ba31c6d6d84d5e0eb16f9eff31`. Anonymous requests returned HTTP 404 for all three registered paths on 3 December 2026 at 12:31 UTC.

| Brief | Registered path | Native blocks | Enquiry links |
| --- | --- | ---: | --- |
| BSRE-PAGE-COMMUNITY-013 | /communities/emaar-south/ | 11 | Resale and off-plan |
| BSRE-PAGE-COMMUNITY-014 | /communities/palm-jumeirah/ | 9 | Resale and off-plan |
| BSRE-PAGE-COMMUNITY-015 | /communities/palm-jebel-ali/ | 9 | Off-plan |

## Source evidence

- **Emaar South.** Emaar identifies Urbana townhouses and Golf Views apartments. Emaar Development's nine-month 2026 report classifies Urbana I–III and Golf Views as completed and Golf Point as under development at the reporting date. The draft directs buyers to confirm phase, practical access, charges and amenities for the specific home. [Community profile](https://www.emaar.com/en/our-communities/emaar-south) · [Development annex](https://www.emaar.com/cms-media/uploads/ED---9M-2026-Investor-Presentation.pdf#page=34) · [Completed project annex](https://www.emaar.com/cms-media/uploads/ED---9M-2026-Investor-Presentation.pdf#page=36)
- **Palm Jumeirah.** The draft uses Nakheel's Trunk, Fronds and Crescent descriptions to compare named building locations and home types. Buyers are advised to verify charges, parking, condition, occupancy and facilities for the exact address. [Nakheel community overview](https://www.nakheel.com/en/developments/nakheel-collections/palmjumeirah) · [Shoreline Apartments](https://www.nakheel.com/en/developments/nakheel-projects/shorelineapartment) · [Marina Residences](https://www.nakheel.com/en/developments/nakheel-projects/marinaresidences)
- **Palm Jebel Ali.** Dated developer announcements identify construction packages across groups of fronds, designs on Frond F and apartments on the central spine. The draft distinguishes a purchase decision within one to six months from completion and possession dates for the exact home. [April 2026 construction announcement](https://www.nakheel.com/en/media-centre/press-releases/news-detail/2026/04/27/nakheel-awards-contracts-worth-over-aed-3.5-billion-to-build-544-villas-on-dubai-s-palm-jebel-ali) · [August 2026 design announcement](https://www.nakheel.com/en/media-centre/press-releases/news-detail/2026/08/20/nakheel-unveils-limited-collection-of-44-beachfront-villas-on-palm-jebel-ali-s-frond-f) · [Palm Central announcement](https://www.dubaiholding.com/en/media-hub/press-releases/nakheel-unveils-palm-central-private-residences-redefining-connected-resort-living-on-palm-jebel-ali)

## Verification and remaining approvals

PHP lint passed. The stock WordPress 7.1.5 parser read 29 native blocks and the five expected enquiry link instances. The reusable verifier reproduced all per-guide results from the earlier 37-block cohort in [PR #197](https://github.com/azrsk11-maker/BSRS_G-Ad_Codex-/pull/197). Both verifier invocations took 298 ms in one local run. The same-day [Town Square audit](town-square-buyer-guide-2026-12-03.md) supplied HTTP 200 evidence for the two enquiry URLs.

Run `php -n tools/staging-lab/verify_native_community_guides.php <isolated-wp-includes> <private-scope.json>` with each COMMUNITY-NNN directory beside the private scope file. Each scope entry specifies its registered `route` and expected `enquiry_links`. The read-only script reports hashes for the local draft and source record.

Native WordPress mapping, factual review of exact draft versions, any applicable property evidence and rights, and publication approval remain open. Campaign landing page release and Ads readiness are tracked separately.
