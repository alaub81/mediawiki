#!/usr/bin/env bash
# Short urls.
set -euo pipefail
# The E2E runner writes this disposable fixture in its temporary directory.
# shellcheck source=/dev/null
[ -f .env.ci ] && { set -a; . ./.env.ci; set +a; }
: "${MW_HTTP_PORT:=8080}"
BASE="http://localhost:${MW_HTTP_PORT}"
for _ in $(seq 1 30); do
  H="$(curl -fsSI "${BASE}/index.php/Special:Version" || true)"
  grep -qiE '^HTTP/.* 301 ' <<< "$H" || { sleep 2; continue; }
  grep -qiE '^Location: .*/wiki/(Special|Spezial):Version\s*$' <<< "$H" && { echo "Short URLs OK"; exit 0; }
  sleep 2
done
echo "::error::Short URL redirect failed"
curl -v -sI "${BASE}/index.php/Special:Version" || true
exit 1
