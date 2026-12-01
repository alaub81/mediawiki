#!/usr/bin/env bash
set -euo pipefail
cd /var/www/html

# Run as www-data: MediaWiki creates files (e.g. thumbnail directories under images/) while
# indexing; created by root, Apache could not write there any more. Supercronic and the
# entrypoint start this script as root.
if [ "$(id -u)" -eq 0 ]; then
  exec runuser -u www-data -- "$0" "$@"
fi

# Opensearch URL; in your Compose, this is usually "opensearch:9200"
MW_OPENSEARCH_URL="${MW_OPENSEARCH_URL:-http://opensearch:9200}"

# Get DB name: ENV or from MediaWiki itself
DBNAME="${MW_DB_NAME:-}"
if [ -z "$DBNAME" ]; then
  DBNAME="$(printf "%s\n" "echo \$wgDBname, PHP_EOL;" | php maintenance/run.php eval)" || DBNAME="wikidb"
fi

# Cirrus base name (if you overwrite it), otherwise DB name
INDEX_BASE="${MW_CIRRUS_INDEX_BASENAME:-$DBNAME}"

has_alias() { curl -fsS --max-time 4 "$MW_OPENSEARCH_URL/_alias/$1" >/dev/null; }

CONTENT_ALIAS="${INDEX_BASE}_content"
GENERAL_ALIAS="${INDEX_BASE}_general"

if has_alias "$CONTENT_ALIAS" && has_alias "$GENERAL_ALIAS"; then
  echo "✓ Cirrus ready (Aliasse $CONTENT_ALIAS & $GENERAL_ALIAS vorhanden)"
else
  echo "⨯ Cirrus nicht bereit – boote Indexe neu (config + content + completion)"
  php maintenance/run.php ./extensions/CirrusSearch/maintenance/UpdateSearchIndexConfig.php --startOver
  php maintenance/run.php ./extensions/CirrusSearch/maintenance/ForceSearchIndex.php
  php maintenance/run.php ./extensions/CirrusSearch/maintenance/UpdateSearchIndexConfig.php || true
fi

# The Meta Store is now available → Update Suggester
php maintenance/run.php ./extensions/CirrusSearch/maintenance/UpdateSuggesterIndex.php
