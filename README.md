# LHlab wiki — MediaWiki Docker Stack

Run a MediaWiki wiki with full-text search, uploads, caching and optional antivirus
and AI assistance. This repository provides the MediaWiki and MemcachePHP images
and a shared Docker Compose stack for installation, local builds and operation.

## Included services

- **MediaWiki 1.47.2** with Apache and PHP
- **MariaDB 12.3 LTS** as the database
- **OpenSearch 3.8.0** as the CirrusSearch backend
- **CirrusSearch** and **Elastica** from the MediaWiki `REL1_47` branches
- **Memcached** and the MemcachePHP administration UI
- **ClamAV** for upload scanning (optional `clamav` profile)
- **Wanda 4.0.0** shares OpenSearch with CirrusSearch and uses its own vector index
- **Supercronic** for MediaWiki jobs, sitemap generation, RottenLinks, and search-index maintenance

OpenSearch runs only on the internal Docker network and is not exposed publicly.
ClamAV and Wanda are disabled in the public environment templates. ClamAV needs both its Compose profile and application flag; Wanda uses its
application flag without an additional profile. See [ClamAV](#clamav)
and [Wanda and OpenSearch](#wanda-and-opensearch).

## Included MediaWiki extensions

The custom Dockerfile adds the following 16 extensions to the MediaWiki base
image. The list was checked against `resources/mediawiki/Dockerfile` and the
extensions present in the custom image:

- Lockdown
- Description2
- RelatedArticles
- MobileFrontend
- Elastica
- CirrusSearch
- ExternalData
- HitCounters
- TopTenPages
- RottenLinks
- intersection (DynamicPageList)
- WikiCategoryTagCloud
- CookieConsent
- WikiSEO
- Wanda
- WandaScore

`intersection` is the extension directory and load identifier; its displayed
extension name is **DynamicPageList**. It is one extension, not two.

### Extension activation and skins

Files present in the image are not automatically active in every wiki. The
example `LocalSettings.php` loads the additional extensions listed above other than
Wanda/WandaScore; those two are conditional on `MW_WANDA_ENABLED=true`.
For fresh installation, an empty `MW_ACTIVE_EXTENSIONS` in the setup settings
selects all installed extensions except Wanda/WandaScore. A nonempty value
selects a space-separated list for the installer. Existing wikis retain the
extensions enabled in their own settings.

The custom Dockerfile currently installs no additional skins (`MW_INSTALL_SKINS`
is empty).

To see the extensions actually loaded by a running wiki, visit `Special:Version`
or query its API (authentication may be required for a private wiki):

```text
/api.php?action=query&meta=siteinfo&siprop=extensions&format=json
```

## Requirements

- Docker Engine
- Docker Compose 2.24.4 or newer
- Plan for about 3 GiB of memory available to Docker for the core services, or about 6 GiB with optional ClamAV and Wanda indexing. These are provisional capacity guidelines, not measured peak requirements.
- An amd64 host or amd64 container emulation for the Wikimedia OpenSearch image
- On Linux, configure `vm.max_map_count=262144` for OpenSearch; follow the
  [host preparation guide](https://docs.opensearch.org/latest/install-and-configure/install-opensearch/docker/#linux-settings).

Memory requirements depend on wiki size, traffic and indexing. See the
[resource-planning notes](docs/operations.md#resource-planning) for earlier measurements.

The application images support `linux/amd64` and `linux/arm64`; the Wikimedia
OpenSearch dependency uses amd64, including emulation on an arm64 host.

## Important compatibility information

The default backend is Wikimedia OpenSearch `v3.8.0-6`, with its matching search
plugins, on the existing **`data_osdata`** volume name. **When upgrading an existing OpenSearch 1.3 deployment, stop writers,
delete/recreate only that search volume and rebuild CirrusSearch and Wanda** using the [migration procedure](docs/opensearch3-migration.md).
The old 1.3 data files cannot be reused by 3.x. All indexes in the volume are lost
when it is cleared; keep a search backup if exact rollback is required. Database
and upload mounts stay the same. See the [Parsoid compatibility audit](docs/parsoid-opensearch-compatibility.md)
for extension coverage and limitations.

This stack uses the Wikimedia OpenSearch image containing the search plugins expected by CirrusSearch:

```text
docker-registry.wikimedia.org/repos/search-platform/cirrussearch-opensearch-image:v3.8.0-6
```

The image is primarily intended for `linux/amd64`. On Apple Silicon, Docker may require amd64 emulation or a locally built Wikimedia OpenSearch image.

See the [1.47 upgrade checklist](docs/upgrading.md#production-upgrade-from-146x-to-147) before
upgrading an existing wiki, especially the new Parsoid default.


These instructions describe the **MediaWiki 1.47.2 source tree**. Published project
images must come from a release that includes these changes; `main` can be ahead
of the [published releases](https://github.com/alaub81/mediawiki/releases).
Until a matching release is available, use [local builds](#build-and-run-locally).
A new installation starts with empty search storage; no volume deletion is needed.

## Quick start

This path creates a **new wiki** using matching published project images. For an
existing database, preserve its configuration, credentials and volumes and use
[updates and migrations](#updates-and-migrations). Run all commands from the
repository root. The [installation guide](docs/installation.md) covers alternative
installers, password files and older-image workarounds.

### 1. Prepare private configuration and credentials

```bash
git clone https://github.com/alaub81/mediawiki.git
cd mediawiki
cp .env.example .env
cp .env.mwsetup.example .env.mwsetup
chmod 600 .env .env.mwsetup
```

Generate **four independent passwords** and **one independent OATH encryption
key**. Run each command separately and copy its output into the indicated field:

```bash
# .env: MARIADB_ROOT_PASSWORD — database administration
openssl rand -hex 32
# .env: MARIADB_PASSWORD — the wiki's database login
openssl rand -hex 32
# .env: MEMCACHEPHP_ADMIN_PASS — cache administration UI
openssl rand -hex 32
# .env.mwsetup: MW_ADMIN_PASS — initial wiki administrator
openssl rand -hex 32
# .env: MW_OATH_SECRET_KEY — key for OATHAuth
openssl rand -hex 32
```

Do not reuse passwords or commit the private files. The installer generates the
wiki's separate secret and upgrade keys. In `.env.mwsetup`, also review
`MW_LANG`, `MW_ADMIN_USER` and `MW_ACTIVE_EXTENSIONS`. In `.env`, select:

```dotenv
COMPOSE_FILE=compose.yml:compose.setup.yml
MW_HTTP_PORT=8080
MW_SERVER_URL=http://localhost:8080
MW_AUTO_UPDATE=false
COMPOSE_PROFILES=
CLAMAV_ENABLED=false
MW_WANDA_ENABLED=false
```

Keep the template's database name/user, or set your own consistent values. Set
`MW_VERSION` and `MEMCACHEPHP_VERSION` together when selecting a specific
published **project** release. These are not Docker Hub's base-image tags.
The host port is published on host interfaces by default; use a reverse proxy
with HTTPS before sending credentials over an untrusted network.

### 2. Start the services and install the wiki

Create a writable directory for the generated settings and give the container's
PHP user access to this directory only:

```bash
mkdir -p data/mediawiki/conf/mw_local_settings
docker compose pull
docker compose run --rm --no-deps --user root --entrypoint sh mediawiki \
  -c 'chown www-data:www-data /var/www/html/conf && chmod 750 /var/www/html/conf'
docker compose up -d
docker compose exec -T -u www-data mediawiki /usr/local/bin/mw-default-setup.sh
docker compose up -d --wait --wait-timeout 180
```

The installer is explicit: starting Compose does not install a database. Expect
`Installation/Update done`, healthy services and a working wiki at
`http://localhost:8080`. It generates
`data/mediawiki/conf/mw_local_settings/LocalSettings.php` and initializes
CirrusSearch. Setup mode suppresses automatic updates and background maintenance.
For the precise antivirus configuration error in older published images, use the
[targeted workaround](docs/installation.md#older-published-images), then finish
the installation before continuing.

### 3. Use the generated settings in normal operation

Keep the generated file where it is. Copy the local overlay example only if you
do not already have a personal file:

```bash
cp -n compose.local.yml.example compose.local.yml
docker compose stop mediawiki
```

In `compose.local.yml`, enable the custom configuration environment and directory
mount. Preserve your existing labels and other overrides:

```yaml
services:
  mediawiki:
    environment:
      MW_CONFIG_FILE: ${MW_CONFIG_FILE}
    volumes:
      - ./data/mediawiki/conf/mw_local_settings:/var/www/html/conf/:rw
```

The template keeps these mounts commented until you choose them. Set the path
and replace the active `COMPOSE_FILE` assignment in `.env` with:

```dotenv
MW_CONFIG_FILE=/var/www/html/conf/LocalSettings.php
COMPOSE_FILE=compose.yml:compose.local.yml
```

This directory-based route omits `compose.config.yml`, whose standard-path file
mount is unnecessary here. `MW_CONFIG_FILE` selects the generated settings for
web requests and maintenance. No settings file is copied or overwritten. The
configuration directory remains writable as selected by the `:rw` mount.

```bash
docker compose up -d --wait --wait-timeout 180
docker compose ps
curl -fsS 'http://localhost:8080/api.php?action=query&meta=siteinfo&format=json'
```

Expect healthy services and JSON containing `query`. Log in with the administrator
from `.env.mwsetup`; create a page, upload an image and check search. Normal mode
no longer loads `.env.mwsetup`; store it securely or remove it after installation.
The default MediaWiki access policy permits anonymous reading and editing unless
you explicitly [restrict access](docs/installation.md#access-policy).

For an **existing settings file** at `data/mediawiki/conf/LocalSettings.php`, use
`COMPOSE_FILE=compose.yml:compose.config.yml` and keep its existing keys and
credentials. A preconfigured file with an empty database needs
[`installPreConfigured`](docs/installation.md#preconfigured-example-and-browser-installer-alternatives),
not just `MW_AUTO_UPDATE=true`.

## Build and run locally

Local builds use the same services, credentials and volumes as published images.
First prepare `.env` and `.env.mwsetup` as in the Quick start. For a new local wiki:

```dotenv
COMPOSE_FILE=compose.yml:compose.setup.yml:compose.dev.yml
```

```bash
docker compose build --pull
mkdir -p data/mediawiki/conf/mw_local_settings
docker compose run --rm --no-deps --user root --entrypoint sh mediawiki \
  -c 'chown www-data:www-data /var/www/html/conf && chmod 750 /var/www/html/conf'
docker compose up -d
docker compose exec -T -u www-data mediawiki /usr/local/bin/mw-default-setup.sh
```

Then perform [Quick start step 3](#3-use-the-generated-settings-in-normal-operation),
keeping `compose.dev.yml` before the local override:

```dotenv
COMPOSE_FILE=compose.yml:compose.dev.yml:compose.local.yml
```

For an existing wiki at the normal host configuration path, omit the local
override and select `compose.yml:compose.config.yml:compose.dev.yml`. Build and
verify the selected stack with:

```bash
docker compose up -d --build --wait --wait-timeout 180
docker compose ps
docker compose logs --tail 100 mediawiki
```

Extension/skin build arguments in the existing overlays are not wired into the
Dockerfile yet; the installed lists are fixed in the image source. See the
[customization limitation](docs/development.md#image-customization-limit).

`compose.dev.yml` builds `resources/mediawiki` and `resources/memcachephp` into
`mediawiki-custom:local` and `memcachephp:local`. It is an overlay, not a standalone
stack, and does not run the installer. To return to matching published images,
remove `:compose.dev.yml` and recreate the services. Preserve your Compose project
and named volumes. See [Compose modes](docs/compose-modes.md) for private overlays,
secrets and the [local installation procedure](docs/installation.md#local-setup-variant).

## ClamAV

Enable the Compose profile and MediaWiki integration:

```dotenv
COMPOSE_PROFILES=clamav
CLAMAV_ENABLED=true
CLAMAV_HOST=clamav
CLAMAV_PORT=3310
```

Disable both the profile and `CLAMAV_ENABLED` if ClamAV is not required.

## Wanda and OpenSearch

Wanda 4.0.0 and WandaScore are installed in the image but loaded conditionally by
example and setup-generated settings. They share the OpenSearch 3.8.0
service with CirrusSearch; no additional Compose profile or search service is needed:

```dotenv
MW_WANDA_ENABLED=true
MW_WANDA_OPENAI_API_key=replace-with-your-own-api-key
MW_OPENSEARCH_URL=http://opensearch:9200
```

The `.env` key's spelling above matches the public template; Compose passes it
into the container as `MW_WANDA_OPENAI_API_KEY`. The password-file alternative
is described under [Use password files with Docker Compose](#use-password-files-with-docker-compose).
Keep OpenSearch internal. Wanda requires the `opensearch-knn` plugin, which is
included in the configured Wikimedia `v3.8.0-6` image. Verify it after changing
the image with:

```bash
docker compose exec -T opensearch bin/opensearch-plugin list
```

The settings use `$wgWandaSearchEngineUrl` from `MW_OPENSEARCH_URL` and give Wanda
its own index, separate from CirrusSearch:

```php
$wgWandaSearchEngineUrl = getenv( 'MW_OPENSEARCH_URL' ) ?: 'http://opensearch:9200';
$wgWandaSearchEngineIndex = 'wanda_' . strtolower( $wgDBname );
```

Each wiki sharing the server must use a unique Wanda index name. CirrusSearch's
existing index cannot provide Wanda's embeddings. The example settings disable
automatic full reindexing; run the initial index deliberately:

```bash
docker compose exec -T -u www-data mediawiki \
  php maintenance/run.php extensions/Wanda/maintenance/ReindexAllPages.php
```

This queues jobs for the existing job runner. Embedding requests use your configured
provider and may incur costs. Monitor OpenSearch memory during indexing; CirrusSearch
and Wanda now share its heap and CPU. Use the Wikimedia image with its search
plugins. The default is Wikimedia `v3.8.0-6`; existing 1.3 deployments need the
[OpenSearch 3 migration](docs/opensearch3-migration.md), including deletion/recreation of `data_osdata` under the same name and both
search-index rebuilds.

### Pages in the chat context

By default Wanda answers from at most 3 pages and drops pages that only one of its
two searches (vector or keyword) has found. The image adds settings for questions
that need more pages, such as "which partners offer ...":

```php
$wgWandaSearchCandidates = 30;          // hits per search before namespace/read filtering (default 10)
$wgWandaContextPages = 8;               // pages given to the model (default 3)
$wgWandaContextMinScoreFraction = 0.4;  // below 0.5 also keeps pages found by one search (default 0.55)
$wgWandaMaxContextChars = 100000;       // bytes for all pages together (Wanda default 10000)
```

If the pages do not fit, the longest ones are shortened. More pages mean more input
tokens per question.

### Upgrading from Wanda 3

Rebuild the MediaWiki image with the new Wanda pin before enabling Wanda 4. In an
existing mounted `LocalSettings.php`, replace Wanda's Elasticsearch URL with the
OpenSearch settings above. Updating environment variables alone does not rewrite
that file. Remove `elasticsearch` from `COMPOSE_PROFILES`, and remove obsolete
`MW_ELASTICSEARCH_URL`, `ELASTICSEARCH_VERSION` and `ELASTICSEARCH_HEAP_*` settings
and any local Compose overrides for that service.

Run the Wanda reindex command to create its new OpenSearch index. Existing
CirrusSearch indexes and the current search volume stay in place when upgrading
only Wanda. A separate [OpenSearch 1.3-to-3 migration](docs/opensearch3-migration.md)
requires clearing/recreating the existing search volume; never reuse the 1.3 data
files in OpenSearch 3.
Wanda 4 cannot use the old Elasticsearch index. After successful verification,
remove the old Elasticsearch container if it still exists. Its former `data_esdata`
volume is no longer declared by Compose and is retained until you deliberately
remove it; never mount it into OpenSearch.

## OpenSearch configuration

The Compose configuration should use the following service definition:

```yaml
services:
  opensearch:
    platform: ${OPENSEARCH_PLATFORM:-linux/amd64}
    image: docker-registry.wikimedia.org/repos/search-platform/cirrussearch-opensearch-image:${OPENSEARCH_VERSION:-v3.8.0-6}
    restart: unless-stopped
    environment:
      - TZ=${TZ:-UTC}
      - discovery.type=single-node
      - bootstrap.memory_lock=true
      - OPENSEARCH_JAVA_OPTS=-Xms${OPENSEARCH_HEAP_MIN:-512m} -Xmx${OPENSEARCH_HEAP_MAX:-512m}
    volumes:
      - data_osdata:/usr/share/opensearch/data
    ulimits:
      memlock:
        soft: -1
        hard: -1
      nofile:
        soft: 65536
        hard: 65536
    healthcheck:
      test:
        - CMD-SHELL
        - curl -fsS 'http://localhost:9200/_cluster/health?wait_for_status=yellow'
      interval: 15s
      timeout: 10s
      retries: 20
      start_period: 60s
    networks:
      backend-nw:

volumes:
  data_osdata:
```

The correct heap variable is `OPENSEARCH_JAVA_OPTS`. `OS_JAVA_OPTS` is not used by OpenSearch.

The MediaWiki service must wait for OpenSearch and receive the internal URL:

```yaml
services:
  mediawiki:
    depends_on:
      opensearch:
        condition: service_healthy
    environment:
      MW_OPENSEARCH_URL: "${MW_OPENSEARCH_URL:-http://opensearch:9200}"
```

## Building the CirrusSearch index

On a fresh installation, `mw-default-setup.sh` builds the initial CirrusSearch index after the database update. The commands below rebuild an index manually, for example after a migration.

OpenSearch data cannot be reused directly from an Elasticsearch data volume. After migrating, create a fresh OpenSearch volume and rebuild the search index from MediaWiki.

### Verify OpenSearch

```bash
docker compose exec -T opensearch \
  curl -fsS http://localhost:9200/
```

With the default `v3.8.0-6` image tag, the response should report OpenSearch
3.8.0. If you deliberately selected another compatible tag, check that version.

List the installed plugins:

```bash
docker compose exec -T opensearch \
  sh -lc 'bin/opensearch-plugin list'
```

### Rebuild the complete index

```bash
docker compose exec -T -u www-data mediawiki \
  php maintenance/run.php update --quick

docker compose exec -T -u www-data mediawiki \
  php maintenance/run.php CirrusSearch:UpdateSearchIndexConfig --startOver

docker compose exec -T -u www-data mediawiki \
  php maintenance/run.php CirrusSearch:ForceSearchIndex

docker compose exec -T -u www-data mediawiki \
  php maintenance/run.php CirrusSearch:UpdateSuggesterIndex
```

Alternatively, use the bundled helper:

```bash
docker compose exec -T mediawiki \
  /usr/local/bin/generate-opensearch-index.sh
```

The `--startOver` command deletes and recreates only the CirrusSearch indexes. It does not delete MediaWiki database content or uploaded files.

### Verify the index

```bash
docker compose exec -T opensearch \
  curl -fsS 'http://localhost:9200/_cat/indices?v'
```

For the default database name, indexes or aliases beginning with the following value should appear:

```text
wikidb_content
```

Verify the configured MediaWiki search backend:

```bash
docker compose exec -T mediawiki sh -lc \
  'printf "%s\n" "echo \$wgSearchType, PHP_EOL;" | php maintenance/run.php eval'
```

The expected output is:

```text
CirrusSearch
```

## Migrating from Elasticsearch

1. Stop the current stack.
2. Replace the Elasticsearch service with the OpenSearch service.
3. Rename `MW_ES_URL` to `MW_OPENSEARCH_URL` and `ES_VERSION` to `OPENSEARCH_VERSION`.
4. Rename `ES_HEAP_MIN` and `ES_HEAP_MAX` to `OPENSEARCH_HEAP_MIN` and `OPENSEARCH_HEAP_MAX`.
5. Change `$wgCirrusSearchServers` from `elasticsearch` to `opensearch`.
6. Empty/recreate only the managed `data_osdata` search volume before starting OpenSearch 3; never reuse old Elasticsearch or OpenSearch 1.3 files.
7. Start OpenSearch and wait until its health status is yellow or green.
8. Rebuild the CirrusSearch indexes with `--startOver`.
9. Run the application and E2E tests.

The old Elasticsearch volume can remain untouched until the migration has been verified. Remove it only when it is no longer needed.

## Memcached and MemcachePHP

Example configuration:

```dotenv
MEMCACHED_CACHE_MB=32
MW_MEMCACHED_SERVERS=memcached:11211
MEMCACHEPHP_SERVERS=${MW_MEMCACHED_SERVERS}
MEMCACHEPHP_ADMIN_USER=admin
MEMCACHEPHP_ADMIN_PASS=change-this-password
MEMCACHEPHP_DATE_FORMAT=Y-m-d H:i:s
MEMCACHEPHP_GRAPH_SIZE=220
MEMCACHEPHP_MAX_ITEM_DUMP=100
```

The MemcachePHP UI is reverse-proxied through MediaWiki at:

```text
/memcacheui/
```

The UI requires Basic Auth. Deleting an item or flushing a server uses a POST form with a session CSRF token; old `op=5` and `op=6` GET links no longer perform these actions.

## Configuration and operation

Edit the ignored `.env` and recreate affected services after changing values;
`docker compose restart` does not apply new environment variables or mounts.
Public defaults and all supported variables are documented in
[`.env.example`](.env.example). Keep existing database credentials, project names
and private wiki keys during updates.

| File | Role |
| --- | --- |
| `compose.yml` | Shared services, networks and volumes |
| `compose.setup.yml` | First installation with writable generated settings |
| `compose.config.yml` | Normal read-only settings mount |
| `compose.dev.yml` | Local builds of both project images |
| `compose.local.yml` | Ignored personal overrides, including the generated settings mount |
| `compose.secrets.yml` | Password-file integration |

Select overlays with `COMPOSE_FILE` in `.env`. Explicit `-f` options override this
selection and must include the base and every required overlay. Keep your existing
`COMPOSE_PROJECT_NAME`/`-p`; `PROJECT_NAME` only controls bridge-interface names.
See [mode selection](docs/compose-modes.md) and [repository layout](docs/repository-structure.md).

### Debugging

Use `MW_DEBUG=true` temporarily for exception details, debug output and development
warnings. Turn it off afterwards because page output may expose internal details.
`MW_DEPRECATION_RELEASE_LIMIT` optionally limits deprecation warnings to a specified
MediaWiki release; empty means all. Recreate MediaWiki to apply changes:

```bash
docker compose up -d --no-deps --force-recreate mediawiki
```

## Use password files with Docker Compose

`compose.secrets.yml` mounts the five files from `./secrets/` and clears the known password environment values inherited from the base/setup configuration. Only the database receives its root password; MediaWiki receives its application/admin/optional provider secrets. It also changes the MariaDB health check to read the root password file. Copy `.env.secrets.example` to the Git-ignored `.env.secrets` for the remaining settings:

For a new deployment, copy the public placeholders to an ignored directory:

```bash
cp -n .env.secrets.example .env.secrets
chmod 600 .env.secrets
mkdir -p secrets
chmod 700 secrets
cp -n secrets_example/* secrets/
chmod 600 secrets/*
```

These permissions protect the host copies. On Linux, also arrange ownership or
ACLs so each mounted secret is readable by its consuming service user (including
MediaWiki's `www-data`), without making it world-readable. Compose file-backed
secrets inherit host-file permissions; `chmod 600` alone does not guarantee access
from a different container UID. Validate this before switching an existing wiki.

Replace `mariadb_root_password`, `mw_db_pass`, `mw_admin_pass` and
`memcachephp_admin_pass` with four independent password values. Provide a real
`mw_wanda_openai_api_key` only when enabling Wanda; the template is not a usable
API key. Keep these passwords/API credentials in `secrets/`. Set an independent
`MW_OATH_SECRET_KEY` in `.env.secrets` using `openssl rand -hex 32`.

For a **first installation**, select this in `.env.secrets`:

```dotenv
COMPOSE_FILE=compose.yml:compose.setup.yml:compose.secrets.yml
```

Follow the Quick start's setup steps, adding `--env-file .env.secrets` to every
`docker compose` command. Keep `.env.mwsetup` for the non-secret installer options;
its administrator password can stay empty because `mw_admin_pass` supplies it.
For a local build, insert `compose.dev.yml` before `compose.secrets.yml` and build
instead of pulling. After installation, create the local settings override as
described above and replace the active assignment with:

```dotenv
COMPOSE_FILE=compose.yml:compose.local.yml:compose.secrets.yml
MW_CONFIG_FILE=/var/www/html/conf/LocalSettings.php
```

For local builds, insert `compose.dev.yml` before `compose.local.yml`. For an
existing settings file in the normal location, use `compose.config.yml` instead
of `compose.local.yml`. Validate
and start with the selected environment file:

```bash
docker compose --env-file .env.secrets config --quiet
docker compose --env-file .env.secrets up -d
```

The overlay requires Docker Compose 2.24.4 or newer for `!override`. Include the appropriate `LocalSettings.php` mount through your deployment override or existing customized base file. Replace the example passwords and the placeholder OpenAI key in `./secrets/` before deployment. If the MariaDB data volume already exists, its stored passwords must match the secret files; changing the files does not change database accounts. The `.env.secrets.example` template has no active password assignments. With this overlay, inherited MediaWiki password values are replaced with empty strings and database/MemcachePHP password variables are removed even if supplied by an env file, but keeping them there is unnecessary and makes an accidental start without the overlay use those values.

## Scheduled jobs

Supercronic runs as root, but every PHP job switches to `www-data` (`runuser` in the cron
line or in the helper script). MediaWiki creates thumbnail directories under `images/thumb`
while it renders pages; created by root, Apache can no longer store thumbnails there and the
wiki shows "The thumbnail could not be saved to its destination". Run manual maintenance
commands the same way: `docker compose exec -u www-data mediawiki php maintenance/run.php …`.
If an older image already left root-owned files behind, repair them once:

```bash
docker compose exec mediawiki find /var/www/html/images ! -user www-data | head   # empty = fine
docker compose exec mediawiki chown -R www-data:www-data /var/www/html/images
```

### MediaWiki job queue

Enable periodic MediaWiki jobs with:

```dotenv
MW_JOBS_CRON=true
```

### CirrusSearch index maintenance

```dotenv
MW_CS_INDEX_UPDATE=true
MW_CS_INDEX_CRON=15 * * * *
MW_CS_INDEX_RUN_ON_START=true
MW_OPENSEARCH_URL=http://opensearch:9200
```

The index-maintenance script first checks whether the expected content and general aliases exist. Missing indexes are rebuilt before the suggester index is updated.

### Sitemap generation

```dotenv
MW_SITEMAP_GENERATION=true
MW_SITEMAP_CRON=20 */12 * * *
MW_SITEMAP_RUN_ON_START=true
MW_SITEMAP_IDENTIFIER=wiki
MW_SITEMAP_URLPATH=sitemap
MW_SITEMAP_SKIP_REDIRECTS=true
```

The generated sitemap index is available through `/sitemap.xml`.

### RottenLinks

```dotenv
MW_ROTTENLINKS_GENERATION=true
MW_ROTTENLINKS_CRON=30 */12 * * *
MW_ROTTENLINKS_RUN_ON_START=false
```

## Persistent volumes

- `data_db` stores the MariaDB database.
- `data_mw_images` stores uploaded MediaWiki files.
- `data_osdata` stores the CirrusSearch and Wanda OpenSearch 3 indexes.
- `clamav_db` stores ClamAV signatures.

The OpenSearch index is derived data and can be rebuilt from the MediaWiki database. Database and uploaded-file backups remain essential.
The live `LocalSettings.php` is a separate host-mounted file, not part of those
named volumes. Preserve it together with private environment/secret files and
deployment overrides; see [operations and recovery](docs/operations.md).

## Updates and migrations

Back up the database, uploads, private settings and local overrides before an
upgrade. Preserve the same Compose project and named volumes. Read the selected
project release notes, update the image selections, and use `MW_AUTO_UPDATE=true`
only for the controlled schema update. After it succeeds, return the value to
`false` and recreate MediaWiki. An image rollback does not roll back database
schema changes. Never run the fresh installer or `docker compose down -v` on an
existing wiki as an update step.

- [MediaWiki 1.46 → 1.47](docs/upgrading.md#production-upgrade-from-146x-to-147):
  review Parsoid, extensions, access rules and schema updates.
- [OpenSearch 1.3 → 3](docs/opensearch3-migration.md): reset only the existing search
  volume and rebuild CirrusSearch and Wanda during a maintenance window.
- [Earlier release migrations](docs/upgrading.md#production-upgrade-from-145x-to-146)
  cover renamed variables, MariaDB and former Elasticsearch storage.
- [Backup and restore verification](docs/operations.md) describes the data needed
  for recovery and a separate restore rehearsal.

## Development and checks

For source changes, run the shared local checks from the repository root:

```bash
./tests/linter-check.sh
./tests/test-check.sh
```

For image, setup, Compose or service-interaction changes, also run:

```bash
./tests/e2e-check.sh
```

The E2E suite uses its own disposable project and test data. Follow the
[development guide](docs/development.md#before-every-commit) for pinned tools and
required checks. Maintainer references for [image sources and patches](docs/patches.md),
[CI](docs/ci.md), [releases](docs/releases.md) and [dependency updates](docs/dependencies.md)
are separate from the operating instructions.

## Troubleshooting

### `Unknown filter type [truncate_norm]`

This usually indicates that CirrusSearch is connected to Elasticsearch or to a plain OpenSearch image without the expected Wikimedia search plugins.

Confirm that the configured image is:

```text
docker-registry.wikimedia.org/repos/search-platform/cirrussearch-opensearch-image:v3.8.0-6
```

Then recreate the OpenSearch container and rebuild the index.

### MediaWiki cannot resolve `opensearch`

Ensure both services use the same Docker network and that `LocalSettings.php` contains:

```php
$wgCirrusSearchServers = [ 'opensearch' ];
```

### OpenSearch ignores the configured heap size

The environment variable must be named `OPENSEARCH_JAVA_OPTS`:

```yaml
- OPENSEARCH_JAVA_OPTS=-Xms512m -Xmx512m
```

### CirrusSearch reports `Elastica\Client` as missing

Ensure that Elastica and CirrusSearch were installed from the MediaWiki 1.47 release branches and that their Composer dependencies were installed during the image build.

### Search results are empty after migration

Rebuild the index:

```bash
docker compose exec -T -u www-data mediawiki \
  php maintenance/run.php CirrusSearch:UpdateSearchIndexConfig --startOver

docker compose exec -T -u www-data mediawiki \
  php maintenance/run.php CirrusSearch:ForceSearchIndex
```

## Help and security

The [documentation index](docs/README.md) also links installation, backup/restore
guidance and the detailed operating guides.

For failures, start with the [troubleshooting examples](#troubleshooting) and
collect the image tag/commit, host architecture, Docker/Compose versions, enabled
profiles, service health and relevant sanitized logs. Open a
[bug report](https://github.com/alaub81/mediawiki/issues/new/choose) with those
facts. Do not attach `.env`, cookies, API keys, secret files or private wiki content.
Report suspected vulnerabilities privately according to [SECURITY.md](SECURITY.md).

## Security notes

- Never expose OpenSearch port 9200 directly to the internet.
- Keep the OpenSearch service on the internal backend network.
- Replace all example passwords before deployment.
- Prefer Docker secrets or another secret-management mechanism for production credentials.
- Back up the MariaDB database and MediaWiki uploads regularly.
- Pin production image versions instead of using floating `latest` tags.

## Support this project

If this project is useful to you, you can optionally
[support its maintenance on Buy Me a Coffee](https://www.buymeacoffee.com/alaub81).

## License

See [LICENSE](LICENSE) for repository licensing information. The included applications and extensions retain their respective licenses.


This is an independently maintained Docker setup; MediaWiki and the bundled
extensions remain upstream projects with their own licenses and credits.
