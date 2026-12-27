# Migrate to OpenSearch 3 by recreating the existing search volume

The normal and setup Compose files select Wikimedia
`cirrussearch-opensearch-image:v3.8.0-6` and keep the existing logical volume name
**`data_osdata`**. Keep the same Compose project so its physical Docker volume
name also stays the same. Before the first OpenSearch 3 start, remove the old
OpenSearch container and delete that search volume completely; Compose then
recreates it empty under the same name. Do not mount its old 1.3 files into 3.x.

This deletes **every index in that volume**, including CirrusSearch, Wanda and
any unrelated/custom indexes. Confirm that all needed data can be regenerated
or restored first. The wiki database and uploads are separate and must not be
removed. Wanda embeddings are generated again and can incur provider costs.
There is a search outage during reconstruction, and no retained-volume rollback.
Take a search snapshot/backup beforehand if a return to the exact old search
state is required. Back up the database, uploads and settings as usual.

No live search volume was deleted during this preparation.

## Before the maintenance window

Use the existing Compose project, private `.env`, secrets and personal overlays.
Do not replace `.env` with a template or change `COMPOSE_PROJECT_NAME`/`-p`.
Set `OPENSEARCH_VERSION=v3.8.0-6`; the local checkout's `.env` already selects it.
Review custom mounts or shared search services before applying this procedure.
The guarded commands below require a normal, Compose-managed named volume;
external volumes and bind mounts need a separately reviewed reset procedure.

Use the reviewed MediaWiki 1.47 project image, matching `REL1_47`
CirrusSearch/Elastica and Wanda 4 sources. Build or publish/pull that project image
using the normal release process. The host migration launcher bind-mounts its
helper read-only, so publishing an image just to obtain the helper is unnecessary.
An older extension implementation is not upgraded by mounting the helper.

Record the actual current search image, cluster UUID and mounted volume before
replacing the old container:

```bash
docker compose config --quiet
docker inspect "$(docker compose ps -a -q opensearch)" \
  --format '{{.Config.Image}}{{range .Mounts}}{{if eq .Destination "/usr/share/opensearch/data"}} volume={{.Name}} source={{.Source}}{{end}}{{end}}'
docker compose exec -T opensearch curl -fsS http://localhost:9200/
docker compose exec -T opensearch curl -fsS 'http://localhost:9200/_cat/indices?v'
docker compose config --format json | jq '.services.opensearch | {image, volumes}'
```

The target configuration must select `v3.8.0-6` and the same `data_osdata` mount.
Keep OpenSearch internal without a published port.

## Stop writers, delete the search volume once, and recreate it

Stop MediaWiki, including its embedded Supercronic/job runner. Pause separate
job runners, external writers and automatic deployment controllers for this
window. Complete and verify the required backups before deleting anything.

```bash
docker compose stop mediawiki opensearch
docker compose pull opensearch
```

The following Bash block permanently deletes only the search volume mounted at
`/usr/share/opensearch/data` in the selected OpenSearch container. It checks that
this is the same managed `data_osdata` volume selected by Compose. A mismatch,
missing container, external volume or bind mount stops the procedure. Run it
only after the backups and maintenance preparations above:

```bash
(
  set -euo pipefail
  OS_CONTAINER=$(docker compose ps -a -q opensearch)
  test -n "$OS_CONTAINER"
  OS_VOLUME=$(docker inspect "$OS_CONTAINER" --format \
    '{{range .Mounts}}{{if and (eq .Destination "/usr/share/opensearch/data") (eq .Type "volume")}}{{.Name}}{{end}}{{end}}')
  OS_EXPECTED_VOLUME=$(docker compose config --format json | \
    jq -er '.volumes.data_osdata | select(.external != true) | .name')
  test -n "$OS_VOLUME"
  test "$OS_VOLUME" = "$OS_EXPECTED_VOLUME"
  test "$(docker volume inspect "$OS_VOLUME" --format '{{index .Labels "com.docker.compose.volume"}}')" = data_osdata
  docker compose stop mediawiki opensearch
  docker compose rm -f opensearch
  docker volume rm "$OS_VOLUME"
  docker compose up -d --no-deps --wait --wait-timeout 360 opensearch
)
```

`rm -f opensearch` removes the stopped OpenSearch **container** without an
interactive prompt. The volume removal deliberately has no force option: Docker
must refuse if another container still references the volume. Investigate such a
reference instead of forcing removal. Do not use `docker compose down --volumes`,
`docker volume prune`, or remove database/upload volumes.

Compose now recreates the managed search volume with the **same name**. The
service remains `opensearch:9200`, but its cluster UUID and stored search data are
new. Keep MediaWiki stopped until reconstruction is complete. Delete the volume
only once for the 1.3-to-3 switch; do not repeat this step for an indexing retry.

## Check and rebuild both indexes

From the repository root, run the preflight with the actual mounted settings:

```bash
./tools/migrate-opensearch-indexes.sh
```

The default is read-only. It checks OpenSearch 3, health and required Wikimedia
plugins, reads the actual CirrusSearch index base, and checks that enabled Wanda
has a separate explicit index on the same cluster. It makes no embedding requests.
Check the reported index names and copy the **new** cluster UUID.

```bash
./tools/migrate-opensearch-indexes.sh --rebuild --confirm-cluster CLUSTER_UUID_FROM_PREFLIGHT
./tools/migrate-opensearch-indexes.sh --verify
```

The host launcher refuses a rebuild while the Compose MediaWiki service runs.
It starts a disposable PHP process as `www-data`, with the existing settings and
reviewed helper mounted read-only. It bypasses the normal entrypoint, publishes
no ports, and does not start dependencies, cron or a database updater. It does
not delete or recreate Docker volumes. Run only one migration at a time.

The helper performs these steps:

1. Reconstruct CirrusSearch from the wiki database into a new index generation,
   then rebuild the completion suggester.
2. If Wanda is enabled in the actual settings, rebuild its configured index inline
   with the existing provider, embedding model and credentials. It does not merely
   queue work and report the migration finished.
3. Check all three CirrusSearch aliases and document counts. Check Wanda's
   `knn_vector` mapping, provider-specific dimensions, embedding fingerprints and
   document coverage against the wiki's currently indexable pages.

Repeated index rebuilds are supported. After a partial provider failure, successful
Wanda pages reuse their content fingerprints; fix the cause and retry with the
same new cluster UUID **without clearing the volume again**. Provider failures,
missing documents, incorrect mappings and incomplete fingerprints produce a
nonzero exit status. Keep writers stopped until the checks pass. Changing provider
or model settings may require a new Wanda index name and mapping.

The helper is also installed in newly built project images as
`/usr/local/bin/migrate-opensearch-indexes.sh`; use the host launcher during the
maintenance window so its stopped-web guard is applied.

## Acceptance and restart

After successful verification:

```bash
docker compose up -d --no-deps mediawiki
docker compose ps
```

Check known full-text searches, result highlighting, suggestions, related articles
and Wanda answers with real read permissions. Check edits, deletions and subsequent
index updates too. If a separate MediaWiki upgrade used `MW_AUTO_UPDATE=true`,
return it to `false` after the controlled schema update according to the existing
upgrade checklist.

## Recovery

Deleting the old volume removes the quick switch back to the previous image and
indexes. To recover the exact 1.3 search state, restore the search backup with its
matching old image. Without that backup, a return requires another full index
reconstruction on an empty volume with the chosen compatible backend. Never start
OpenSearch 1.3 on data already written by 3.x. None of these search operations rolls
back MediaWiki schema changes. The wiki database and uploads remain the source
for rebuilding derived indexes.

Renovate continues tracking normal Wikimedia images, including future major
versions. Recognizing a future major is not permission to reuse incompatible
on-disk data or proof of application compatibility.

## Validation

The index rebuild was rehearsed on synthetic content with MediaWiki 1.47.2 and
Wikimedia `v3.8.0-6`: CirrusSearch and Wanda reconstruction, wrong UUID and mismatched
endpoint rejection, incomplete embeddings, provider failure, retry and unchanged
revision counts. The fixtures use a deterministic local provider, not a paid API.
Compose tests verify that normal, development and setup configurations keep the
original managed `data_osdata` identity. Test stacks use their own random project
names and disposable volumes; no live volume reset has been executed.

The exact documented reset block was also executed in a separate disposable
project: mismatched configured/mounted volumes were refused without changing the
old index; the positive run recreated the same physical search-volume name,
produced a new cluster UUID and removed an old sentinel index while preserving
separate database/upload test markers. All 96 offline tests and the repository
linters passed. The full 34-step E2E migration rehearsal and MemcachePHP security
checks passed with the restored `data_osdata` configuration.
