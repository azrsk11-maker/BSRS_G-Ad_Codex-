# Off-plan enquiry follow-up in Dubai

The confirmed staffing and proposed Ads hours run from 10:00 to 19:00 Dubai time, with a 30-minute first-contact target. The UAE rules separately specify 09:00–18:00 for covered marketing calls and include promotional texts and social-app messages in the telemarketing definition. A consumer-requested call is excluded from the definition of unwanted marketing calls. The text does not expressly waive calling hours or the Do Not Call Registry (DNCR) for that request. Confirm whether each proposed reply is covered, including written follow-up to a buyer's specific request and any international consumer rules, before relying on an exception. [Cabinet Resolution 56/2024, articles 1, 4 and 5](https://uaelegislation.gov.ae/en/legislations/2519/download)

The held UAE form asks for contact about the enquiry by phone, WhatsApp or email. It offers a separate choice for news and offers. Covered marketing needs the relevant authority approval, a local number registered to the company licence, a DNCR check, prescribed recordkeeping and the required caller disclosures. RERA also requires registered brokerage numbers and restricts direct sales contact with property owners and investors across channels. Circular 02-2026 names documented prior transactions as its exception. The buyer enquiry workflow and approved business number still need the relevant scope and registry evidence. [Resolution 56/2024](https://uaelegislation.gov.ae/en/legislations/2519/download) · [RERA Circular 01-2023](https://dubailand.gov.ae/en/about-dubai-land-department/rules-regulations/) · [RERA Circular 02-2026](https://dubailand.gov.ae/media/nizjfp5p/regulations_governing_communication_with_property_owners_and_the_prohibition_of_cold_callings.pdf)

## Conditional impact on the agreed shift

| Enquiry arrival in Dubai | Covered contact time available before 18:00 |
| --- | --- |
| 10:00–17:30 | At least 30 minutes |
| After 17:30 and before 18:00 | Less than 30 minutes |
| 18:00–19:00 | No remaining time that day |

For five planned campaigns across seven days, the last hour accounts for 35 campaign-hours per week. Another 17.5 campaign-hours have less than the full 30-minute response window. These are schedule totals. They do not measure audience share, staffing productivity, calls or expected enquiries. At an evenly spread 345 enquiries/day, the arithmetic is about 38.3 enquiries per staffed hour or 43.1 per hour of the eight-hour overlap if every enquiry required contact in that overlap.

Run `python3 -B tools/offplan-lead-first/assess_contact_windows.py SCHEDULE_PREVIEW.json SHA256` to reproduce the comparison against the held four-campaign schedule manifest and the preserved UAE parent. The preview remains unapplied. The calculation grants no authority to contact prospects, change campaign hours, publish pages, or activate Ads.

## Decision before release

Keep the 10:00–19:00 staffing shift. Ask the qualified reviewer to confirm the classification of requested buyer follow-up per channel, applicable DNCR and number evidence, whether late inbound cases can receive a bounded acknowledgment, and the required call-record retention. Under the covered-marketing scenario, use the 10:00–18:00 overlap and rehearse eligible first contact around 17:30 and 18:00. Queue a covered late case for the next staffed eligible time if no permitted alternate applies. A proposed Ads-window change or a new production contact policy needs its own approval. [Staffing and capacity issue](https://github.com/azrsk11-maker/BSRS_G-Ad_Codex-/issues/4) · [Release tracker](https://github.com/azrsk11-maker/BSRS_G-Ad_Codex-/issues/14)
