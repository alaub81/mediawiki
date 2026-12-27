#!/usr/bin/env bash
# Exercise metadata and bundled/custom parser functions through real article requests.
set -euo pipefail
# shellcheck source=/dev/null
if [ -f .env.ci ]; then set -a; . ./.env.ci; set +a; fi
: "${MW_HTTP_PORT:=8080}"
export MW_HTTP_PORT
FIXTURES="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../fixtures" && pwd)"
python3 "$FIXTURES/parsoid-rendering.py"
