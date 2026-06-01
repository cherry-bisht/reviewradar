# The browser extension — what fires where, and the aggregation backend

ReviewRadar decides at the **cohort** level, which creates an honest tension for a
browser extension: a single product page is one cohort of *one product*, so the
strongest signal — the cross-product **reviewer ring** — has nothing to work with on
a lone page. We handle this explicitly rather than hiding it.

## What fires on a single page

| Signal | Single page | Why |
|--------|:-----------:|-----|
| Template reuse | ✅ | all of a product's reviews are on the page |
| Temporal burst | ✅ | arrival times are on the page (if scrapeable) |
| Account behavior | ✅ (partial) | whatever per-reviewer metadata the page exposes |
| Prose register | ✅ | per-review |
| **Reviewer ring** | ⛔ → builds over the session | needs *other* products' reviews |

The banner says exactly this — it does not imply the ring signal ran when it
couldn't.

## The aggregation backend (so the ring signal *can* fire)

The extension posts every page you scan to two endpoints:

- `POST /scan` — scores **this page in isolation** (the four single-page signals).
- `POST /aggregate` — adds this page's reviews to a session store, then
- `GET /aggregate/scan` — re-runs the **full** engine (ring included) over **every
  product seen this session**.

So as you browse a marketplace, the store accumulates products and reviewers, and the
moment a reviewer ring spans the products you've visited, the banner upgrades with a
`🕸️ cross-product RING` notice. The more you browse, the more cross-product structure
the ring detector has.

```
        page A ─┐
        page B ─┼─►  POST /aggregate  ─►  AggregateStore (dedup)  ─►  full scan
        page C ─┘                                                     (ring fires)
```

### Properties

- **In-memory, process-local by default** — no database, no PII leaves the machine.
  `AggregateStore(persist_path=...)` can persist to JSONL if you want it to survive
  restarts.
- **Deduped** by `(product_id, reviewer_id, timestamp, text-prefix)` so re-scanning a
  page doesn't double-count.
- **Same engine** — `/aggregate/scan` calls the identical `score.scan`, so the numbers
  match the CLI exactly.

This is intentionally a compact *sketch* of a backend, not a hosted service — but it
is real, tested code (`tests/test_aggregate.py`) and both server implementations
(FastAPI and the stdlib fallback) expose the endpoints.

## Try it

```bash
python -m reviewradar serve            # starts /scan + /aggregate + /aggregate/scan
# load reviewradar/extension/ unpacked in Chrome, then browse a few product pages
```

For a deterministic local demo of the aggregation idea (no browser needed):

```bash
python - <<'PY'
from reviewradar.aggregate import AggregateStore
from reviewradar import gendata, ingest
recs, _ = gendata.generate(seed=7)
store = AggregateStore()
# feed the corpus "one product page at a time"
by_pid = {}
for r in ingest.load_records(recs):
    by_pid.setdefault(r.product_id, []).append(r.to_dict())
for pid, revs in by_pid.items():
    store.add({"product_id": pid, "reviews": revs})
flagged = [p for p in store.scan() if p["suspicion"] >= 0.30]
print(len(flagged), "products flagged once the full session is aggregated")
PY
```
