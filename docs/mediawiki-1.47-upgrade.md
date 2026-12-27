# MediaWiki 1.47.1 upgrade review

Follow-up on 2026-12-27: see the [Parsoid and OpenSearch compatibility audit](parsoid-opensearch-compatibility.md)
for all 51 installed extension manifests, additional rendering tests, newer
Wikimedia OpenSearch images, and the broadened Renovate policy. The source and
patch decisions below record the earlier 2026-12-24 review; consult the current
`extensions.sources` for the latest Wanda pin.

Reviewed on 2026-12-24 against the [1.47.1 release notes](https://github.com/wikimedia/mediawiki/blob/1.47.1/RELEASE-NOTES-1.47),
the [maintained 1.47 notes](https://www.mediawiki.org/wiki/Release_notes/1.47),
and the extension sources declared in
[`extensions.sources`](../resources/mediawiki/extensions.sources).
The image uses `mediawiki:1.47.1`; ten extension branches move together from
`REL1_46` to `REL1_47`. Independent extension releases and reviewed commit
exceptions retain their existing versions.

## Release notes that affect this stack

| Change | Application here |
| --- | --- |
| Parsoid becomes the default article parser | Test rendered pages and extension-generated markup. Installing an extension successfully does not establish parser compatibility. `$wgUseParsoidParser = false;` is the documented fallback for incompatible content; `$wgUseParsoidLinksUpdate` follows that setting unless explicitly configured. The separate CLI Parsoid smoke test remains enabled. |
| MariaDB minimum becomes 10.11 | The existing MariaDB 12.3 LTS meets the requirement. No database-server version change is needed for this upgrade. Run the MediaWiki schema updater before serving requests with the new image. |
| Old APCu entries can contain incompatible serialized objects | Recreate the MediaWiki container so Apache/PHP and APCu restart. The supplied settings use Memcached as the main cache. |
| Anonymous `autocreateaccount` now defaults to true | If an existing private wiki disables `createaccount`, also explicitly disable `autocreateaccount` where appropriate for its authentication provider. Do not overwrite the live access policy with example settings. |
| HTTP requests now include the canonical server as user-agent contact by default | Review `$wgHTTPUserAgentContact` before exposing an intranet hostname to external services. It can be set to a suitable public contact instead. |
| Configuration removals | Check custom settings for `$wgCachePrefix`, `$wgVirtualRestConfig`, `$wgPHPSessionHandling`, `$wgThumbnailStepsRatio`, `$wgForcedRawSMaxage` and `$wgAllowSecuritySensitiveOperationIfCannotReauthenticate`. The supplied active settings do not use them. |
| ParserOutput and other deprecated extension APIs are removed | Use matching `REL1_47` branches and exercise the independently versioned extensions in runtime tests. |
| Special rollback note for upgrades directly from 1.43 | The documented ParserCache caveat concerns rollback from 1.47 to 1.43; this checkout upgrades from 1.46.5. Database rollback still requires the appropriate backup. |

See the [production upgrade checklist](../README.md#production-upgrade-from-146x-to-1471)
for the order of operations. Existing production data and settings are not
changed by the disposable E2E suite.

## Search backend

The [CirrusSearch REL1_47 installation notes](https://github.com/wikimedia/mediawiki-extensions-CirrusSearch/blob/REL1_47/README)
state that OpenSearch 1.3 still works in this release but is deprecated and may
be removed in the next release. Keep the configured Wikimedia image
`v1.3.20-12` for the original application-only upgrade. The subsequent search
upgrade now selects Wikimedia `v3.8.0-6` and retains the `data_osdata` name. Use the separate
[OpenSearch 3 migration](opensearch3-migration.md) to rebuild both CirrusSearch and
Wanda after deleting/recreating only that search volume. Do not reuse its old
1.3 files with the new node.

CirrusSearch `REL1_47` requires MediaWiki >=1.47 and Elastica >=6.0.1. Both
extensions now use their matching branches. The suite exercises index creation,
indexing, search, semantic snippet escaping and Wanda k-NN retrieval against the
shared configured OpenSearch service.

## Local patch review

All four patches remain necessary with the selected sources. Updating MediaWiki
core does not update the independently pinned Wanda source. The build still
fails on conflicting patches and records corrections already present upstream.

| Patch | Upstream evidence and decision |
| --- | --- |
| [RelatedArticles private-wiki API](../resources/mediawiki/patches/relatedarticles-private-wiki.patch) | At REL1_47 commit `a559afcf946070115f0281bcccb3077a601c8577`, `RelatedPagesGateway.js` still sends `origin: '*'`. Keep the removal for authenticated same-origin requests. Refresh the hunk position for REL1_47. |
| [CirrusSearch semantic escaping](../resources/mediawiki/patches/cirrussearch-semantic-escaping.patch) | At REL1_47 commit `a4547988c53c514cf1d06bbeb5af779ee3950d08`, highlighted snippets are escaped, but the raw `_source` fallback is still passed directly to `textSnippet()`. Regenerate the patch against the new conditional; retain the HTML/highlighting runtime regression. |
| [Wanda UTF-8 and retrieval settings](../resources/mediawiki/patches/wanda-utf8-truncation.patch) | The retained Wanda commit `239a66757f38e3f285c7d712ec3ba0c593b5b07d` still contains the patched byte-based truncations and lacks `WandaSearchCandidates`. Keep the patch and the UTF-8/API/vector-retrieval tests. |
| [Wanda Codex fullscreen icon](../resources/mediawiki/patches/wanda-codex-fullscreen-icon.patch) | The same pinned commit still requests `cdxIconFullScreen`. Keep `cdxIconFullscreen`; the runtime integration checks every requested icon against the Codex icons actually bundled with the new core. |

One additional correction is required for the official 1.47.1 image. The
unmodified image ships Guzzle 7.18.0, but its core `composer.json` requires
exactly 7.17.0. The dependency checker therefore aborts the database updater.
The 1.47.1 release notes list the upgrade to 7.18.0, and the vendor bundle
already contains that version.

The [Guzzle requirement patch](../resources/mediawiki/patches/mediawiki-guzzle-requirement.patch)
aligns this one requirement with the supplied vendor code. It applies only when
`MEDIAWIKI_VERSION=1.47.1`; subsequent patch releases skip it. Every build now
runs `maintenance/checkComposerLockUpToDate.php`, including builds of future
1.47.x images. Dependency checks remain mandatory, and no library is downgraded
or broadly updated to work around the mismatch.

## Future patch releases

Renovate accepts only stable `1.47`/`1.47.x` Docker tags. The compatibility test
explicitly accepts `1.47.1` and `1.47.2`, and rejects 1.46, 1.48 and prereleases.
An upstream tarball release alone cannot update a Docker `FROM` dependency.
Once the Docker tag exists, the normal Monday window and three-day age policy
apply. Dependabot continues to own alert-driven security updates only.

## Local verification

The local application images run as Linux arm64; Wikimedia OpenSearch runs as
amd64 under Docker Desktop emulation. This does not replace the two native
architecture jobs in GitHub CI.

- All linters and 91 offline/Compose tests pass. Renovate 45.49.0 validates the
  configuration with `--strict`.
- The complete E2E suite covers installation/update, API version reporting,
  search/indexing, uploads and ClamAV, sitemaps, scheduled maintenance,
  MemcachePHP security, ExternalData Composer loading, and Wanda/WandaScore.
  The new rendering regression verifies Tagcloud category links and
  DynamicPageList members through the default article renderer.
- An isolated upgrade rehearsal starts with the existing custom 1.46.5 test
  image, installs a wiki, and replaces only the MediaWiki image with 1.47.1.
  `MW_AUTO_UPDATE=true` successfully applies the schema changes. The test
  verifies unchanged settings, preserved page content and a preserved upload,
  then runs the full application checks against that upgraded database.
- The final build applies all five patches without offsets or fuzz and passes
  the Composer dependency check.
- Trivy passes the configured gate for both application images: no fixable
  CRITICAL findings. Both base images still have two unfixed CRITICAL findings;
  MediaWiki also has five fixable HIGH findings in Supercronic's bundled Go
  runtime. These are retained in the complete reports, not suppressed.

The production database, uploads and live settings are outside these tests.
Publishing the new project image tags and deploying them remain separate steps.
