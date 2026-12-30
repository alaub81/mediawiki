#!/usr/bin/env bash
# Exercise both optional extensions using a local deterministic provider.
set -euo pipefail
FIXTURES="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../fixtures" && pwd)"
docker compose exec -T opensearch bin/opensearch-plugin list | grep -Fx opensearch-knn
for name in settings provider integration utf8 context opensearch; do
  docker compose cp "$FIXTURES/wanda-$name.php" "mediawiki:/tmp/wanda-$name.php"
done
docker compose exec -T mediawiki sh -eu -c '
  printf "\nif (getenv(\"MW_TEST_WANDA\") === \"1\") { require \"/tmp/wanda-settings.php\"; }\n" >> "$MW_CONFIG_FILE"
  rm -f /tmp/wanda-provider-requests.jsonl /tmp/wanda-search-requests.jsonl
  php -S 127.0.0.1:19081 /tmp/wanda-provider.php >/tmp/wanda-provider.log 2>&1 &
  provider_pid=$!
  trap '\''kill "$provider_pid" 2>/dev/null || true'\'' EXIT
  ready=false
  for attempt in 1 2 3 4 5; do
    if curl -fsS http://127.0.0.1:19081/ >/dev/null; then ready=true; break; fi
    sleep 1
  done
  test "$ready" = true
  MW_TEST_WANDA=1 php maintenance/run.php update --quick
  printf '\''require "/tmp/wanda-integration.php";\n'\'' |
    MW_TEST_WANDA=1 php maintenance/run.php eval
  printf '\''require "/tmp/wanda-opensearch.php";\n'\'' |
    MW_TEST_WANDA=1 MW_TEST_WANDA_SEARCH=1 php maintenance/run.php eval
'
# The same server must still answer the existing CirrusSearch query.
bash "$(dirname -- "${BASH_SOURCE[0]}")/23-cirrus-search.sh"
