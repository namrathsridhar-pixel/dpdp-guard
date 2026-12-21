#!/usr/bin/env bash
# The checks CI runs: lint, format, type check, fast tests. Add --all to include the slow tests.
set -euo pipefail
ruff check .
ruff format --check .
mypy
if [[ "${1:-}" == "--all" ]]; then pytest; else pytest -m "not slow"; fi
