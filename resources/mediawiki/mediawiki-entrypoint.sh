#!/usr/bin/env bash
# MediaWiki entrypoint script
set -euo pipefail

# If only options were passed, add Apache command
if [[ "${1:-}" == -* ]]; then
  set -- apache2-foreground "$@"
fi

# Set PHP upload sizes (changeable via .env)
: "${MW_PHP_UPLOAD_MAX_FILESIZE:=100M}"
: "${MW_PHP_POST_MAX_SIZE:=100M}"
: "${MW_SITEMAP_IDENTIFIER:-wiki}"
MW_CONFIG_FILE="${MW_CONFIG_FILE:-/var/www/html/LocalSettings.php}"

mkdir -p /usr/local/etc/php/conf.d
cat >/usr/local/etc/php/conf.d/zz-uploads.ini <<EOF
upload_max_filesize=${MW_PHP_UPLOAD_MAX_FILESIZE}
post_max_size=${MW_PHP_POST_MAX_SIZE}
EOF

# Configure the Apache sitemap redirect from environment variables
ident="${MW_SITEMAP_IDENTIFIER:-wiki}"

# Only use prefix if set; normalize to "/foo/"
p="${MW_SITEMAP_URLPATH:-}"
if [ -n "$p" ]; then
  case "$p" in /*) ;; *) p="/$p";; esac
  case "$p" in */) ;; *) p="$p/";; esac
  prefix="$p"
else
  prefix="/"   # <— if empty: ensure leading slash
fi

target="${prefix}sitemap-index-${ident}.xml"

cat >/etc/apache2/conf-available/zz-sitemap-redirect.conf <<EOF
Redirect 301 /sitemap.xml $target
EOF
a2enconf -q zz-sitemap-redirect || true

# Prepare cronfile
CRON_FILE="/etc/cron.d/mediawiki"
mkdir -p "$(dirname "$CRON_FILE")"
# Rewrite on every startup (clearer than appending)
: > "$CRON_FILE"

# Helper: Only insert line if it does not already exist
add_cron_if_missing() {
  local spec="$1" cmd="$2"
  grep -Fq -- "$cmd" "$CRON_FILE" 2>/dev/null || printf "%s %s\n" "$spec" "$cmd" >> "$CRON_FILE"
}

# MediaWiki Update
if [ "${MW_AUTO_UPDATE:-false}" = "true" ] && [ -f "$MW_CONFIG_FILE" ]; then
  # Prevent parallel starts:
  mkdir -p /run; exec 9>/run/mw-update.lock
  if flock -n 9; then
    # eval exits with 10 only when the MediaWiki schema is absent. Connection
    # and configuration errors retain their own nonzero status and stay fatal.
    # shellcheck disable=SC2016 # PHP's $e must remain literal for eval.
    if printf '%s\n' 'try { exit( \MediaWiki\MediaWikiServices::getInstance()->getConnectionProvider()->getPrimaryDatabase()->tableExists( "site_stats", "entrypoint" ) ? 0 : 10 ); } catch ( \Throwable $e ) { exit( 11 ); }' |
        php maintenance/run.php eval --conf "$MW_CONFIG_FILE" >/dev/null; then
      echo "[entrypoint] running database update (idempotent)…"
      php maintenance/run.php update --conf "$MW_CONFIG_FILE" --quick --skip-config-validation || {
        echo "::error::update.php failed"; exit 1; }
    else
      check_status=$?
      if [ "$check_status" -eq 10 ]; then
        echo "[entrypoint] MediaWiki is not installed. Please run 'php maintenance/run.php installPreConfigured --conf $MW_CONFIG_FILE' to install the wiki."
      else
        echo "::error::Could not check whether MediaWiki is installed (exit status $check_status)." >&2
        exit "$check_status"
      fi
    fi
  else
    echo "[entrypoint] another update is in progress; skipping"
  fi
fi

# Sitemap job (only if script exists)
if [ "${MW_SITEMAP_GENERATION:-}" != "true" ]; then
  echo "[entrypoint] INFO: MW_SITEMAP_GENERATION not set to 'true' – sitemap cron skipped"
else
  if [ "${MW_SITEMAP_RUN_ON_START:-false}" == "true" ]; then
    echo "[entrypoint] Running sitemap generation once on start..."
    /usr/local/bin/generate-sitemap.sh || echo "[entrypoint] Initial sitemap run failed (continuing)"
  fi
  if [ -x /usr/local/bin/generate-sitemap.sh ]; then
    add_cron_if_missing \
      "${MW_SITEMAP_CRON:-20 */12 * * *}" \
      "/usr/local/bin/generate-sitemap.sh >> /proc/1/fd/1 2>&1"
  else
    echo "[entrypoint] WARN: /usr/local/bin/generate-sitemap.sh not found – sitemap cron skipped"
  fi
fi

# RottenLinks job (does the script exist? Is the extension available?)
if [ "${MW_ROTTENLINKS_GENERATION:-}" != "true" ]; then
  echo "[entrypoint] INFO: MW_ROTTENLINKS_GENERATION not set to 'true' – RottenLinks cron skipped"
else
  # 1) Script available?
  if [ -x /usr/local/bin/generate-rottenlinks.sh ]; then
    # 2) Extension available? (at least one of the criteria)
    if [ -d /var/www/html/extensions/RottenLinks ] || \
      grep -q "wfLoadExtension( 'RottenLinks' );" "${MW_CONFIG_FILE}" 2>/dev/null; then
      if [ "${MW_ROTTENLINKS_RUN_ON_START:-false}" == "true" ]; then
        echo "[entrypoint] Running RottenLinks generation once on start..."
        /usr/local/bin/generate-rottenlinks.sh || echo "[entrypoint] Initial RottenLinks run failed (continuing)"
      fi
      add_cron_if_missing \
        "${MW_ROTTENLINKS_CRON:-30 */12 * * *}" \
        "/usr/local/bin/generate-rottenlinks.sh >> /proc/1/fd/1 2>&1"
    else
      echo "[entrypoint] WARN: RottenLinks not loaded – Cron skipped"
    fi
  else
    echo "[entrypoint] WARN: /usr/local/bin/generate-rottenlinks.sh not found – RottenLinks cron skipped"
  fi
fi

# CirrusSearchIndex job (does the script exist? Is the extension available?)
if [ "${MW_CS_INDEX_UPDATE:-}" != "true" ]; then
  echo "[entrypoint] INFO: MW_CS_INDEX_UPDATE not set to 'true' – CirrusSearch index cron skipped"
else
  # 1) Is there a script available?
  if [ -x /usr/local/bin/update-cirrussearch-index.sh ]; then
    # 2) Extension available? (at least one of the criteria)
    if [ -d /var/www/html/extensions/CirrusSearch ] || \
      grep -q "wfLoadExtension( 'CirrusSearch' );" "${MW_CONFIG_FILE}" 2>/dev/null; then
      if [ "${MW_CS_INDEX_RUN_ON_START:-false}" == "true" ]; then
        echo "[entrypoint] Running CirrusSearch generation once on start..."
        /usr/local/bin/update-cirrussearch-index.sh || echo "[entrypoint] Initial CirrusSearch index run failed (continuing)"
      fi
      add_cron_if_missing \
        "${MW_CS_INDEX_CRON:-15 * * * *}" \
        "/usr/local/bin/update-cirrussearch-index.sh >> /proc/1/fd/1 2>&1"
    else
      echo "[entrypoint] WARN: CirrusSearch not loaded – Cron skipped"
    fi
  else
    echo "[entrypoint] WARN: /usr/local/bin/update-cirrussearch-index.sh not found – CirrusSearch index cron skipped"
  fi
fi

# Defaults if variables are not provided
: "${CLAMAV_HOST:=clamav}"
: "${CLAMAV_PORT:=3310}"

# Generate clamd.remote.conf
mkdir -p /etc/clamav
tmp="/etc/clamav/.clamd.remote.conf.new"

{
  echo "# Auto-generated; do not edit"
  echo "# Host: ${CLAMAV_HOST}  Port: ${CLAMAV_PORT} "
  echo "TCPSocket ${CLAMAV_PORT}"
  echo "TCPAddr ${CLAMAV_HOST}"
} > "$tmp"

chmod 0644 "$tmp"
mv -f "$tmp" /etc/clamav/clamd.remote.conf

# Jobs run as www-data: jobs render pages and create thumbnails under images/thumb; created
# by root, Apache could no longer store thumbnails there ("thumbnail-dest-create").
if [ "${MW_JOBS_CRON:-false}" = "true" ]; then
  add_cron_if_missing \
    "* * * * *" \
    "runuser -u www-data -- php /var/www/html/maintenance/run.php runJobs --wait --maxjobs=200"
fi

# Start supercronic in the background (logs in JSON format)
# Alternative without JSON: /usr/local/bin/supercronic "$CRON_FILE" &
/usr/local/bin/supercronic -json "$CRON_FILE" &
echo "[entrypoint] INFO: Supercronic started with cron file $CRON_FILE"

# Start Apache in the foreground (PID 1)
exec "$@"
