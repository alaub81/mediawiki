#!/usr/bin/env bash
# Verify the credential behavior that requires the RelatedArticles origin patch.
set -euo pipefail
FIXTURES="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../fixtures" && pwd)"
# Only the disposable E2E runner creates this fixture; never load deployment .env.
set -a
# shellcheck source=/dev/null
source ./.env.ci
set +a
docker compose exec -T mediawiki sh -c 'cat >> "$MW_CONFIG_FILE" <<'\''PHP'\''

if ( is_file( "/tmp/e2e-private-read" ) ) {
    $wgGroupPermissions["*"]["read"] = false;
}
PHP'
docker compose restart mediawiki
"$(dirname -- "${BASH_SOURCE[0]}")/../run-python.sh" "$FIXTURES/private-related-api.py"
