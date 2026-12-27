#!/usr/bin/env bash
# No writes by default. See --help for the explicit rebuild and verify modes.
set -euo pipefail
if [ "$(id -u)" -eq 0 ]; then
  exec runuser -u www-data -- "$0" "$@"
fi
cd /var/www/html
exec php maintenance/run.php /usr/local/share/mediawiki/migrate-opensearch.php "$@"
