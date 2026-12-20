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
| MediaWiki extensions | All 16 commits in `resources/mediawiki/extensions.lock`; `git-refs` tracks the named branch and updates only its digest. Separate PRs, manual merge, full stack CI on both architectures. |
| Supercronic | Download URL in `resources/mediawiki/Dockerfile`; covers both target architectures. |
| Base images | Renovate reads the Dockerfile `FROM` references. |
| Compose service images | Each dependency PR updates the fallback in `compose.yml` and `compose.setup.yml` and the matching values in `.env.example` and `.env.secrets`. CI checks all four declarations and runs the stack on amd64 and arm64 using the same Compose defaults. |
| MediaWiki | Remains on the tested `1.46` line; moving to another line requires a compatibility review and a configuration change. |
| MariaDB | Renovate reads the numeric tags published with the official `lts` alias. The tag catalog has no release timestamps, so the three-day release delay does not apply to this lookup. |
| CirrusSearch OpenSearch | Remains on Wikimedia's `v1.3.x-build` images. Releases without a registry timestamp can enter review without the three-day delay. |
| Wanda Elasticsearch | Remains on `8.19.x`. Releases without a registry timestamp can enter review without the three-day delay. |
| ClamAV and Memcached | Track numbered Debian ClamAV images and numbered Memcached Alpine images. |
| Published project images | This repository's own image references are excluded from Renovate to avoid release/update loops. Update their release line deliberately. |

Docker packages are otherwise separate, so unrelated services do not share one
large update PR. Major updates require manual review; majors outside the explicit
compatibility ranges are not proposed until the range is changed deliberately.
Do not interpret a quiet dashboard as proof that every upstream major is allowed.
Values set in a local `.env` take precedence over the tested Compose defaults.
Leave a service's version variable unset to follow the default from the checkout.
The `.env.example` image versions are commented by default. Keep the
`# renovate:` annotations so Renovate can identify the image for each
third-party version and update its example value in the same PR.

Version tags can still receive replacement digests from their publishers.
Image refreshes and [Trivy gates](ci.md#vulnerability-evidence-and-gate) remain necessary. Dependabot
also cannot repair every package vulnerability inside a container image; its
security coverage depends on supported ecosystems and available dependency alerts.
Extension commits are pinned in `resources/mediawiki/extensions.lock`. Each row
contains the extension directory, repository URL, tracked branch and full commit
SHA. The Dockerfile retains it at `/usr/local/share/mediawiki-extensions.lock` in the
image and fails if a requested extension has no pin.
Keep the 13 release-branch extensions on `REL1_46` until a deliberate MediaWiki
compatibility review. ExternalData and Wanda track `master`; RottenLinks tracks
`main`. Renovate updates the commit digest on that same branch, without switching
release lines. The manifest is inside the MediaWiki build context, so a digest
change invalidates the clone layer and triggers the full amd64/arm64 stack CI.

The `git-refs` datasource has no release timestamps, so extension commits use
`minimumReleaseAgeBehaviour: timestamp-optional` and do not wait three days.
The Monday window and concurrent-PR limit still apply. Extension updates require
manual merging. Review functional changes and upstream compatibility even when
the extension's displayed version is unchanged. The build checks the RelatedArticles,
Wanda and CirrusSearch patches: conflicts fail the build, while corrections already
present upstream produce the existing redundant-patch warning.

These Git pins do not provide Dependabot security-alert coverage for extension
source. Review upstream security notices as well as Renovate commit PRs.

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
