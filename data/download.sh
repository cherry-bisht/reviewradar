#!/usr/bin/env bash
# Pointers to the public labeled corpora used in the Bake-Off. These datasets are
# gated by registration / licenses, so this script documents and (where possible)
# fetches them rather than committing the data. After downloading, convert each to
# the ReviewRadar JSON schema (see data/README.md) before running the bake-off.
set -euo pipefail
cd "$(dirname "$0")"
mkdir -p raw

cat <<'EOF'
ReviewRadar — labeled corpora

  1) YelpChi / YelpNYC / YelpZip  (Rayana & Akoglu)   [PRIMARY]
     Reviewer/product/timestamp metadata for the burst + ring signals.
     Request access:  http://odds.cs.stonybrook.edu/yelpchi-dataset/

  2) Ott et al. deceptive opinion spam (1,600, balanced gold labels)
     Text/template baseline.
     Download:        https://myleott.com/op-spam.html

  3) Amazon Reviews 2023 (McAuley Lab)
     Scale + account-behavior signal.
     Download:        https://amazon-reviews-2023.github.io/

Place raw files under data/raw/ , convert to the JSON schema in data/README.md,
then:
     python -m reviewradar bakeoff --reviews data/<corpus>.json --labels data/<corpus>.labels.json
EOF

# Best-effort fetch of the openly-downloadable Ott op-spam corpus (no auth wall).
OTT_URL="https://myleott.com/op_spam_v1.4.zip"
if command -v curl >/dev/null 2>&1; then
  echo
  echo "Attempting to fetch Ott op-spam corpus ..."
  curl -fsSL "$OTT_URL" -o raw/op_spam_v1.4.zip && echo "  -> data/raw/op_spam_v1.4.zip" \
    || echo "  (fetch failed — download manually from https://myleott.com/op-spam.html)"
fi
