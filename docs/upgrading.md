# Upgrade and migration guide

Preserve the deployed project, settings, credentials and data. Match published
images to their release notes; the current main branch may be ahead of published
images. Always test against a separately restored wiki first.

## Production upgrade from 1.46.x to 1.47

The image now uses MediaWiki **1.47.2** and all ten release-branch extensions use
`REL1_47`. Independent extension releases and reviewed Wanda/WandaScore/RottenLinks
commits retain their existing versions. See the [upgrade review](mediawiki-1.47-upgrade.md)
for core changes, access rules and parser compatibility. Local source-patch
maintenance is documented separately in [the patch review](patches.md).

1. Back up the database, uploaded files and live `LocalSettings.php`. Keep the
   existing Compose project, database credentials and named volumes.
2. Stop MediaWiki for the maintenance window. Pull or build the new project
   images from this checkout. `MW_VERSION=1.47` selects the project's published
   `1.47` images only after a project release has published that alias; it is not
   the Docker Hub base-image tag. Use the local-build overlay to test unpublished
   changes. Select the matching MemcachePHP project release if explicitly pinned.
3. Review the existing settings against the [1.47 checklist](mediawiki-1.47-upgrade.md).
   Parsoid becomes the default parser. Test extension-generated content and, if
   needed, explicitly set `$wgUseParsoidParser = false;` in the live settings.
   If anonymous `createaccount` is disabled, explicitly disable `autocreateaccount`
   as well. Preserve site-specific access rules and secrets.
4. Recreate MediaWiki with `MW_AUTO_UPDATE=true` for a controlled startup. Verify
   the database updater succeeds before serving traffic. Recreating PHP also
   clears APCu from the previous release. Run the updater with Wanda/WandaScore
   enabled too if those extensions are used in production.
5. Rebuild CirrusSearch indexes with
   `docker compose --env-file .env exec -T mediawiki /usr/local/bin/generate-opensearch-index.sh`.
   This checkout now selects OpenSearch 3; clear/recreate the existing search volume first. If the
   existing deployment uses OpenSearch 1.3, follow the separate
   [OpenSearch 3 migration](opensearch3-migration.md) and rebuild Wanda too
   before reopening traffic.
6. Restore `MW_AUTO_UPDATE=false`, recreate MediaWiki and check `Special:Version`,
   login, page edits/rendering, extension tags, search, uploads, scheduled jobs and
   optional Wanda. Keep backups for database rollback; changing the image tag
   alone does not undo a schema migration.

## Production upgrade from 1.45.x to 1.46

These are the earlier migration notes. Current installations must additionally
follow the [OpenSearch 3 migration](opensearch3-migration.md); the old backend
version mentioned below is historical.

This checklist covers the changes since `v1.45.5`. Keep the existing production Compose project, database volume, uploaded files, and `LocalSettings.php`; do not replace the live settings file with the example or run `docker compose down -v`.

| Area | Change to review |
| --- | --- |
| Images | MediaWiki `1.45` → `1.46`; MariaDB `11.8` → `12.3` LTS; Supercronic `0.2.45` → `0.2.51` in the current Dockerfile. Pin the production image tags you intend to run. |
| Search | CirrusSearch now uses the Wikimedia OpenSearch image `v1.3.20-12` in that historical release. The current checkout uses 3.x and retains `data_osdata`; follow the separate search migration before starting it on existing storage. Rename `ES_VERSION` → `OPENSEARCH_VERSION`, `MW_ES_URL` → `MW_OPENSEARCH_URL`, and `ES_HEAP_MIN`/`ES_HEAP_MAX` → `OPENSEARCH_HEAP_MIN`/`OPENSEARCH_HEAP_MAX`. `OPENSEARCH_PLATFORM` defaults to `linux/amd64`. The old Elasticsearch volume is not an OpenSearch data volume. |
| Optional services | Wanda 4 shares OpenSearch with CirrusSearch. Set `MW_WANDA_ENABLED`, review `MW_OPENSEARCH_URL`, and reindex Wanda. Remove the former `elasticsearch` profile and service overrides. Keep `CLAMAV_ENABLED` and the `clamav` profile in sync. |
| Wiki configuration | `MW_SITENAME` and `MW_METANAMESPACE` can now supply site names. The example `LocalSettings.php` changed its database name from `wiki` to `wikidb`: retain the **actual production database name and credentials**. Review the new file-extension allowlist, searchable namespaces, and conditional Wanda configuration before merging settings. |
| Extensions | The image pins Wanda 4 and an updated RottenLinks commit, adds ExternalData, and no longer pins CookieConsent to its old commit. The example settings now load ExternalData and CheckUser. The image also applies a private-wiki RelatedArticles patch. Review the production extension list. |
| Maintenance and UI | `MW_CS_INDEX_CRON=15 * * * *` now runs at minute 15 each hour. MemcachePHP can read `MEMCACHEPHP_ADMIN_PASS_FILE` when a password file is mounted; its health check supports this too. |

Before upgrading, make verified backups of the MariaDB database, `data_mw_images`, and the live `LocalSettings.php`. The commands below assume the current Compose filenames and default deployment override. For a customized or older deployment, select the same files and project consistently as described in the [migration guide](repository-structure.md#compose-filename-migration). Perform the following steps during a maintenance window:

1. Stop MediaWiki while the old database is still running: `docker compose --env-file .env stop mediawiki`. Run `git pull` to get the new stack files.
2. Update the **existing** production `.env`, Compose configuration (`compose.yml` and your deployment overrides in the current layout), and mounted `LocalSettings.php` using their example files as references. Do not replace the live files wholesale: retain the actual database name, credentials, uploaded-file mounts, and other production settings. Set `MARIADB_VERSION=12.3` and the new OpenSearch variables, and point `$wgCirrusSearchServers` at `opensearch`. Changing MariaDB password variables does not change credentials in an existing database volume. Keep `MW_WANDA_ENABLED=false` until its API key and OpenSearch configuration are ready. If you use a nonstandard `MW_CONFIG_FILE`, pass it **into the container** and point it at the mounted file; merely placing it in `.env` is not enough with the example Compose file.
3. Pull the new images: `docker compose --env-file .env pull`.
4. If the old Elasticsearch search volume is no longer needed, stop and remove the container using it, identify the **exact** old project volume with `docker volume ls`, and remove only that volume with `docker volume rm <old-project>_data_esdata`. Never remove `data_db` or `data_mw_images`. Verify Wanda's new OpenSearch index before deleting its old Elasticsearch data. The old search volume can be retained until the migration has been verified.
5. Start only the new MariaDB image: `docker compose --env-file .env up -d database`. Once it is healthy, run `docker compose --env-file .env exec --user root database mariadb-upgrade --user=root --password` and enter the **existing** database root password at the prompt. Run `docker compose --env-file .env restart database` and verify its health with `docker compose --env-file .env ps`. The Compose file does not set `MARIADB_AUTO_UPGRADE`, so the system-table upgrade does not run automatically. See the [MariaDB upgrade guide](https://mariadb.com/docs/server/clients-and-utilities/deployment-tools/mariadb-upgrade).
6. Set `MW_AUTO_UPDATE=true` in `.env`, then start MediaWiki with `docker compose --env-file .env up -d mediawiki`. The entrypoint runs MediaWiki's `maintenance/run.php update` before Apache when it finds `LocalSettings.php`. Check `docker compose --env-file .env logs mediawiki` for a successful update. This MediaWiki schema update is separate from `mariadb-upgrade`; see the [MediaWiki updater documentation](https://www.mediawiki.org/wiki/Manual:Update.php).
7. Rebuild the CirrusSearch index once with `docker compose --env-file .env exec -T mediawiki /usr/local/bin/generate-opensearch-index.sh`. This recreates search indexes, not wiki pages. If enabling Wanda, configure a real API key and run its initial full reindex separately.
8. After the schema update and index rebuild succeed, set `MW_AUTO_UPDATE=false` in `.env` and apply it with `docker compose --env-file .env up -d --force-recreate mediawiki`. Check `Special:Version`, page reads and edits, uploads, search, scheduled jobs, and the health of MariaDB and OpenSearch before ending the maintenance window.

The [MediaWiki 1.46 upgrade notes](https://www.mediawiki.org/wiki/Release_notes/1.46) and [upgrade manual](https://www.mediawiki.org/wiki/Manual:Upgrading) cover core changes beyond this Docker stack.
