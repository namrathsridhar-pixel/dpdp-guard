#!/usr/bin/env bash
# Re-run the tuning corpus and refresh the in-app accuracy report. The blind result is kept as measured.
set -euo pipefail
python -m bench.accuracy --publish src/dpdp_guard/accuracy.json
