# Where ReviewRadar fails (read this)

Stating the blind spots is part of the design. ReviewRadar outputs a calibrated
suspicion score with evidence, never a per-review "guilty" verdict — and the honest
limits below matter more here than for binary-fact tools.

## 1. Viral launches look like bursts
A genuinely popular product can spike in reviews. **Mitigation:** burst *alone*
never floors the score (`score.py:_coordination_floor` excludes burst). It must
co-occur with template reuse, a ring, or thin accounts. The bundled
`viral-clean-product` is exactly this case — it trips the burst signal and still
scores **clean** because nothing structural corroborates it. Verify with:
```
python -m reviewradar scan data/reviews.json --all | grep viral
```

## 2. Single sophisticated reviews are invisible by design
One well-crafted paid review, on an aged account, posted slowly, with original text
and no ring, has **no cohort signature** and will not be caught. ReviewRadar detects
*campaigns*, not lone wolves. This is the deliberate consequence of changing the
unit of analysis from the review to the cohort — and it's why per-review accuracy is
not a metric we optimise.

## 3. Sparse products carry little signal
A product with a handful of reviews can't support burst/ring statistics. Below
`ScanConfig.sparse_min_reviews` (default 10) the score is capped near 0 and the
product is tagged `sparse` rather than guessed at. The bundled `sparse-product-*`
items demonstrate this.

## 4. Platform metadata gaps
Verified-purchase flags and reliable account ages aren't always scrapeable. The
account-behavior signal **degrades gracefully**: each per-reviewer thinness
component is dropped from the average when its metadata is absent
(`features/account.py:ReviewerProfile.thinness`), rather than assuming the worst.
On a live single page the ring signal can't fire at all (it's cross-product); the
extension banner says so explicitly.

## 5. The label is a proxy
On real corpora (e.g. Yelp's filtered-review flag), "platform-filtered" ≈
"coordinated/fake" but is **not identical** to ground truth. We report metrics as
*adjacent to* truth, not as truth. Treat the bake-off numbers as calibration, not
certification.

## 6. Adversarial adaptation (the economic argument, and its limit)
To evade burst + ring + template, an operation must slow down, use aged independent
accounts, and write every review from scratch — which destroys the cost advantage of
buying reviews. That makes the signal *expensive* to fake, not *impossible*. A
well-funded operation that truly behaves like an organic crowd is, by construction,
indistinguishable from one — and at that point it has paid roughly what an organic
crowd costs. We claim "hard to fake cheaply", never "impossible to fake".

## 7. Thresholds are calibrated, not universal
The weights and band cuts (0.30 / 0.55) were set against the synthetic corpus and
should be re-calibrated per platform with a labeled sample. The bake-off reports at
the **shipping** threshold (0.30), not an F1-optimal one, precisely so this choice
is visible and auditable.
