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

## Native draft exchange for isolated editorial review

The same thirteen bodies now have a private WordPress export for a disposable editorial site. Stock WordPress exported exactly thirteen community drafts and their fictional parent. WordPress Importer 0.9.7 imported them into a separate fixture where the original parent ID was occupied. The import preserved each exact body, brief ID, route and ordered link. It mapped the posts to the existing fictional reviewer and created no new author or attachment. URL rewriting and attachment fetching were disabled. [Official WordPress Importer](https://wordpress.org/plugins/wordpress-importer/)

The checked export is 60,119 bytes with SHA-256 `4fbf8652a08ca4dd9285dd146da7b6b3d8166e5a46bdcb08e68da0e9754c52d2`. The two WordPress processes took 2.198 seconds to export and 3.136 seconds to import, including their startup and verification. All thirteen imported drafts stayed out of anonymous queries. Scoped rollback removed only the imported children. Both fixtures made zero external HTTP or mail attempts. A modified WXR item marked for publication was refused before WordPress started, even with its new digest supplied. The original editor-only path also passed.

For a local replay, run `verify_isolated_community_editor.php` with its six normal paths and pins under the same PHP isolation flags. Append `wxr-export OUTPUT` to create a fresh private WXR file. In a separate empty scratch directory, append `wxr-import OUTPUT WXR_SHA256 IMPORTER_ZIP` using the exact [0.9.7 archive](https://downloads.wordpress.org/plugin/wordpress-importer.0.9.7.zip). The runtime checks that archive before extraction. The package uses fixture slugs as editor titles and a reserved fictional origin and author. The XML bodies, private manifest and review receipts stay in the project workspace. Use the package only in an isolated review site. Hosted page creation and factual approval follow the separate native release workflow.
