# Automated secret scanning

CI scans every changed commit on pull requests and pushes to `main`, including
merge changes. The independent job runs even for documentation-only changes;
`CI required` fails if it fails or is skipped. Release gating uses that same CI
result. No production credentials or write permissions are needed.

The separate `Secret scan (complete history)` workflow runs on the first day of
each month at **04:17 UTC** and can be dispatched manually. It fetches complete
branch/tag history and scans all reachable refs, including merge changes. It
does not build images or change the wiki. GitHub schedules can be delayed; check
workflow activity rather than assuming an exact execution time.

## Shared local commands

Run from the checkout root with Git, Python 3.10+ and network access for the
initial tool download:

```bash
# Replace BASE_SHA and HEAD_SHA with full hexadecimal commit IDs.
./tests/secret-check.sh --mode changes --base BASE_SHA --head HEAD_SHA
./tests/secret-check.sh --mode history
```

The shared installer downloads native **Gitleaks 8.30.1**, verifies its per-platform
SHA-256 checksum from `lint-tools.json` and checks the executable version. The
existing dependency manager tracks its version and checksums together. The same
script and configuration run locally and in Actions; no hosted scanner license
or repository token is passed to the scanner.

Changes mode scans `base..head`; `head` defaults to the current commit. A zero
base, as on an initial push, scans all reachable history. Missing/invalid bases,
shallow checkouts, scanner/configuration errors, timeouts, missing reports and
inconsistent results fail closed. Fetch the requested commits and complete
history before retrying. These commands scan **committed history**, not uncommitted
edits or private working files such as `.env` and `compose.local.yml`.

Exit codes are `0` for a completed clean scan, `1` for findings and `2` for a
technical failure. Tool-download failures also fail the command.

## Evidence and exceptions

Gitleaks runs with full redaction and private temporary reports. Its stdout and
stderr are captured and never forwarded. The temporary raw report is deleted;
the exported report contains only status, scope and finding locations
(rule/file/line/commit), never `Match`, `Secret`, commit messages or author fields.
Local reports default to the ignored `.test-reports/secrets/report.json` with
mode `0600`. CI retains only the metadata report for seven days, including after
a failed scan. Installer failures still fail CI even if no scan report exists.

`.gitleaks.toml` extends the complete upstream rules and allows only an exact
unusable OATH placeholder in the two public environment templates, plus an exact
disposable database password in `tests/e2e.env`. A real key in those same paths
is still detected. `.gitleaksignore` lists exact historical fingerprints for
reviewed public fixtures, placeholders and variable-based curl healthchecks.
Equivalent findings introduced by merge commits were compared against the same
previously reviewed lines. There are no whole-directory, whole-commit or genuine
wiki-key exclusions. Inline `gitleaks:allow` comments are ignored by the scanner.
Exception ownership and the next review date are recorded next to the entries.

The initial full-history run still reports genuine historical wiki-key findings
and **fails intentionally**. No real finding was baselined merely to obtain a
green workflow. Inspect the ignored private review evidence, verify whether old
keys are deployed and rotate affected deployments separately before deciding how
to handle historical exposure. Enabling automation neither revokes old keys nor
rewrites Git history. Do not copy secret values into issues, logs or reports.

The offline suite uses the real pinned scanner on disposable Git repositories
to verify removed-secret detection, history/changed-range scope, merge changes,
narrow exceptions, private output and technical failures. See the
[development guide](development.md) for all shared checks and
[upstream Gitleaks documentation](https://github.com/gitleaks/gitleaks) for the
scanner's Git mode, redaction and fingerprint format.
