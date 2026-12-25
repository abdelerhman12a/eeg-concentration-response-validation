#!/usr/bin/env bash
# Re-run every check in the report. Prints the numbers; exits non-zero if a result file is missing.
set -euo pipefail
cd "$(dirname "$0")"
for f in checks/check_*.py; do echo "=== $f"; python3 "$f"; echo; done
