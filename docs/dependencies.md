# Dependency updates

## Ownership and timing

Renovate owns regular version updates. Its repository configuration permits new
PRs on Mondays from 00:00 to 05:59, Europe/Berlin, with a minimum release age of
three days and at most three concurrent PRs. This is an allowed window, not a
guaranteed execution time. The installed application must actually run during
that window. Review the [Dependency Dashboard](https://github.com/alaub81/mediawiki/issues/15)
for pending updates and run details in the Mend application.

Dependabot owns alert-driven security updates. `open-pull-requests-limit: 0`
disables its regular version PRs, not its security PRs. Those security PRs do not
inherit Renovate's Monday window or three-day delay. Renovate vulnerability PRs
are disabled to avoid two bots owning the same alert. Repository settings must
enable Dependabot alerts and security updates for this division to work.

See the official [Dependabot security PR documentation](https://docs.github.com/en/code-security/how-tos/secure-your-supply-chain/manage-your-dependency-security/customizing-dependabot-security-prs)
and [Renovate scheduling documentation](https://docs.renovatebot.com/key-concepts/scheduling/).

## Coverage and compatibility

| Dependency | Source and update policy |
| --- | --- |
| GitHub Actions | Workflow references; related non-major updates grouped together. |
| GitHub Ubuntu runners | Stay on `24.04` while pinned Actionlint 1.7.12 lacks Ubuntu 26.04 label support. Review the range with the next Actionlint release. |
| Python lint tools | `tests/requirements-lint.txt`; minor/patch updates grouped. |
| Native check tools | `lint-tools.json`; each release asset's version and SHA-256 updated together through `github-release-attachments`. |
| MediaWiki extensions | `resources/mediawiki/extensions.sources`: ten REL branches, three release tags and three reviewed commit exceptions. Renovate tracks tags and commit exceptions; Wanda and WandaScore are grouped. Full stack CI on both architectures. |
| Supercronic | Download URL in `resources/mediawiki/Dockerfile`; covers both target architectures. |
| Base images | Renovate reads the Dockerfile `FROM` references. |
| Compose service images | Each dependency PR updates the single fallback in `compose.yml` and the matching values in `.env.example` and `.env.secrets.example`. Setup and dev inherit those images. CI checks all three declarations and runs the stack on amd64 and arm64 using the same Compose defaults. |
| MediaWiki | Tracks the `1.47` line, including patch updates such as `1.47.2`; moving to another line requires a compatibility review and a configuration change. |
| MariaDB | Renovate reads the numeric tags published with the official `lts` alias. The tag catalog has no release timestamps, so the three-day release delay does not apply to this lookup. |
| CirrusSearch OpenSearch | Tracks stable Wikimedia `vX.Y.Z-BUILD` images, including future major versions; the current default is `v3.8.0-6`. Major upgrades need a compatibility and data-migration review. Releases without a registry timestamp can enter review without the three-day delay. |
| ClamAV and Memcached | Track numbered Debian ClamAV images and numbered Memcached Alpine images. |
| Published project images | This repository's own image references are excluded from Renovate to avoid release/update loops. Update their release line deliberately. |

Docker packages are otherwise separate, so unrelated services do not share one
large update PR. Major updates require manual review; majors outside the explicit
compatibility ranges are not proposed until the range is changed deliberately.
Do not interpret a quiet dashboard as proof that every upstream release line is allowed.
MediaWiki is tracked through Docker tags, so a source release such as 1.47.2
becomes an update candidate only once the corresponding Docker tag is published.
Values set in a local `.env` take precedence over the tested Compose defaults.
Leave a service's version variable unset to follow the default from the checkout.
The `.env.example` image versions are commented by default. Keep the
`# renovate:` annotations so Renovate can identify the image for each
third-party version and update its example value in the same PR.

Version tags can still receive replacement digests from their publishers.
Image refreshes and [Trivy gates](ci.md#vulnerability-evidence-and-gate) remain necessary. Dependabot
also cannot repair every package vulnerability inside a container image; its
security coverage depends on supported ecosystems and available dependency alerts.

## MediaWiki extension sources

`resources/mediawiki/extensions.sources` records each directory, repository,
strategy and ref, with a full commit SHA only for `commit` entries. The installer
requires exactly one entry per requested extension. A missing branch, tag or
commit fails the build; extensions and optional skins never fall back to another
branch. The image retains the policy at `/usr/local/share/mediawiki-extensions.sources`
and records all resolved commits at `/usr/local/share/mediawiki-extension-commits`.

| Extensions | Installation policy | Reason |
| --- | --- | --- |
| CirrusSearch, Elastica, RelatedArticles, MobileFrontend, intersection | `branch REL1_47` | Their current master manifests require MediaWiki 1.48. CirrusSearch and Elastica must match the MediaWiki/search backend release line. |
| WikiCategoryTagCloud | `branch REL1_47` | Upstream declares a release-branch compatibility policy; the old special pin was retired after the MW 1.45 fix. |
| Lockdown, HitCounters, TopTenPages, WikiSEO | `branch REL1_47` | Matching branches for the 1.47 release line; no requirement to use master. TopTenPages depends on HitCounters and is marked unmaintained in its documentation. |
| Description2 | `tag 0.5.0` | Independent release, requires MW >=1.43; upstream maintains backward compatibility on master. |
| CookieConsent | `tag v2.2.0` | Independent release, requires MW >=1.39; upstream maintains backward compatibility on master. |
| ExternalData | `tag 3.7.3` | Independent security release, requires MW >=1.42; REL1_47 declares 3.7 without the explicit 3.7.3 release pin. |
| Wanda | Reviewed `master` commit | REL1_47 contains Wanda 3.0.0, while the configuration and local UTF-8 patch use Wanda 4.0.0 with the shared OpenSearch service. |
| WandaScore | Reviewed `master` commit | Its Wanda API call needs the source-selection interface used by Wanda 4. Both extensions are tested together. |
| RottenLinks | Reviewed `main` commit | No release tags; the selected 2.3.0 source supports MW >=1.46. |

Sources: [MediaWiki compatibility policies](https://www.mediawiki.org/wiki/Compatibility#MediaWiki_extensions_and_skins),
[CirrusSearch](https://www.mediawiki.org/wiki/Extension:CirrusSearch),
[WikiCategoryTagCloud](https://www.mediawiki.org/wiki/Extension:WikiCategoryTagCloud),
[Description2](https://www.mediawiki.org/wiki/Extension:Description2),
[CookieConsent](https://www.mediawiki.org/wiki/Extension:CookieConsent),
[ExternalData installation](https://www.mediawiki.org/wiki/Extension:External_Data/Download_and_installation),
and the repositories referenced by the manifest. The release-branch selection was checked against upstream manifests on
2026-12-24 for MediaWiki 1.47.1. Independent release/commit exceptions retain
the previously reviewed sources. See the [1.47 upgrade and patch review](mediawiki-1.47-upgrade.md).

Renovate uses `git-tags` for the three release entries and `git-refs` for the
three commit exceptions. It updates digests only on their declared branch.
Wanda and WandaScore share one update group so their compatibility is reviewed
together. All extension PRs require manual merging. Git sources without release
timestamps use `minimumReleaseAgeBehaviour: timestamp-optional`; the Monday window
and PR limit still apply. REL branch entries do not generate Renovate update PRs.
Moving to another MediaWiki release line is a deliberate compatibility change.

Fresh CI and release builds supply `MW_EXTENSION_REFRESH` to invalidate the clone
layer, so changes on REL branches are fetched even when the Dockerfile is unchanged.
Local Docker builds retain normal caching; use a new refresh argument or `--no-cache`
when updating branch sources. This refreshes Git sources, without changing
production runtime activation or performing database migrations automatically.

Git installations run `composer install --no-dev --no-interaction --prefer-dist`
for CirrusSearch, Elastica and ExternalData. E2E tests exercise ExternalData's
CSS selector dependency through its registered Composer autoloader.
MediaWiki schema updates remain necessary for extensions with database tables.

The build checks local patches and fails on conflicts; corrections already present
upstream produce the existing redundant-patch warning. The E2E suite additionally
loads Wanda and WandaScore in a CLI-only test configuration, updates their schemas
and exercises real API calls against a loopback Ollama fixture. It requires one
chat response and five scoring factors from the fixture, then verifies database
caching. It also checks that every Codex icon named in the Wanda manifest exists
in the bundled Codex version. It uses synthetic pages, no live API key, and no external LLM service.
Provider-specific behavior and answer quality remain outside this test.

These Git sources do not provide Dependabot security-alert coverage for extension
source. Review upstream security notices as well as Renovate PRs.

## Automerge

Only Supercronic minor and patch updates are allowlisted. They use their own PR,
wait for successful tests (`ignoreTests: false`), and rebase when behind the base
branch. Renovate performs the merge itself (`platformAutomerge: false`); GitHub's
native auto-merge switch is not required. All other updates remain manual.
The [CI change planner](ci.md) must continue classifying Dockerfile changes as
image changes so a documentation-only check cannot approve a Supercronic update.
Current image vulnerabilities can therefore also prevent these PRs from merging.
Branch protection remains deferred; no GitHub enforcement settings are changed.

## Validation and application settings

Run `./tests/linter-check.sh` and `./tests/test-check.sh` after changing the config.
The offline dependency tests check regex coverage against actual files, every
native asset's version/digest pair, and the compatibility boundaries.
Validate the schema with the official validator as well. For example, from the
repository root, this mounts only the public configuration file:

```bash
docker run --rm -v "$PWD/renovate.json:/work/renovate.json:ro" -w /work \
  --entrypoint renovate-config-validator ghcr.io/renovatebot/renovate:44.252.8 \
  --strict renovate.json
```

Actual extraction was also checked with that Renovate version in a temporary
Git snapshot containing only public tracked files. Do not give a local extraction
test access to private `.env`, credentials, live configuration or backup files.
Extraction without a GitHub token does not verify release lookups or actual PR
creation. Consult [Renovate's local platform documentation](https://docs.renovatebot.com/modules/platform/local/).

The GitHub dependency dashboard confirms that Renovate has processed this repo.
Application access and its current mode must still be checked in Mend: select
the repository, confirm Renovate is enabled and that the mode permits PRs, then
inspect the latest job log. The GitHub API inspection for this migration did not
expose whether Dependabot alerts/security updates are enabled. Check those two
switches in repository Settings → Security → Code security (the exact navigation
can vary). A committed `dependabot.yml` does not activate missing account settings.
Do not enable branch protection as part of this check.

## Refreshing image sources locally

Release-branch sources are recorded in `resources/mediawiki/extensions.sources`.
The image records the resolved source commits in
`/usr/local/share/mediawiki-extension-commits`. To invalidate the clone layer for
a deliberate local refresh:

```bash
docker build --build-arg MW_EXTENSION_REFRESH="$(date -u +%s)" resources/mediawiki
```

CI/release builds invalidate this layer as part of their build identity. Source
strategy, update windows and bot ownership are maintainer concerns; keep them out
of the end-user README. The reviewed local patches are listed in [patches](patches.md).
