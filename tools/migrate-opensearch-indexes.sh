#!/usr/bin/env bash
# Use the existing deployment selection and settings without starting web/cron services.
set -euo pipefail
ROOT=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
cd -- "$ROOT"
for arg in "$@"; do
  case "$arg" in
    --rebuild|--rebuild=*)
      if [ -n "$(docker compose ps --status running -q mediawiki)" ]; then
        echo 'Stop the mediawiki service (including its job runner) before rebuilding search indexes.' >&2
        exit 1
      fi
      ;;
  esac
done
# Bind the reviewed helper so it also works before the next project-image publication.
# No service ports, entrypoint initialization, dependency startup or schema update.
exec docker compose run --rm --no-deps --user www-data --entrypoint php \
  --volume "$ROOT/resources/mediawiki/migrate-opensearch.php:/tmp/migrate-opensearch.php:ro" \
  mediawiki maintenance/run.php /tmp/migrate-opensearch.php "$@"
