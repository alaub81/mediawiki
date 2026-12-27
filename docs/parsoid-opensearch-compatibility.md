# Parsoid and OpenSearch compatibility review

Initial review on 2026-12-27 for MediaWiki 1.47.1. The initial comparison used
Wikimedia OpenSearch `v1.3.20-12`. The subsequent implementation now selects
`v3.8.0-6` and keeps the existing `data_osdata` name; see the [migration procedure](opensearch3-migration.md).
The checkout has since advanced to MediaWiki 1.47.2. No live services, databases
or search volumes were migrated during this preparation.

## Findings and scope

The common article-rendering paths tested here work with the default Parsoid
parser. There is no demonstrated reason to disable Parsoid globally for this
stack. This is a source review and a set of functional regressions, not a
certification of every feature of every extension or every existing wiki page.

The existing 32 E2E steps passed both with the configured Wikimedia 1.3 image and
with Wikimedia `v3.8.0-6`, using separate empty test volumes. The 3.8 run included
CirrusSearch indexing, search, completion suggestions, semantic snippet escaping,
and real Wanda `knn_vector` indexing and cosine retrieval. WandaScore used a local
deterministic provider; no paid embedding/LLM service was called. The application
images ran on arm64; Wikimedia OpenSearch ran on amd64 through Docker emulation.
This does not replace native amd64/arm64 CI or a production-volume migration test.

The added `33-parsoid-extension-functions.sh` checks actual article HTML, including
the Parsoid version attribute, rather than treating extension registration as
proof of rendering compatibility. Its 22 cases cover metadata, parser functions,
and bundled extension tags. Optional Description2 functions are enabled only in
the disposable test settings; PHP is restarted before testing the web path.

## Custom extensions

All 16 entries in `resources/mediawiki/extensions.sources` were compared with the
51 extension manifests in the built image. Release branches are `REL1_47`.
The tested Wanda source is `9c2e4e1339764052a4737b390737e1080d01dc2b`; the earlier
upgrade review referenced an older pin.

| Extension | Evidence and remaining limit |
| --- | --- |
| Lockdown | Registers permission/action/search hooks, not article parser hooks. Loads successfully. Actual site-specific namespace restrictions still need an anonymous/authorized-user acceptance check. |
| Description2 0.5.0 | Automatic descriptions and optional `#description2` metadata passed on actual Parsoid article views. Uses `ContentAlterParserOutput` for automatic extraction. |
| RelatedArticles | Two `#related` calls preserve both related titles in JavaScript configuration. Search integration and the private-wiki patch remain relevant; browser card interactions were not exhaustively tested. |
| MobileFrontend | Loads with the matching core and Minerva skin. No legacy parser transform hook is registered. Mobile navigation/editor interactions need a real-device acceptance check. |
| CirrusSearch | Index creation, indexing, normal search, completion suggestions, morelike wiring and semantic snippet escaping passed, including on Wikimedia OpenSearch 3.8. |
| Elastica | Matching `REL1_47`; the real CirrusSearch operations above exercise the client. |
| HitCounters | Both the view-count variable and page-view parser function render numeric values. |
| TopTenPages | The tag transcludes and renders a populated list under Parsoid. |
| intersection / DynamicPageList | The tag renders a real category member through the default article renderer. |
| WikiSEO | Both `#seo` and `<seo>` produce description/keyword metadata on article responses. |
| WandaScore | Schema update, five-factor scoring and cache checks passed with the real Wanda extension and local provider. |
| WikiCategoryTagCloud | Real category links and tag output passed through Parsoid. Its older cache-invalidation hook is not a basis for guaranteeing every purge/invalidation scenario. |
| CookieConsent 2.2.0 | Uses display, footer and ResourceLoader hooks, not parser transformations. Loads successfully; consent UI/geolocation behavior was not browser-tested. |
| ExternalData 3.7.3 | Text, JSON and CSV with named headers render correctly; legacy text getter also passed in the temporary opt-in test. See the numeric CSV issue below. External databases, commands, emulated tags and site-specific sources are outside this test. |
| Wanda 4.0.0 | Real API calls, UTF-8 handling, Codex icon names, vector mapping/indexing/retrieval and coexistence with CirrusSearch passed. No article parser hook is registered. Production provider behavior and existing embeddings were not migrated. |
| RottenLinks 2.3.0 | Broken-link generation/listing and `#rl_status` passed. |

### ExternalData numeric CSV caveat

One additional defect was reproduced with **both** parsers: a headerless CSV
fetched using `format=csv|data=a=1` can lose its mapped first column. The direct
connector also returned an empty result without Parsoid. In the reviewed source,
`EDConnectorParsable::parse()` combines parser results with `array_merge()`, which
renumbers numeric column keys. This is not evidence that Parsoid itself breaks
ExternalData, and switching to the legacy parser did not repair the example.

CSV with a header and `data=a=value`, plain text with `data=a=__text`, and JSON
with a named field passed. Check existing templates for numeric CSV mappings;
prefer named CSV headers or verify the actual input before rollout. No patch to
ExternalData was silently added during this review.

## Bundled extensions

All 35 bundled manifests require the matching MediaWiki release. Additional
functional article checks passed for CategoryTree, Cite, InputBox, Math,
ParserFunctions, Poem, Scribunto, SecureLinkFixer, SyntaxHighlight, TemplateData,
and TemplateStyles. PageImages, Cite, ImageMap, Math, MultimediaViewer, Poem and
SyntaxHighlight declare native Parsoid modules in their manifests; the absence of
such a module is not by itself a compatibility failure because supported legacy
tag/function integrations also work.

The other bundled extensions were checked for registration and hook usage, not
exhaustively exercised: AbuseFilter, CheckUser, CiteThisPage, CodeEditor,
CodeMirror, ConfirmEdit, DiscussionTools, Echo, Gadgets, ImageMap, Linter,
LoginNotify, MultimediaViewer, Nuke, OATHAuth, PageImages, PdfHandler, ReplaceText,
SpamBlacklist, TextExtracts, Thanks, TitleBlacklist, VisualEditor, and WikiEditor.
In particular, two-factor authentication, visual editing round trips, captchas,
mail delivery, PDF thumbnails and private-page permissions need representative
site acceptance tests. Installation success is not a substitute for these.

## Wikimedia OpenSearch successors

The public [registry tag list](https://docker-registry.wikimedia.org/v2/repos/search-platform/cirrussearch-opensearch-image/tags/list)
contained these latest rebuilds when checked:

| Image tag | Assessment |
| --- | --- |
| `v1.3.20-12` | Previous project default; runtime tests passed. CirrusSearch 1.47 still accepts it with a deprecation warning. |
| `v2.19.5-4` | Published Wikimedia 2.x alternative; accepted by CirrusSearch's documented version range. This exact image was not runtime-tested here. |
| `v3.8.0-6` | Published Wikimedia 3.x alternative; existing 32 E2E steps passed on a new test volume, including Wanda vector retrieval. Now the project default; clear/recreate the existing volume and use the explicit migration helper. |

Keep the Wikimedia image family. Its
[build repository](https://gitlab.wikimedia.org/repos/search-platform/cirrussearch-opensearch-image)
adds the Wikimedia search plugins and configures them together. The actual 3.8
test node contained `cirrus-highlighter`, `opensearch-extra`, `analysis-icu`,
`opensearch-extra-analysis-textify`, the language analyzers, `opensearch-ltr`,
`opensearch-knn`, and additional ML/neural-search plugins. These enhancements have
not become unnecessary. A generic OpenSearch 2.19.9 comparison passed basic
CirrusSearch operations, but that does not make its plugin set or search behavior
equivalent to the Wikimedia image.

The repository's DNS name `opensearch` and internal port 9200 can stay the same.
Wikimedia 3.8 defaults to plain HTTP with its security plugin disabled outside
Kubernetes, matching this isolated internal-network setup. Keep host ports closed.

### Migration implementation

Follow the [OpenSearch 3 migration procedure](opensearch3-migration.md). Both Compose
variants keep the existing `data_osdata` name; delete/recreate only that volume
before the first OpenSearch 3 start. The host launcher defaults to a read-only
preflight and refuses rebuilding while the web service is running. Rebuilding
requires the target cluster UUID, reconstructs CirrusSearch and enabled Wanda
inline, and verifies aliases, vector mappings, embedding fingerprints and document
coverage. Clearing the search volume deletes all its indexes and removes the
quick retained-volume rollback; exact recovery needs a backup. Existing live
indexes have not been migrated or deleted.

## Upgrade configuration and Renovate

The supplied settings contain none of the removed configuration keys listed in
the original upgrade checklist. MariaDB 12.3 meets the 10.11 minimum. APCu/PHP
must be restarted during the application upgrade. Private wikis must explicitly
review `autocreateaccount`; intranet installations should review
`HTTPUserAgentContact`.

The local read-only mount `data/mediawiki/conf/LocalSettings.php` was also inspected
without printing credentials. It has no removed configuration assignments,
`$_SESSION` access, external-image overrides, Parsoid override, or custom parser
hooks; its custom hook is `BeforePageDisplay`. It selects Memcached and enables
50 extensions when the conditional Wanda pair is active. The newly bundled
CodeMirror is not loaded in that existing file; enabling it is optional.
ExternalData has no site-specific source configuration or legacy-getter override.

The local `.env` now selects MariaDB 12.3 and Wikimedia OpenSearch `v3.8.0-6`, enables
ClamAV and Wanda, and leaves `MW_AUTO_UPDATE=true`. The latter permits automatic
schema updates when a new application image starts; set it back to `false` after
an upgrade if following the documented controlled-upgrade procedure. The local
settings' inactive antivirus-off branch still uses `false`; use `null` there
before disabling ClamAV. Only the OpenSearch version pin in the private `.env`
was changed for this migration; private `LocalSettings.php` was not rewritten. A remote deployment
may differ, and external API clients and actual wiki content were not audited.

The setup generator's disabled-antivirus branch now uses `null`, matching both
the public settings example and core's nullable-string `Antivirus` schema.

Renovate previously allowed only `v1.3.*` Wikimedia image tags. It now accepts
stable `vX.Y.Z-BUILD` tags, including future major versions. Regex versioning treats
the suffix as a numeric build component, not a prerelease or a compatibility
suffix. Separate major proposals and disabled automatic merging remain in force.
Tests cover 4.x and two-digit future major numbers as well as rebuild suffixes.

A real local Renovate lookup against the registry found **both** `v2.19.5-4` and
`v3.8.0-6` as separate major updates. No PRs were created by that lookup.
The normal Monday schedule and three-day age policy remain configured; as before,
`timestamp-optional` permits versions whose registry metadata lacks a release
timestamp. Detection of a future 4.x release is not a compatibility guarantee.

## Initial audit verification

Before the default switch, the regular `tests/e2e-check.sh` completed after rebuilding both current-source
application images: all 33 steps, the 22 additional article-rendering cases and
the separate MemcachePHP security checks passed. The normal project default
Wikimedia 1.3 image was used for this final run; the earlier Wikimedia 3.8
comparison is described above. All 92 offline tests passed. Renovate 45.49.0
validated the final configuration with `--strict`, including future-major rules.
The shared linters passed; pinned Hadolint 2.17.0 ran from its official container
because its release has no macOS arm64 binary.

## Default switch and migration follow-up

The default switch was tested against MediaWiki 1.47.2 and Wikimedia `v3.8.0-6`,
including the full 34-step E2E migration rehearsal and MemcachePHP security checks.
The final operator procedure follows the user's requested same-name reset: delete
and recreate only `data_osdata`, then rebuild CirrusSearch and Wanda. The earlier
retained-volume rollback overlay and its dependency exclusion were removed.
See the [implementation and operator procedure](opensearch3-migration.md) for the
current validation, read-only preflight, confirmed rebuild and failure/retry steps.
The private `.env` selects the new image; no live search volume was deleted or
migrated during this preparation.
