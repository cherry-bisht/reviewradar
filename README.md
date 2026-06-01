# ⭐ ReviewRadar

![CI](https://github.com/your-org/reviewradar/actions/workflows/ci.yml/badge.svg) · zero-dependency core · 41 tests · mypy-clean

**You can't prove one review is fake. You can prove fifty were coordinated.**

A population-level slop detector for marketplace reviews. Built for **Slop Scan — Track G: Marketplaces**.

Slop Scan's framing: the question is no longer *"was this written with AI?"* but *"did a human actually do the thing they're reviewing?"* For a single review that's unanswerable — a fluent five-star paragraph could be a delighted customer or a bot. ReviewRadar doesn't try to answer it per review. It detects the **signatures of coordination** that a real, independent crowd of buyers never produces: the same skeleton reused across dozens of reviews, a launch-week burst of brand-new accounts, a tight ring of reviewers that keep showing up on the same products together.

```
 PRODUCT  "coord-product-02"                     SUSPICION 0.60  COORDINATED
 ─────────────────────────────────────────────────────────────────────────────
   98 reviews · 4.6★ · 49% in a 7-day window from 2024-08-04 · 33% verified
   ├─ TEMPLATE CLUSTER 55 of 98 reviews share a reused skeleton (~64% match)
   ├─ BURST            48 reviews in a 7-day window (z = 18.1); 100% at 5★
   ├─ REVIEWER RING    25 accounts from a 25-member ring (8 shared products)
   └─ THIN ACCOUNTS    68% first-ever, single-purpose; 66% unverified

 PRODUCT  "viral-clean-product"                  SUSPICION 0.17  CLEAN
   600 reviews · real launch spike (burst z = 89!) · diverse skeletons · no ring · 90% verified
   └─ trips BURST only — never floored, so it stays clean (this is the point)
```
*(verbatim from `python -m reviewradar scan data/reviews.json` on the bundled corpus)*

> **Runs with zero dependencies.** The whole engine — MinHash/LSH, the ring graph,
> robust burst statistics, the scoring, the reports, and even the HTTP API — is pure
> Python standard library. `python -m reviewradar demo` works in a bare interpreter.
> If `datasketch` / `networkx` / `fastapi` are installed, they're used automatically.

---

## Quickstart

```bash
git clone <repo> && cd reviewradar

# zero-install demo: generate a labeled corpus, scan it, write an HTML report,
# and print the bake-off confusion matrix
./run.sh
#   or, explicitly:
python3 -m reviewradar demo                 # corpus -> scan -> reviewradar_demo.html

# scan your own data (JSON or CSV)
python3 -m reviewradar scan data/reviews.json --min-band look --html report.html

# honest metrics
python3 -m reviewradar bakeoff --reviews data/reviews.json --labels data/labels.json
```

Optional "production" path (faster MinHash/graph + a FastAPI server):

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install -e ".[all,dev]"     # datasketch, networkx, fastapi, uvicorn, scikit-learn, pytest
```

---

## Why this isn't "yet another AI detector"

Slop Scan bans em-dash counters, GPTZero wrappers, and "ask an LLM if it's AI." On reviews those fail twice over: stylometric AI-text detectors false-positive on normal short human reviews, and even a correct "this is AI-written" verdict doesn't establish *fraud* — plenty of honest reviewers paste an AI-polished blurb. Asking the model per review is exactly the delegation the brief rules out.

ReviewRadar changes the unit of analysis from the **review** to the **cohort**. The signals are behavioral and structural, computed across all reviews of a product (and across the reviewer population), and they are hard to fake for an economic reason rather than a cryptographic one:

> To evade burst, ring, and template detection, a paid-review operation has to slow down, use aged independent accounts, and write every review from scratch — which destroys the cost advantage that made buying reviews worthwhile. The signal is hard to fake because faking it cheaply *is* the fraud.

ReviewRadar outputs a calibrated **suspicion score with the contributing evidence**, never a per-review "guilty" verdict. The unit you can defend is the cluster, not the individual.

---

## The five signals (cohort-level first)

| # | Signal | Type | The question it answers | Weight |
|---|--------|------|-------------------------|:------:|
| 1 | **Template reuse** | Structural | Do many reviews share a near-identical skeleton beyond chance? | 0.28 |
| 2 | **Temporal burst** | Statistical | Did reviews + ratings spike far above the product's baseline in a short window? | 0.24 |
| 3 | **Reviewer ring** | Graph | Do the same accounts keep co-reviewing the same unrelated products? | 0.24 |
| 4 | **Account behavior** | Behavioral | Are the suspect reviews dominated by thin/unverified/single-purpose accounts? | 0.16 |
| 5 | **Prose register** | Probabilistic (least trusted) | Per-review filler/templated-AI markers | 0.08 |

**Signal 1 — Template reuse** (`features/template.py`). Normalize each review (lowercase, strip the product name, numbers, proper nouns), shingle it, MinHash it, bucket with LSH. A cluster of reviews with structural similarity far above the product's background rate is the signal — not the words themselves. Paraphrase-light "spin" still collides because the skeleton survives synonym swaps. The report shows a representative pair so a human sees the skeleton.

**Signal 2 — Temporal burst / co-bursting** (`features/burst.py`). Build the per-product arrival series, compute a *robust* baseline (median + MAD), and flag windows where the count z-score is high **and** the rating distribution collapses toward one extreme. Co-bursting — many *first-time* reviewers in the same window — sharpens it. The robust baseline keeps a genuinely viral product from auto-flagging.

**Signal 3 — Reviewer ring** (`features/ring.py`). The strongest signal and the hardest to fake. Build a bipartite reviewer↔product graph; the suspicious structure is a dense block — accounts that review the same set of otherwise-unrelated products together far more than chance (the FRAUDAR / dense-subgraph idea). Robust to camouflage: padding a ring account with a few honest reviews doesn't dissolve the dense block. **Two detectors run and merge:** a *broad* path (a wide ring sharing ≥5 products) and a *tight/dense* path (a block of new/unverified accounts co-reviewing as few as **2** products). The tight path closes a real blind spot — a ring spread thin across only two products produces no broad-path edges — and it is gated on account *provenance* (new + unverified), so a legitimate complementary-purchase cluster of aged, verified buyers (phone + case) never forms a ring.

**Signal 4 — Account behavior** (`features/account.py`). Per-reviewer features that corroborate the cohort signals: lifetime review count, verified-purchase ratio, rating monotony (only-ever-5★), account age, burst tenure. A stricter *provenance-only* variant (`ring_thinness`, using just new-account + unverified) gates the tight ring path so it can't fire on honest monotone buyers. Degrades gracefully to whatever metadata is available.

**Signal 5 — Prose register** (`features/prose.py`). The only per-review stylistic signal: filler density and a specificity deficit. Lowest weight because it false-positives on terse honest reviews; corroborates a cluster, never flags a lone review.

### Scoring & the coordination floor

The unit of output is the **product** (drill down to the **cluster**). The product suspicion is a weighted blend of the five sub-scores, with a **floor**: a strong reviewer-ring or a high-confidence template cluster floors the product at "needs a look", because a verifiable coordination structure shouldn't be averaged away by a large organic tail. **Burst alone never floors** (a viral product trips burst only and stays under the bar). Per-review, ReviewRadar reports a *contribution* ("part of a 43-review template cluster"), not a verdict.

Bands: `<0.30` clean · `0.30–0.55` worth a look · `≥0.55` likely coordinated.

---

## Architecture

```
reviewradar/
  models.py            Review / SignalScore / ProductScore + band thresholds
  ingest.py            dataset / CSV / extension-JSON -> normalized reviews
  text_norm.py         skeleton normalisation + shingling (shared by sig 1 & 5)
  features/
    template.py         Signal 1 — stdlib MinHash + LSH clustering (datasketch if present)
    burst.py            Signal 2 — arrival series, robust z-score windows, rating concentration
    ring.py             Signal 3 — bipartite graph, greedy dense-subgraph (networkx if present)
    account.py          Signal 4 — per-reviewer behavioral features
    prose.py            Signal 5 — filler + specificity (probabilistic)
  score.py             Scanner: precompute rings/profiles once; blend + coordination floor
  gendata.py           seeded synthetic labeled corpus generator
  bakeoff.py           confusion matrix, precision/recall/FPR, per-signal breakdown
  report.py            terminal + self-contained HTML report (cluster drill-down, arrival plot)
  corpora.py           loaders for public labeled corpora (Ott; YelpChi pointers)
  ott.py               real-corpus (Ott) review-level validation: prose AUC + template-quiet
  realeval.py          REAL Amazon background + injected campaigns: specificity + recall
  crosstrack.py        cross-track adapter: template+prose over any text corpus (Track E/H)
  aggregate.py         cross-page session store so the extension's RING signal can fire
  api.py               scoring API + /aggregate endpoints (FastAPI, stdlib http.server fallback)
  __main__.py          CLI: scan/bakeoff/serve/gen-data/demo/ott-eval/cluster-text/real-eval
  extension/           MV3 browser extension (content script + overlay + demo page)
data/                  corpus pointers + download.sh (real corpora not committed)
tests/                 unittest suite — 41 tests, green on stdlib AND accelerated paths
docs/                  WHERE_IT_FAILS.md · EXTENSION.md (aggregation backend)
.github/workflows/     CI: tests on py3.10-3.13 (stdlib) + accelerated + mypy
README.md  pyproject.toml  requirements.txt  run.sh  LICENSE(MIT)  CONTRIBUTING.md
```

---

## Bake-Off — honest numbers  *(bonus +5)*

`python -m reviewradar bakeoff` reports a confusion matrix at the **shipping threshold (0.30)** — not an F1-optimal cut — plus **precision/recall per signal** so it's visible which signal carries the load, all at the **product/cluster level** (the unit the tool decides on). Single-review accuracy is mediocre by design; the bake-off says so rather than dressing it up.

On the bundled synthetic corpus (37 products, 10 coordinated by construction — including
**2 sparse-ring** campaigns that share only 2 products each, the adversarial case below):

```
Confusion matrix @ combined suspicion >= 0.30
                 pred coordinated   pred clean
  truth coord            10                0
  truth clean             0               27
  precision 1.000   recall 1.000   FPR 0.000   F1 1.000

Per-signal precision/recall @ score >= 0.30   (which signal carries the load)
  signal       prec  recall    FPR
  template    1.000   0.800  0.000     <- structural; quiet on the 2 varied-text sparse rings
  ring        1.000   0.700  0.000     <- structural, zero false positives; now catches sparse rings
  account     1.000   1.000  0.000
  burst       0.727   0.800  0.111     <- fires on the viral-clean product...
  prose       1.000   0.100  0.000     <- lowest weight, by design
```

Read the honest part: **burst alone has FPR 0.11** — the genuinely viral product (and two large clean ones) trip it. They are *not* flagged, because burst can never floor a score (`score.py:_coordination_floor`); they need a corroborating structural signal that never comes. That's the "viral ≠ fake" guarantee, measured rather than asserted. A perfect *combined* score on *synthetic* data is expected — the corpus is clean by construction; treat it as a calibration sanity check, not a real-world claim.

**Ring-sparsity (a fixed blind spot, measured).** A thin ring that co-reviews only *two* products used to score **0.00** on the ring signal and slip through clean. The tight/dense detector now catches it: the bundled `sparsering-product-*` items score **0.55 (coordinated)** via an 18-account tight ring — while the FP rate stays at **0.0**, because the path is gated on account provenance. See `tests/test_ring_sparsity.py` for the before/after and the complementary-purchase negative.

### Real corpus — Ott deceptive-opinion-spam (`python -m reviewradar ott-eval`)

ReviewRadar is a *cohort* detector and the openly-downloadable Ott corpus has **no reviewer/product/timestamp metadata**, so this is an honest *review-level text-signal* check, not a test of the cohort engine. It validates two claims on 1,600 gold-labeled reviews:

```
1) PROSE signal vs gold labels:  AUC 0.534  (deceptive 0.098 vs truthful 0.075)
   -> text alone is weak; this is WHY prose is the lowest-weight signal (0.08).
2) TEMPLATE stays QUIET on independent fakes:
   ott:*:deceptive clustered_fraction ~ 0.000   (no shared skeleton)
   -> Ott's fakes were each written by a different Turker. They are fabrications,
      NOT a campaign. ReviewRadar correctly refuses to manufacture a "ring" here.
      Coordination != fabrication — the whole thesis, demonstrated on real data.
```

For the cohort signals (burst, ring) on real data, use **YelpChi/NYC/Zip** (registration-gated; `data/download.sh` documents access) — it carries the reviewer/product/timestamp metadata they need. The Yelp "filtered" flag is an adjacent-to-truth proxy, not identical to it (`docs/WHERE_IT_FAILS.md` #5).

### Real-world eval on the CORE signals — `real-eval` *(the important one)*

A perfect score on the author's own generator proves nothing. So this runs the load-bearing **ring + burst** signals against a **real Amazon category** (16,216 genuine reviews, 641 products, 15,237 reviewers — real `user_id`/`asin`/`timestamp`/`verified_purchase`), with a small number of *known* campaigns injected into that real stream so recall has ground truth:

```
1) SPECIFICITY on real organic data (no labels)
   real reviewer-rings detected:                 0       <- does NOT invent coordination from a real crowd
   real products flagged >= 0.30:            1/641       (presumed-organic FPR = 0.002)
      0.31  B07DNLTBG7  ['burst']                        <- a real review spike, correctly "look" not "coordinated"
2) RECALL against the REAL background (injected known campaigns)
   injected coordinated products caught:       4/4       (recall 1.000; all fire template+burst+ring+account)
```

This is the credible number the synthetic bake-off can't give: on a real organic crowd the tool flags **2 in 1000** and fabricates **zero** rings, while still catching known campaigns dropped into that real noise. Honest scope: the real products are a *presumed-negative* background, not gold labels — any real undetected campaign would make the reported specificity a **lower** bound (recall is exact, since we control the injections). `python -m reviewradar real-eval --download`.

### Cross-track reuse — `cluster-text` *(bonus)*

The template+prose engine isn't review-specific. `python -m reviewradar cluster-text <docs.json|dir>` runs the same MinHash/LSH clustering over any text corpus — SEO content farms (Track E) or social bot posts (Track H) — and reports the reused skeletons. Same cohort thesis: independent authors don't share a skeleton; a spinning operation does.

---

## Live Fire — point it at a real product page  *(bonus +5)*

The MV3 extension (`reviewradar/extension/`) runs the same engine on the reviews actually on a live page, overlaying a product banner and per-cluster badges.

```bash
python -m reviewradar serve                       # local engine on :8000
# Chrome -> chrome://extensions -> Developer mode -> Load unpacked -> select extension/
# then open reviewradar/extension/demo_page.html  (or any product page) and click ⭐ ReviewRadar
```

`demo_page.html` is a self-contained Live Fire page with a planted coordinated campaign; it also has an inline **Scan** button so you can demo without installing the extension.

**The extension now exercises its strongest signal too.** A single page is one product, so the cross-product **ring** signal has nothing to work with there — instead of hiding that, the extension accumulates each page you visit into a session store (`POST /aggregate`) and re-runs the full engine over everything seen so far (`GET /aggregate/scan`). As you browse, a `🕸️ cross-product RING` notice upgrades the banner the moment a ring spans the products you've visited. In-memory, process-local, deduped — a compact but real aggregation backend (`reviewradar/aggregate.py`, tested in `tests/test_aggregate.py`, documented in `docs/EXTENSION.md`). On a single page the banner states plainly that it's running template + burst + account + prose, and that ring builds as you browse.

---

## Where it fails (read this)

The honesty is part of the design — see [`docs/WHERE_IT_FAILS.md`](docs/WHERE_IT_FAILS.md). In short: viral launches look like bursts (mitigated — burst never floors alone); single sophisticated reviews are invisible by design (no cohort signature); sparse products carry little signal (scored near 0, tagged `sparse`); platform metadata gaps degrade gracefully; the label is a proxy; and the "hard to fake" claim is *cheaply*, not *impossibly*.

---

## Deliverables & bonus challenges claimed

- ✅ Working CLI (`scan` → per-product suspicion + cluster drill-down + HTML report), a FastAPI endpoint, and an MV3 browser-extension overlay.
- ✅ **The Bake-Off** (+5) — confusion matrix + per-signal precision/recall at the shipping threshold, **plus two real-corpus runs**: `ott-eval` (1,600-review Ott gold set) and `real-eval` (the core ring+burst signals on a real Amazon category + injected campaigns: **FPR 0.002, recall 1.0**).
- ✅ **Live Fire** (+5) — the extension (and a self-contained demo page); the **ring** signal now fires via the cross-page aggregation backend (`/aggregate`).
- ✅ **Open Source Ready** (+3) — MIT license, **41 tests + CI** (py3.10–3.13, stdlib + accelerated + mypy clean), `CONTRIBUTING.md`, installable package (`pip install -e .`), loadable extension.
- ➕ **Cross-track reuse** — `cluster-text` runs the same template+prose engine over SEO/social text corpora (Track E/H), with adaptive shingling for short documents.

## License

MIT — see [LICENSE](LICENSE).
