```
        ╦═╗ ╔═╗ ╦  ╦ ╦ ╔═╗ ╦ ╦   ╦═╗ ╔═╗ ╔╦╗ ╔═╗ ╦═╗
        ╠╦╝ ║╣  ╚╗╔╝ ║ ║╣  ║║║   ╠╦╝ ╠═╣  ║║ ╠═╣ ╠╦╝
        ╩╚═ ╚═╝  ╚╝  ╩ ╚═╝ ╚╩╝   ╩╚═ ╩ ╩ ═╩╝ ╩ ╩ ╩╚═
        coordination forensics for marketplace reviews
```

> **You can't prove one review is fake. You can prove fifty were coordinated.**

Slop Scan — **Track G: Marketplaces**.  ·  `CI: py3.10–3.13` · `41 tests` · `mypy clean` · `0 required deps`

ReviewRadar is not a lie detector for individual reviews — that problem has no
honest answer. A fluent five-star paragraph is either a delighted customer or a
bot, and no amount of stylometry tells you which. So ReviewRadar asks a different
question, one that *does* have a checkable answer: **did this product's reviews
arrive the way an independent crowd of real buyers produces them — or the way a
paid campaign does?** Real crowds and bought crowds leave different fingerprints,
and the bought kind are expensive to erase.

This README is laid out as a field manual. Skip to whichever section you need.

```
  §1  What a hit looks like        §6  Does it actually work?
  §2  Drive it                     §7  The badge before you buy
  §3  The premise                  §8  One engine, more tracks
  §4  Five fingerprints            §9  Where it breaks
  §5  Reading the number          §10  Map of the code · Scorecard
```

═══════════════════════════════════════════════════════════════════════════════

## §1 · What a hit looks like

Real output from `python -m reviewradar scan data/reviews.json` on the bundled
corpus — one caught campaign, one product that *looks* guilty but isn't:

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

The second product is the whole philosophy in one line: a genuine viral launch
spikes *harder* (z = 89) than the paid campaign (z = 18), yet stays **clean**,
because a spike with no reused skeleton, no ring, and verified buyers is just
popularity. ReviewRadar refuses to confuse the two.

═══════════════════════════════════════════════════════════════════════════════

## §2 · Drive it

Nothing to install. The entire engine — MinHash/LSH, the ring graph, the burst
statistics, scoring, the HTML report, even the HTTP API — is pure Python standard
library, so the demo runs in a bare interpreter. If `datasketch` / `networkx` /
`fastapi` happen to be installed, they're picked up automatically.

```bash
git clone <repo> && cd reviewradar
./run.sh                       # generate a labeled corpus → scan → HTML report → bake-off
python3 -m reviewradar demo    # the same thing, explicitly

python3 -m reviewradar scan data/reviews.json --min-band look --html report.html
python3 -m reviewradar bakeoff --reviews data/reviews.json --labels data/labels.json
```

Want the faster accelerators and the FastAPI server?

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install -e ".[all,dev]"    # datasketch · networkx · fastapi · uvicorn · scikit-learn · pytest
```

The full command set: `scan` · `bakeoff` · `serve` · `gen-data` · `demo` ·
`ott-eval` · `cluster-text` · `real-eval`.

═══════════════════════════════════════════════════════════════════════════════

## §3 · The premise

Slop Scan bans the easy moves — em-dash counters, GPTZero wrappers, "ask an LLM if
it's AI." On reviews those fail *twice*: stylometric detectors false-positive on
ordinary short human reviews, and even a correct "this was AI-written" verdict
doesn't establish **fraud** — plenty of honest customers paste an AI-polished
blurb. Per-review classification is exactly the delegation the brief rules out.

So ReviewRadar moves the unit of analysis from the **review** to the **cohort** —
all reviews of a product, and the reviewer population around it. The signals are
behavioral and structural, and they're hard to fake for an *economic* reason
rather than a cryptographic one:

> To dodge the burst, ring, and template checks at once, a paid-review operation
> has to slow down, buy aged independent accounts, and write every review from
> scratch — which destroys the cost advantage that made buying reviews worth it in
> the first place. **The signal is hard to fake because faking it cheaply *is* the
> fraud.**

The output is never a per-review "guilty." It's a calibrated **suspicion score on
the product, with the evidence attached**. The unit you can defend in front of a
trust-and-safety team is the cluster, not the individual.

═══════════════════════════════════════════════════════════════════════════════

## §4 · Five fingerprints a real crowd never leaves

Four signals look at the cohort; the fifth (prose) is the only per-review one and
is trusted least. Weights sum to 1.0.

**❶ Template reuse**  — structural · **weight 0.28** · `features/template.py`
Bot and paid campaigns reuse a *skeleton*. Normalize each review (lowercase, strip
the product name, numbers, proper nouns), shingle it, MinHash it, bucket with LSH.
The signal is a cluster of reviews whose structural similarity sits far above the
product's own background rate — *not* the words themselves, so paraphrase-light
"spin" still collides because the skeleton survives synonym swaps. The report
prints a representative pair so a human sees the skeleton with their own eyes.

**❷ Temporal burst / co-bursting**  — statistical · **weight 0.24** · `features/burst.py`
Real reviews trickle in; campaigns arrive in a spike, usually right after launch
or a promo, and the rating distribution collapses to one extreme. Build the
arrival series, take a *robust* baseline (median + MAD), and flag windows where the
count z-score is high **and** the ratings pile onto one end. Co-bursting — many
*first-time* reviewers entering together — sharpens it. The robust baseline is what
keeps a genuinely viral product from auto-flagging.

**❸ Reviewer ring**  — graph · **weight 0.24** · `features/ring.py`
The strongest signal and the hardest to fake. Build a bipartite reviewer↔product
graph and look for a *dense block*: accounts that keep co-reviewing the same set of
otherwise-unrelated products, far more than chance allows (the FRAUDAR /
dense-subgraph idea). Padding a ring account with a few honest reviews doesn't
dissolve the block. **Two detectors run and merge** — a *broad* path (a wide ring
sharing ≥ 5 products) and a *tight/dense* path (a block of new/unverified accounts
sharing as few as **2** products). The tight path closes a real blind spot (a ring
spread thin over two products leaves no broad-path edges) and is gated on account
*provenance* — new + unverified — so an honest complementary-purchase cluster
(phone + case, bought by aged verified buyers) never registers as a ring.

**❹ Account behavior**  — behavioral · **weight 0.16** · `features/account.py`
Per-reviewer features that *corroborate* the cohort signals: lifetime review count,
verified-purchase ratio, rating monotony (only-ever-5★), account age, burst tenure.
A stricter provenance-only variant (`ring_thinness` — new account + unverified
only) gates the tight ring path so it can't fire on honest monotone buyers. Every
component degrades gracefully to whatever metadata the platform actually exposes.

**❺ Prose register**  — probabilistic, least trusted · **weight 0.08** · `features/prose.py`
The lone per-review stylistic check: filler density and a specificity deficit. It
carries the smallest weight on purpose — it false-positives on terse honest
reviews — so it only ever corroborates a cluster and never flags a review alone.

═══════════════════════════════════════════════════════════════════════════════

## §5 · Reading the number

The product score is a weighted blend of the five sub-scores, with one override:
**the coordination floor.** A verifiable structure — a strong reviewer ring, or a
high-confidence template cluster — floors the product at *needs-a-look*, because a
fact you can confirm by eye should never be averaged away by a long organic tail.
Crucially, **burst alone never floors** — popularity is not coordination, which is
exactly why the viral product in §1 stays clean. Per review, you get a
*contribution* ("part of a 43-review template cluster"), never a verdict.

```
   clean              worth a look                 likely coordinated
   ├──────────────────┼────────────────────────────┼──────────────────┤
  0.00              0.30                          0.55               1.00
```

═══════════════════════════════════════════════════════════════════════════════

## §6 · Does it actually work?

A detector graded only on its author's own fixtures proves nothing — so the
evidence below **leads with the real-world number** and treats the synthetic one as
a sanity check, in that order.

### 6a — Real data, the load-bearing signals  ·  `real-eval`  ·  *the one that counts*

The ring and burst signals are the engine's spine, so they're tested on a **real
Amazon category**: 16,216 genuine reviews, 641 products, 15,237 reviewers, with
real `user_id` / `asin` / `timestamp` / `verified_purchase`. To give recall a
ground truth, a handful of *known* campaigns are injected into that real stream.

```
1) SPECIFICITY on real organic data (no labels)
   real reviewer-rings detected:                 0     ← does NOT invent coordination from a real crowd
   real products flagged ≥ 0.30:             1/641     (presumed-organic FPR = 0.002)
      0.31  B07DNLTBG7  ['burst']                      ← a real review spike, correctly "look", not "coordinated"
2) RECALL against the REAL background (injected known campaigns)
   injected coordinated products caught:       4/4     (recall 1.000; all fire template+burst+ring+account)
```

On a real organic crowd it fabricates **zero** rings and flags **2 in 1,000**,
while still catching every campaign dropped into that real noise. Honest scope: the
real products are a *presumed-negative* background, not gold labels — any real
undetected campaign in there would make the reported specificity a **lower** bound
(recall is exact, since we control the injections). Reproduce with
`python -m reviewradar real-eval --download`.

### 6b — Synthetic corpus  ·  `bakeoff`  ·  a calibration sanity check

37 products, 10 coordinated by construction (including **2 sparse-ring** campaigns
that share only 2 products each). Reported at the **shipping** threshold 0.30 — not
an F1-optimal cut — at the product/cluster level, which is the unit the tool
decides on.

```
Confusion matrix @ combined suspicion ≥ 0.30
                 pred coordinated   pred clean
  truth coord            10                0
  truth clean             0               27
  precision 1.000   recall 1.000   FPR 0.000   F1 1.000

Per-signal precision / recall / FPR @ score ≥ 0.30   (who carries the load)
  template    1.000  0.800  0.000     structural; stays quiet on the 2 varied-text sparse rings
  ring        1.000  0.700  0.000     structural, zero false positives; now catches sparse rings
  account     1.000  1.000  0.000
  burst       0.727  0.800  0.111     fires on the viral-clean product…
  prose       1.000  0.100  0.000     lowest weight, by design
```

The honest line in that table is **burst's FPR of 0.11** — the viral product (and
two large clean ones) trip it, yet none are flagged, because burst can't floor a
score (`score.py:_coordination_floor`). That's the "viral ≠ fake" guarantee,
measured rather than asserted. A perfect *combined* score on synthetic data is
expected — the corpus is clean by construction; that's why it's the sanity check,
not the headline.

**The sparse-ring fix, with receipts.** A thin ring co-reviewing only *two*
products used to score **0.00** on the ring signal and walk straight through. The
tight/dense detector now lands the bundled `sparsering-product-*` items at **0.55
(coordinated)** via an 18-account ring — with FP rate still **0.0**, because the
path is provenance-gated. Before/after and the complementary-purchase negative live
in `tests/test_ring_sparsity.py`.

### 6c — A second real corpus  ·  `ott-eval`  ·  what it *won't* do

ReviewRadar is a cohort detector and the openly-downloadable Ott deceptive-opinion
corpus carries no reviewer / product / timestamp metadata — so this is an honest
*review-level text* check, and a deliberate negative result:

```
1) PROSE vs gold labels:  AUC 0.534   (deceptive 0.098 vs truthful 0.075)
   → text alone is weak; this is WHY prose is the lowest-weight signal (0.08).
2) TEMPLATE stays QUIET on independent fakes:
   ott:*:deceptive  clustered_fraction ≈ 0.000   (no shared skeleton)
   → Ott's fakes were each written by a different Turker — fabrications, not a
     campaign. ReviewRadar refuses to manufacture a "ring" out of them.
     Coordination ≠ fabrication, demonstrated on real data.
```

For the cohort signals on *labeled* real fraud, the right corpus is
**YelpChi / NYC / Zip** (registration-gated; `data/download.sh` documents access);
its "filtered" flag is adjacent-to-truth, not identical (see §9).

═══════════════════════════════════════════════════════════════════════════════

## §7 · The badge before you buy

The MV3 extension (`reviewradar/extension/`) runs the very same engine on the
reviews actually rendered on a live page, overlaying a product banner and
per-cluster badges.

```bash
python -m reviewradar serve     # local engine on :8000
# Chrome → chrome://extensions → Developer mode → Load unpacked → select extension/
# open reviewradar/extension/demo_page.html (or any product page) → click ⭐ ReviewRadar
```

`demo_page.html` ships a planted campaign and an inline **Scan** button, so you can
see it work without installing anything.

The honest catch: one page is one product, so the cross-product **ring** signal has
nothing to chew on there. Rather than hide that, the extension **accumulates every
page you visit** into a session store (`POST /aggregate`) and re-runs the full
engine over everything seen so far (`GET /aggregate/scan`). The moment a ring spans
products you've browsed, a `🕸️ cross-product RING` notice upgrades the banner. It's
in-memory, process-local, deduped — a compact but real aggregation backend
(`reviewradar/aggregate.py`, tested in `tests/test_aggregate.py`, written up in
`docs/EXTENSION.md`). On a single page the banner says plainly that it's running
template + burst + account + prose, with ring building as you go.

═══════════════════════════════════════════════════════════════════════════════

## §8 · One engine, more tracks

The template + prose machinery isn't review-specific. `cluster-text` points it at
any text corpus:

```bash
python -m reviewradar cluster-text <docs.json|dir>
```

It surfaces reused skeletons in SEO content farms (Track E) or social bot posts
(Track H) — same thesis, different substrate: independent authors don't share a
skeleton, a spinning operation does. Shingling adapts down for short documents so a
three-line SEO template still clusters.

═══════════════════════════════════════════════════════════════════════════════

## §9 · Where it breaks

The blind spots are part of the design — full detail in
[`docs/WHERE_IT_FAILS.md`](docs/WHERE_IT_FAILS.md). The short version:

- **Viral launches look like bursts** — mitigated: burst never floors alone.
- **A single sophisticated review is invisible** by design — there's no cohort
  signature in one review, and chasing one would mean per-review guessing.
- **Sparse products carry little signal** — scored near 0 and tagged `sparse`
  rather than guessed at.
- **Platform metadata gaps** degrade gracefully to whatever's exposed.
- **The label is a proxy** — Yelp's "filtered" flag is adjacent to truth, not it.
- **"Hard to fake" means *cheaply*,** not *impossibly* — a buyer who pays full
  organic-crowd cost is, by construction, indistinguishable from one.

═══════════════════════════════════════════════════════════════════════════════

## §10 · Map of the code

```
reviewradar/
  models.py        Review / SignalScore / ProductScore + band thresholds
  ingest.py        dataset / CSV / extension-JSON → normalized reviews
  text_norm.py     skeleton normalisation + shingling (shared by signals 1 & 5)
  features/
    template.py    ❶ stdlib MinHash + LSH clustering (datasketch if present)
    burst.py       ❷ arrival series, robust z-score windows, rating concentration
    ring.py        ❸ bipartite graph, broad + tight dense-subgraph (networkx if present)
    account.py     ❹ per-reviewer behavioral features + provenance gate
    prose.py       ❺ filler + specificity (probabilistic)
  score.py         Scanner: precompute rings/profiles once; blend + coordination floor
  gendata.py       seeded synthetic labeled-corpus generator
  bakeoff.py       confusion matrix, precision/recall/FPR, per-signal breakdown
  report.py        terminal + self-contained HTML report (cluster drill-down, arrival plot)
  corpora.py       loaders for public labeled corpora (Ott; YelpChi pointers)
  ott.py           Ott review-level validation: prose AUC + template-quiet
  realeval.py      REAL Amazon background + injected campaigns: specificity + recall
  crosstrack.py    cross-track adapter: template+prose over any text corpus (Track E/H)
  aggregate.py     cross-page session store so the extension's RING signal can fire
  api.py           scoring API + /aggregate endpoints (FastAPI, stdlib http.server fallback)
  __main__.py      CLI: scan/bakeoff/serve/gen-data/demo/ott-eval/cluster-text/real-eval
  extension/       MV3 browser extension (content script + overlay + demo page)
data/              corpus pointers + download.sh (real corpora not committed)
tests/             41 tests — green on the stdlib AND the accelerated path
docs/              WHERE_IT_FAILS.md · EXTENSION.md
.github/workflows/ CI: tests on py3.10–3.13 (stdlib) + accelerated + mypy
```

### Scorecard

| Deliverable | Status |
|---|---|
| Working CLI — per-product suspicion + cluster drill-down + HTML report; FastAPI endpoint; MV3 overlay | ✅ shipped |
| **Bake-Off** (+5) | ✅ confusion matrix + per-signal P/R at the shipping threshold, **plus two real-corpus runs** — `ott-eval` (1,600 gold reviews) and `real-eval` (core ring+burst on real Amazon + injected campaigns: **FPR 0.002, recall 1.0**) |
| **Live Fire** (+5) | ✅ the extension + a self-contained demo page; the **ring** signal now fires via the cross-page aggregation backend (`/aggregate`) |
| **Open Source Ready** (+3) | ✅ MIT, **41 tests + CI** (py3.10–3.13, stdlib + accelerated + mypy clean), `CONTRIBUTING.md`, `pip install -e .`, loadable extension |
| Cross-track reuse (extra) | ➕ `cluster-text` runs the same template+prose engine over SEO/social corpora (Track E/H), adaptive shingling for short docs |

═══════════════════════════════════════════════════════════════════════════════

MIT licensed — see [LICENSE](LICENSE). Contributions welcome; start with
[CONTRIBUTING.md](CONTRIBUTING.md).
