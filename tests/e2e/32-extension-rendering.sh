#!/usr/bin/env bash
# Exercise legacy extension tags through the default article renderer (Parsoid in 1.47).
set -euo pipefail
# shellcheck source=/dev/null
if [ -f .env.ci ]; then set -a; . ./.env.ci; set +a; fi
: "${MW_HTTP_PORT:=8080}"

printf 'Parser member marker\n[[Category:E2E-Parser-Category]]\n' |
  docker compose exec -T -u www-data mediawiki \
    php maintenance/run.php edit --summary 'e2e parser member' --no-rc E2E-Parser-Member
cat <<'WIKITEXT' | docker compose exec -T -u www-data mediawiki \
  php maintenance/run.php edit --summary 'e2e parser rendering' --no-rc E2E-Parser-Rendering
== Parser extension regression ==
<tagcloud></tagcloud>
<DynamicPageList>
category=E2E-Parser-Category
mode=unordered
</DynamicPageList>
WIKITEXT

html="$(curl -fsS "http://localhost:${MW_HTTP_PORT}/wiki/E2E-Parser-Rendering")"
grep -Eq 'class="tagcloud[ "]' <<< "$html"
grep -q 'E2E-Parser-Category' <<< "$html"
grep -q 'E2E-Parser-Member' <<< "$html"
if grep -qiE 'Fatal error|Original exception|MediaWiki internal error' <<< "$html"; then
  echo '::error::Exception in default-parser extension rendering'
  exit 1
fi
echo 'PASS default article parser: Tagcloud category links and DynamicPageList member rendering'
