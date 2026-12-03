# Arabian Ranches III, DAMAC Hills and DIFC buyer drafts

The original and retained 300-brief registers agree on the three planned routes and primary resale enquiries.

| Brief | Registered route | Evidence used |
| --- | --- | --- |
| COMMUNITY-034 | `/communities/arabian-ranches-iii/` | Independent community names, building types and dated phase-level progress from Emaar. For a particular home, check the phase identity, title, terms and actual possession. [Arabian Ranches III](https://www.emaar.com/en/our-communities/arabian-ranches-iii) · [Emaar development table](https://www.emaar.com/cms-media/uploads/ED---9M-2026-Investor-Presentation.pdf#page=33) |
| COMMUNITY-035 | `/communities/damac-hills/` | The developer names DAMAC Hills and DAMAC Hills 2 separately and records a historical property mix. A purchaser still needs the exact building and plot, current availability, rights, and dated charges. [DAMAC Group](https://www.damacgroup.com/en/d-hub/press-releases/damac-properties-announces-handover/) · [DLD Service Charge Index](https://dubailand.gov.ae/en/eservices/service-charge-index-overview/service-charge-index/) |
| COMMUNITY-036 | `/communities/difc/` | The official directory names residential and mixed-use buildings. Property searches, titles and transfers have their own registrar, while entity registration and commercial licensing have a separate registrar. [DIFC building directory](https://www.difc.com/experience/our-locations/the-district) · [Registrar of Real Property](https://www.difc.com/business/registrars-and-commissioners/registrar-of-real-property) · [Registrar of Companies](https://www.difc.com/business/registrars-and-commissioners/registrar-of-companies) |

The new `tools/staging-lab/prepare_community_guide_scope.py` prepares the exact WordPress validator input with two pinned registers. Supply the original ZIP, retained register, private output directory, and explicit guide IDs. Use `--resale-only` for guides whose approved scope has only the primary enquiry, and `--read-public` for current public status checks. The tool refused an unregistered guide and reproduced an earlier scope byte-for-byte. Its HTTP mode makes one direct read per path with redirects disabled.

Stock WordPress 7.1.5 parsed the three drafts as 27 native blocks with six expected enquiry links. The preceding cohort's guide records reproduced exactly. The three planned routes returned HTTP 404 at 14:47 UTC on 3 December 2026. Factual review, native page identity and publication approval remain required before release.
