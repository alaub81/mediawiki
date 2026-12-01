#!/usr/bin/env bash
set -euo pipefail
cd /var/www/html

# Run as www-data: MediaWiki creates files (e.g. thumbnail directories under images/) while
# indexing; created by root, Apache could not write there any more. Supercronic and the
# entrypoint start this script as root.
if [ "$(id -u)" -eq 0 ]; then
  exec runuser -u www-data -- "$0" "$@"
fi

php maintenance/run.php ./extensions/CirrusSearch/maintenance/UpdateSearchIndexConfig.php --startOver
php maintenance/run.php ./extensions/CirrusSearch/maintenance/ForceSearchIndex.php
php maintenance/run.php ./extensions/CirrusSearch/maintenance/UpdateSearchIndexConfig.php
php maintenance/run.php ./extensions/CirrusSearch/maintenance/UpdateSuggesterIndex.php
