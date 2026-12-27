#!/usr/bin/env bash
# Scan committed changes or complete Git history with the same pinned local/CI tool.
set -euo pipefail
PROJECT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
cd -- "$PROJECT_DIR"
"$PROJECT_DIR/tests/run-python.sh" tests/install_lint_tools.py gitleaks
exec "$PROJECT_DIR/tests/run-python.sh" tools/secret_scan.py "$@"
