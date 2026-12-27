#!/usr/bin/env bash
# Rehearse a database-driven search rebuild on a separate index base with no paid provider.
set -euo pipefail
FIXTURES="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../fixtures" && pwd)"
docker compose cp "$FIXTURES/opensearch-migration-settings.php" mediawiki:/tmp/opensearch-migration-settings.php
docker compose exec -T mediawiki sh -c 'cat >> "$MW_CONFIG_FILE" <<'\''PHP'\''

if ( getenv( "MW_TEST_SEARCH_MIGRATION" ) === "1" ) { require "/tmp/opensearch-migration-settings.php"; }
PHP'
uuid=$(docker compose exec -T opensearch curl -fsS http://localhost:9200/ | jq -er .cluster_uuid)
docker compose exec -T -u www-data mediawiki sh -s -- "$uuid" <<'SH'
set -eu
export MW_TEST_WANDA=1 MW_TEST_WANDA_SEARCH=1 MW_TEST_SEARCH_MIGRATION=1
php -S 127.0.0.1:19081 /tmp/wanda-provider.php >/tmp/migration-provider.log 2>&1 &
provider_pid=$!
trap 'kill "$provider_pid" 2>/dev/null || true; rm -f /tmp/wanda-fixture-embedding-failure' EXIT
ready=false
for attempt in 1 2 3 4 5; do
  if curl -fsS http://127.0.0.1:19081/ >/dev/null; then ready=true; break; fi
  sleep 1
done
test "$ready" = true
revision_count() {
  printf '%s\n' 'echo \MediaWiki\MediaWikiServices::getInstance()->getConnectionProvider()->getReplicaDatabase()->newSelectQueryBuilder()->select("COUNT(*)")->from("revision")->caller("migration-test")->fetchField(), PHP_EOL;' |
    php maintenance/run.php eval
}
index_state() {
  indices=$(curl --max-time 20 -fsS 'http://opensearch:9200/_cat/indices?format=json&h=index')
  printf '%s' "$indices" | php -r '
    $indices = json_decode(stream_get_contents(STDIN), true, 512, JSON_THROW_ON_ERROR);
    $names = array_values(array_filter(array_column($indices, "index"), static fn($name) =>
      str_starts_with($name, "migration_e2e_") || $name === "wanda_migration_e2e"));
    sort($names); echo json_encode($names, JSON_THROW_ON_ERROR);
  '
}
before_revisions=$(revision_count)
before_indices=$(index_state)
/usr/local/bin/migrate-opensearch-indexes.sh
if /usr/local/bin/migrate-opensearch-indexes.sh --rebuild --confirm-cluster wrong-cluster >/tmp/migration-refused.log 2>&1; then
  echo '::error::Rebuild accepted the wrong cluster UUID'; exit 1
fi
grep -q 'Refusing rebuild' /tmp/migration-refused.log || { cat /tmp/migration-refused.log; exit 1; }
if MW_TEST_WANDA_SEARCH=0 /usr/local/bin/migrate-opensearch-indexes.sh >/tmp/migration-cluster-mismatch.log 2>&1; then
  echo '::error::Preflight accepted a different Wanda search endpoint'; exit 1
fi
grep -q 'must point to the same target cluster' /tmp/migration-cluster-mismatch.log || { cat /tmp/migration-cluster-mismatch.log; exit 1; }
after_indices=$(index_state)
test "$before_indices" = "$after_indices"
/usr/local/bin/migrate-opensearch-indexes.sh --rebuild --confirm-cluster "$1"
/usr/local/bin/migrate-opensearch-indexes.sh --verify
test "$before_revisions" = "$(revision_count)"

# Verify detects a document written without complete embeddings.
curl --max-time 20 -fsS -X PUT 'http://opensearch:9200/wanda_migration_e2e/_doc/incomplete?refresh=true' \
  -H 'Content-Type: application/json' --data '{"title":"Incomplete","content":"Fixture"}' >/dev/null
if /usr/local/bin/migrate-opensearch-indexes.sh --verify >/tmp/migration-incomplete.log 2>&1; then
  echo '::error::Verification accepted incomplete embeddings'; exit 1
fi
grep -q 'without a complete embedding fingerprint' /tmp/migration-incomplete.log || { cat /tmp/migration-incomplete.log; exit 1; }
curl --max-time 20 -fsS -X DELETE 'http://opensearch:9200/wanda_migration_e2e/_doc/incomplete?refresh=true' >/dev/null

# A provider failure must produce a failing migration status, not just a printed count.
curl --max-time 20 -fsS -X DELETE 'http://opensearch:9200/wanda_migration_e2e/_doc/E2E-Tagcloud-Test?refresh=true' >/dev/null
touch /tmp/wanda-fixture-embedding-failure
if /usr/local/bin/migrate-opensearch-indexes.sh --rebuild --confirm-cluster "$1" >/tmp/migration-provider-failure.log 2>&1; then
  echo '::error::Migration accepted an embedding-provider failure'; exit 1
fi
grep -q 'Wanda indexing was incomplete' /tmp/migration-provider-failure.log || { cat /tmp/migration-provider-failure.log; exit 1; }
rm /tmp/wanda-fixture-embedding-failure
# Successful pages reuse their fingerprints; the failed page can be retried.
/usr/local/bin/migrate-opensearch-indexes.sh --rebuild --confirm-cluster "$1"
test "$before_revisions" = "$(revision_count)"
echo 'PASS migration: read-only preflight, UUID guard, configured index base, Cirrus/Wanda rebuild, provider failure detection, retry and unchanged revisions'
SH
# The normal wiki indexes must still be usable alongside the migration fixture.
bash "$(dirname -- "${BASH_SOURCE[0]}")/23-cirrus-search.sh"
