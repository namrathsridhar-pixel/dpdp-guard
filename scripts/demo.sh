#!/usr/bin/env bash
# Seed (with --reset) and start the demo on Linux or macOS: scripts/demo.sh [--reset]
set -euo pipefail
export DPDP_LOCAL_LOGIN=1 DPDP_DEMO_SITE=1 DPDP_DB_ALLOWED_HOSTS=127.0.0.1
if [[ "${1:-}" == "--reset" ]]; then dpdp-guard demo seed --reset; fi
exec python -m uvicorn dpdp_guard.app:app
