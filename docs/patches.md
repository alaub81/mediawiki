# Local source patches

Reviewed on 2026-12-27 against MediaWiki **1.47.2**, the configured extension
release branches, the pinned Wanda commit and the current Wanda `master`.
The Docker build applies patches to pristine downloaded sources, accepts an
already-applied upstream fix with a CI warning, and fails on conflicting source.
It always runs `maintenance/checkComposerLockUpToDate.php` afterwards.

## Decisions

| Patch | Decision | Evidence |
| --- | --- | --- |
| [`relatedarticles-private-wiki.patch`](../resources/mediawiki/patches/relatedarticles-private-wiki.patch) | Keep for credentialed RelatedArticles requests on private wikis: the release branch still adds `origin: '*'`. | [RelatedArticles `a559afcf9460`](https://github.com/wikimedia/mediawiki-extensions-RelatedArticles/blob/a559afcf946070115f0281bcccb3077a601c8577/resources/ext.relatedArticles.readMore/RelatedPagesGateway.js) |
| [`cirrussearch-semantic-escaping.patch`](../resources/mediawiki/patches/cirrussearch-semantic-escaping.patch) | Keep: raw semantic snippets still bypass HTML escaping, while highlighted snippets already use the escaping helper. | [CirrusSearch `f9ddb1061600`](https://github.com/wikimedia/mediawiki-extensions-CirrusSearch/blob/f9ddb1061600c272d48a5e1fbb1015e91487262d/includes/Search/SemanticSearchResultBuilder.php) |
| [`wanda-utf8-truncation.patch`](../resources/mediawiki/patches/wanda-utf8-truncation.patch) | Keep the remaining byte-boundary truncation and JSON corrections. This patch also preserves the project's `WandaSearchCandidates` option; that part is a local retrieval feature, not a core compatibility requirement. | [Wanda `9c2e4e133976`](https://github.com/wikimedia/mediawiki-extensions-Wanda/blob/9c2e4e1339764052a4737b390737e1080d01dc2b/extension.json) |
| [`wanda-context-pages.patch`](../resources/mediawiki/patches/wanda-context-pages.patch) | Local retrieval feature, added on 2026-12-30: `WandaContextPages`, `WandaContextMinScoreFraction` and fair truncation of long pages. The defaults keep the upstream page selection. Must be applied after the UTF-8 patch. | [Wanda `04be737ee431`](https://github.com/wikimedia/mediawiki-extensions-Wanda/blob/04be737ee431ba0584a867b215565657e3a1a5d0/includes/WandaSemanticDiscovery.php) |
| [`wanda-codex-fullscreen-icon.patch`](../resources/mediawiki/patches/wanda-codex-fullscreen-icon.patch) | Keep: the pinned source still requests `cdxIconFullScreen`; the bundled Codex exposes `cdxIconFullscreen`. | [Wanda `9c2e4e133976`](https://github.com/wikimedia/mediawiki-extensions-Wanda/blob/9c2e4e1339764052a4737b390737e1080d01dc2b/extension.json) |

The selected RelatedArticles head is `a559afcf946070115f0281bcccb3077a601c8577`.
The selected CirrusSearch head is `f9ddb1061600c272d48a5e1fbb1015e91487262d`.
Wanda is pinned to `9c2e4e1339764052a4737b390737e1080d01dc2b`, which was also the
latest upstream `master` during this review. Neither Wanda patch is merely held
back by an old pin. Existing upstream UTF-8 fixes were already excluded from the
remaining patch.

For every retained patch, a forward dry-run succeeded against fresh unmodified
upstream files, and a reverse dry-run did not identify an already-applied fix.
A private-wiki regression additionally compares authenticated thumbnail API
requests with and without the upstream wildcard origin. Functional coverage
includes semantic snippet escaping, malformed UTF-8 payloads,
configured retrieval candidates and every Codex icon requested by Wanda.

## Removed: MediaWiki 1.47.1 Guzzle workaround

`mediawiki-guzzle-requirement.patch` corrected the official **1.47.1** image only:
that image required Guzzle 7.17.0 but bundled 7.18.0. The current unmodified
`mediawiki:1.47.2` image requires **7.19.1** and bundles **7.19.1**. The mismatch is
resolved, and the old patch was already skipped by the version guard. The patch
file, Dockerfile copy and dead guard were removed. The dependency checker stays
enabled; no vendor package was downgraded or updated as a workaround.

Sources: [MediaWiki 1.47.2 composer.json](https://github.com/wikimedia/mediawiki/blob/1.47.2/composer.json),
[official image](https://hub.docker.com/_/mediawiki). The image requirement and
installed package version were also read directly from the unmodified official
image. Historical 1.47.1 builds retain their original patch through Git history;
the current image does not promise a downgrade to that old base.

## Recheck when updating sources

1. Inspect the exact release branch or pinned source, including upstream commits
   newer than a pin. Do not equate "a newer core exists" with an extension fix.
2. Distinguish upstream bug fixes from intentional local features.
3. Remove a redundant patch together with its Dockerfile wiring and links; retain
   its runtime regression so a later upstream regression is still detected.
4. Rebuild with refreshed extension sources and run the complete E2E suite. Keep
   live wiki configuration and search data out of this audit.
