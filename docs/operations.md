# Operations and recovery

## Updates

Preserve the Compose project name, database/upload volumes, credentials and
private `LocalSettings.php` when changing images. Back up first, read the release
notes and the [production migration notes](upgrading.md),
then test the same upgrade against a separate restored instance. Review extension
and search-backend compatibility before changing the MediaWiki release line.
An image rollback alone does not undo database schema changes.

Automatic schema updates are disabled in the public templates. Perform planned
schema migrations explicitly, with the correct mounted configuration and user,
after reviewing the relevant release's instructions. Do not run the fresh-wiki
installer against a populated database.

## Backups

A recoverable backup needs all of the following from the same maintenance window:

- A consistent MariaDB dump of the wiki database, including required database
  objects. Use a supported MariaDB backup/dump tool and the configured credentials;
  protect the dump as sensitive data.
- Uploaded files from the MediaWiki images volume.
- The private `LocalSettings.php`, environment/secret files and local Compose
  overrides, stored securely outside Git. Record the project name and image tags
  or digests so recovery uses the intended versions.
- Any additional operator-managed data and the configuration needed to rebuild
  search indexes. Search indexes alone are not a substitute for the wiki database.

Coordinate writes or use an appropriate maintenance window for a consistent
database/upload snapshot. Copying live MariaDB volume files is not a validated
logical backup. Do not include private backups in issues or CI artifacts.

## Restore verification

Restore into a separate Compose project with separate ports and volumes first.
Restore the database and matching uploads, provide the private configuration with
container-readable permissions, and use the recorded compatible image versions.
Verify a page, login, an uploaded file, a database-backed API request and search.
Rebuild CirrusSearch indexes when required using the README's
[indexing procedure](../README.md#building-the-cirrussearch-index).

Only switch production after the restored instance has been checked. Keep the
previous backup and a documented way back. Never use `docker compose down -v` on
a live wiki as an update or recovery step. This repository's isolated E2E tests
do not prove that an operator's production backup is restorable.

For normal checks and diagnostics, use the README's
[scheduled jobs](../README.md#scheduled-jobs),
[persistent volumes](../README.md#persistent-volumes) and
[troubleshooting](../README.md#troubleshooting) sections.

## Image startup

Both application images configure Apache's internal default `ServerName` as
`localhost`. Public wiki URLs remain configured through the existing MediaWiki
settings; request-based Apache redirects still use the request host and port.
Apache remains PID 1, and its background Supercronic starts with `-no-reap`
because it is not the container init process. This avoids the startup warnings
without filtering stderr or reducing the logging level.

References: [Apache ServerName](https://httpd.apache.org/docs/2.4/mod/core.html#servername)
and the [Supercronic option definition](https://github.com/aptible/supercronic/blob/v0.2.52/main.go).

## Resource planning

Historical measurements before Wanda 4 (with a separate Elasticsearch service) on a Docker Desktop VM with 7.75 GiB allocated (27 September 2026, `docker stats`, roughly four seconds between samples):

| Profile | Containers | Highest sampled total | Observation |
| --- | ---: | ---: | --- |
| Core services, optional profiles disabled | 5 | 1.57 GiB | Two minutes, including startup from a stopped stack |
| Former full stack (`clamav,elasticsearch`) | 7 | 3.61 GiB | Four minutes, adding the optional services to the running core stack |

An earlier full-stack snapshot showed 4.07 GiB (ClamAV 0.99 GiB, Elasticsearch 1.26 GiB, OpenSearch 1.44 GiB, other services 0.39 GiB). Each measured profile answered 120 read-only API requests (site information, search, recent changes) successfully. A bounded search-index update processed only one page, and the MediaWiki database updater found no pending schema changes. At the end of the full-profile run, cgroup swap usage was zero and no container had been OOM-killed or restarted. These short runs on a nearly empty wiki do not establish minimum RAM or worst-case peaks. Leave room for larger indexes and maintenance jobs and, on Docker Desktop, allocate the memory to the Docker VM.
