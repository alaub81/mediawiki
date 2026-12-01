#!/usr/bin/env bash
# Maintenance jobs run as www-data, so every file under images/ stays writable for Apache.
set -euo pipefail

# 1) Cron lines that run PHP directly must switch to www-data
bad=$(docker compose exec -T mediawiki sh -c \
  "grep -E 'php ' /etc/cron.d/mediawiki 2>/dev/null | grep -v 'runuser -u www-data' || true")
if [ -n "$bad" ]; then
  echo "::error::Cron line runs PHP as root: $bad"; exit 1
fi

# 2) The CirrusSearch script started as root switches to www-data itself
docker compose exec -T mediawiki sh -c \
  "grep -q 'exec runuser -u www-data' /usr/local/bin/update-cirrussearch-index.sh" || {
  echo "::error::update-cirrussearch-index.sh does not switch to www-data"; exit 1; }

# 3) Nothing under images/ belongs to another user (thumbnails, temp, lockdir)
foreign=$(docker compose exec -T mediawiki find /var/www/html/images ! -user www-data | head -20)
if [ -n "$foreign" ]; then
  echo "::error::Files under images/ not owned by www-data:"; printf '%s\n' "$foreign"; exit 1
fi
echo "[e2e] OK — maintenance jobs run as www-data, images/ owned by www-data"
