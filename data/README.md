# Data

The headline demo and the bake-off run on a **bundled, seeded synthetic corpus** —
no download required:

```bash
python -m reviewradar gen-data           # writes data/reviews.json + data/labels.json
python -m reviewradar bakeoff --reviews data/reviews.json --labels data/labels.json
```

The synthetic corpus injects the exact structures ReviewRadar targets (template
clusters, launch bursts, a broad reviewer ring, a **sparse 2-product ring**, thin
accounts) plus the honest negatives it must not flag (a viral-but-clean product,
sparse products). It is deterministic: same seed → identical corpus → reproducible
numbers.

## Ott corpus — auto-loaded (real, openly downloadable)

The **Ott et al. deceptive-opinion-spam** corpus (1,600 gold-labeled reviews) is
fetched by `download.sh` (or `python -m reviewradar ott-eval --download`) and then
parsed automatically by `reviewradar/corpora.py`:

```bash
bash data/download.sh                  # fetches + extracts op_spam_v1.4 into data/raw/
python -m reviewradar ott-eval         # prose AUC + "template stays quiet on independent fakes"
```

Ott has no reviewer/product/timestamp metadata, so it validates the text signals
only — see the honest framing in `reviewradar/ott.py` and the README Bake-Off.

## Real labeled corpora (recommended for the Bake-Off)

These are **not committed** (licenses / size). `download.sh` documents where to get
them; convert each to the ReviewRadar JSON schema (a list of objects with
`product_id, reviewer_id, rating, timestamp, text, verified_purchase`) and a
`{product_id: 0|1}` labels file.

| Corpus | Use | Source |
|--------|-----|--------|
| **YelpChi / YelpNYC / YelpZip** (Rayana & Akoglu) | primary — has reviewer/product/timestamp metadata for burst + ring | http://odds.cs.stonybrook.edu/yelpchi-dataset/ |
| **Ott et al. deceptive opinion spam** (1,600, balanced) | text/template baseline | https://myleott.com/op-spam.html |
| **Amazon review dumps** | scale + account-behavior signal | https://amazon-reviews-2023.github.io/ |

> The Yelp "filtered" flag is the standard near-ground-truth proxy for coordinated
> reviews. It is adjacent to truth, not identical — see `docs/WHERE_IT_FAILS.md` #5.

## Schema

```json
{
  "product_id": "B00ABC",
  "reviewer_id": "user_123",
  "rating": 5,
  "timestamp": "2026-03-06T12:00:00Z",
  "text": "…",
  "verified_purchase": true
}
```
Ingest also accepts CSV with the same columns and common aliases (`asin`, `stars`,
`date`, `user`, …) — see `reviewradar/ingest.py`.
