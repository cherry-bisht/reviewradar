#!/usr/bin/env bash
# ReviewRadar — one-shot demo. Zero dependencies required; pure stdlib will run.
# If a .venv exists (with the optional accelerators), it is used automatically.
set -euo pipefail
cd "$(dirname "$0")"

PY="python3"
if [ -x ".venv/bin/python" ]; then
  PY=".venv/bin/python"
fi
echo "Using interpreter: $PY"
echo

# 1) Generate a labeled synthetic corpus (seeded, reproducible).
$PY -m reviewradar gen-data --out data/reviews.json --labels data/labels.json

echo
# 2) Scan it -> terminal report (only products worth a look or higher).
$PY -m reviewradar scan data/reviews.json --min-band look --html reviewradar_demo.html

echo
# 3) Bake-off: confusion matrix + per-signal precision/recall at the shipping threshold.
$PY -m reviewradar bakeoff --reviews data/reviews.json --labels data/labels.json

echo
echo "Open reviewradar_demo.html for the full report (cluster drill-down + arrival plots)."
echo "For Live Fire:  $PY -m reviewradar serve   then open reviewradar/extension/demo_page.html"
