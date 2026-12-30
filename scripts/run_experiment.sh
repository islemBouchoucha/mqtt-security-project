#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/.."

if [ "$#" -ne 2 ]; then
    echo "Usage: scripts/run_experiment.sh <aggregate_rate> <clients>"
    exit 1
fi

source .venv/bin/activate
exec python3 -u scripts/experiment.py "$1" "$2"
