# Isolated native editor rehearsal for thirteen registered community guides

Stock WordPress 7.1.5 with PHP 8.2.36 stored the exact previously prepared bodies for COMMUNITY-009 through COMMUNITY-021 under the native `/communities/` parent. Every page retained its registered route, body hash and draft status. This rehearsal uses the existing native guides and their reviewed stage-specific enquiry links.

| Check | Isolated result |
| --- | ---: |
| Exact native draft records with stable brief IDs | 13 |
| Anonymous queries excluding the drafts | 13 |
| Published pages in the fixture | 0 |
| Ordered links in rendered core content | 29 |
| Existing same-site enquiry links | 24 |
| Guide routes restored by scoped rollback | 13 |
| Unrelated fixture controls retained | 2 |
| External HTTP or mail attempts | 0 |

The script starts from a fresh SQLite-only fixture with a reserved domain, separate content directory and database, blocked WordPress transports, and PHP URL, network, email and process entry points disabled. The unisolated launch case was refused before bootstrap and left its scratch directory empty. The successful run timed 1.855 seconds inside PHP.

The private manifest pins every stored body and ordered href sequence. The lab emits aggregate and per-brief evidence keyed to stable brief IDs. The exact fixture drafts and rollback have no effect on production. Hosted page IDs, theme rendering, property evidence, factual review, privacy and attribution checks, and publication approval remain open.
