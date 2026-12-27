# Repository Standard v1: MediaWiki profile

Reviewed on 2026-12-27 against the shared `REPOSITORY-STANDARD-v1.md` dated
2026-11-14, maintained outside this repository under `/GIT/` (local checkouts may
use a different parent directory). This profile covers `mediawiki-custom` and
`memcachephp` on `linux/amd64` and `linux/arm64`. It records verified behavior and
open requirements; it is not a blanket claim of complete conformity.

## Review by standard area

| Standard area | Repository status and evidence |
| --- | --- |
| Layout and build contexts | Image inputs are self-contained under `resources/mediawiki` and `resources/memcachephp`, each with a Dockerfile and `.dockerignore`. Operator templates remain outside image contexts; private runtime files are ignored. The secrets overlay no longer grants the database-root credential to MediaWiki, whose installer uses the application DB account. See [layout](repository-structure.md). |
| README and English documentation | README follows the user journey: features, requirements/compatibility, full installation, local build, optional features, configuration/operation, checks, help, support and license. Bot schedules, source-patch internals and release automation live under docs. No advanced operating feature was removed. |
| Setup and Compose | Shared base plus explicit setup/config/dev/local/secrets overlays. The local example preserves commented short-syntax directory mounts and existing monitoring labels. The documented custom-directory route uses `MW_CONFIG_FILE` and omits the standard-path config overlay; it neither copies settings nor keeps setup enabled. Offline parity/profile/secret tests and isolated fresh-install/restart handovers cover this. |
| Local checks | Shared `linter-check.sh`, `test-check.sh` and `e2e-check.sh` locate the checkout root. Checksummed pinned tools, Ruff and offline behavior tests are reused in CI. Documentation now matches the manifest versions. See [development](development.md). |
| Change planning | Shared/unknown runtime changes require the complete stack; docs skip application builds. Both current-source images are built once per architecture and reused for E2E and scanning. `CI required` checks expected results, including skips/failures. |
| Trivy | Full JSON/SARIF, advisory HIGH output and a separate fixable CRITICAL gate are implemented and covered by behavior tests. Reports are retained seven days, including after failure. CI and releases scan immutable tested own-image IDs on both architectures. Weekly release refreshes provide periodic rescans of released images. See [CI](ci.md). |
| Releases | Exact default-branch commit CI gate, bounded waiting, immutable reuse, no rebuild after validation, verified platform receipts, controlled alias promotion and English release notes are implemented and tested. No release/tag was created by this review. See [releases](releases.md). |
| Dependency updates | Schedules, minimum age, three-PR limit, explicit Supercronic minor/patch automerge and manual majors are configured and tested. `platformAutomerge=false` deliberately lets Renovate merge; GitHub's disabled native automerge is not by itself a configuration error. App installation/Dependabot activation still need account-side verification. See [dependency policy](dependencies.md). |
| GitHub metadata | English issue/PR templates, MIT license, repository-specific security policy and `.github/FUNDING.yml` with `buy_me_a_coffee: alaub81` are present. Default branch is `main`; the repository is public. Branch protection remains deferred by the shared standard and was not enabled. |
| Secret scanning | A required independent CI job scans changed commits on PRs/main pushes. A monthly/manual workflow scans all reachable history, including merge changes. Both use the same checksummed Gitleaks and shared local command; only metadata evidence is retained for seven days. Narrow fixture exceptions retain genuine historical findings as failures. Local functional verification is complete; hosted execution follows commit/push. See [secret scanning](secret-scanning.md). |
| Container privilege/read-only defaults | **Documented SOLL deviation:** Apache/PHP configuration, volume preparation and Supercronic startup currently require a writable root-owned startup process; PHP workers and scheduled PHP jobs run as `www-data`. The automatic schema updater still runs as root. The current images do not enforce a fully read-only root filesystem. |

## Current source-patch decision

The four extension patches remain necessary with the selected sources, including
the latest Wanda master. The MediaWiki 1.47.1-only Guzzle workaround was removed
because official 1.47.2 requirements and installed Guzzle both equal 7.19.1. The
build still checks Composer consistency. The [patch review](patches.md) links the
exact upstream commits and separates bug fixes from the local retrieval option.

## Verification and availability limits

- Fresh images were built with refreshed extension sources. The full 35-step E2E
  suite, MemcachePHP security checks and the setup-to-normal local-override
  handover passed in isolated projects. Fresh installation and handover also
  passed with file-backed secrets, including verification that MediaWiki cannot
  read the database-root secret. The handover deliberately retains a
  conflicting old settings file and proves it is neither loaded nor overwritten.
  The selected custom-directory configuration remains writable as requested;
  existing private local overlays are not rewritten.
- The private-wiki RelatedArticles regression demonstrates that a credentialed
  thumbnail query works and the upstream wildcard-origin request loses read
  access. UTF-8, Codex icons and semantic snippets retain their runtime tests.
- The local run uses the host architecture and amd64 emulation for OpenSearch.
  New native amd64/arm64 CI and image scans are required after these changes are
  committed; earlier CI is not evidence for an uncommitted revision.
- The latest published project release inspected was `v1.46.20` (2026-12-23),
  predating this 1.47 source tree. README distinguishes source-tree instructions
  from available release images and supplies a complete local-build route.
- Older published images can still contain the antivirus boolean generator bug;
  the current source generates `null` and the disabled-ClamAV setup lifecycle is
  tested. The [installation guide](installation.md#older-published-images)
  retains the targeted old-image workaround.
- Production backup/restore and a paid external Wanda provider are operator
  checks; isolated fake-provider E2E does not certify either of them.

## Follow-up ownership and review dates

These entries record remaining work, not approved exceptions to MUST requirements.

| Item | Owner | Review by | Next action |
| --- | --- | --- | --- |
| Historical secret findings and hosted scan execution | `alaub81` | 2027-01-10 | Confirm CI after push and the monthly/manual workflow; verify affected deployments and handle exposed historical keys separately. Real findings remain failures. |
| Account-side Dependabot and Mend activation | `alaub81` | 2027-01-10 | Verify the actual installed app access and security-update settings; repository YAML alone is not proof. |
| Root startup, root schema updater and writable root filesystem | `alaub81` | 2027-03-27 | Rework privilege separation/write paths and prove install, update, cron, uploads and restarts before tightening defaults. |
| Remaining application backlog | `alaub81` | 2027-03-27 | Review unsafe Cirrus bootstrap, ineffective custom build arguments and other [historical items](../notices_and_todos.md). |

Historical migration records remain available in Git. Documentation and code
comments are English; localized wiki product text and user-selected languages
are intentionally retained.
