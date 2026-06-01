"""Deterministic synthetic corpus generator.

Produces a *labeled* review dataset so the engine and the bake-off have something
realistic to run on without downloading external corpora. It injects the exact
coordination structures ReviewRadar is built to catch — and, crucially, the
honest-but-tricky negatives it must NOT flag:

  * coordinated products  — template cluster + launch burst + reviewer ring + thin
                            accounts, padded with organic camouflage  (label = 1)
  * clean products        — organic Poisson arrivals, diverse text, verified  (0)
  * a viral-but-clean     — a genuine launch burst, diverse text, no ring       (0)
  * sparse products       — too few reviews to judge                            (0)

Fully seeded: same seed -> identical corpus (no wall-clock, reproducible bake-off).
"""

from __future__ import annotations

import json
import random
from datetime import datetime, timedelta, timezone
from pathlib import Path

_BASE = datetime(2024, 1, 1, tzinfo=timezone.utc)


def _day(offset: float) -> str:
    return (_BASE + timedelta(days=offset)).isoformat()


# --- clean / organic text -------------------------------------------------------
# Real organic reviews have HIGH lexical diversity. We build each from several
# independently-sampled fragments (many carrying a random number/unit), so any two
# clean reviews share few 3-shingles and never chain into a template cluster. This
# is what makes the bundled "clean" products genuinely clean — see the bake-off.
_FRAG = [
    "bought this for my {n} year old", "picked it up at a {n} percent off sale",
    "been using it for {n} weeks now", "this is my {n} order of these",
    "set up took about {n} minutes", "shipped in {n} days, well packed",
    "the {n} inch size fits my shelf", "battery gives me about {n} hours per charge",
    "took {n} days to fully break in", "the strap measures {n} inches, a touch short",
    "weighs roughly {n} lbs so travel is easy", "the cord is only {n} ft long",
    "holds {n} oz without a single leak", "screen stays readable at {n} percent brightness",
    "handle warms up after {n} minutes of use", "still going strong after {n} washes",
    "the {n} speed settings each do something different", "charges from empty in {n} minutes",
    "swallows a {n} inch laptop with room to spare", "blade kept its edge for {n} months",
    "my partner borrows it about {n} times a week", "returned the first unit, the {n}nd works fine",
    "compared it against {n} others before buying", "the warranty covers {n} years",
    "noticeably quieter than my old {n} dollar one", "the app paired on the {n} try",
    "color held up after {n} months outdoors", "fits {n} cups which is plenty for us",
    "honestly underwhelmed for the price", "exceeded what I expected from the photos",
    "customer support sorted my issue politely", "the instructions could be clearer",
    "packaging was a bit flimsy on arrival", "cleanup is genuinely a breeze",
    "it replaced two other gadgets on my counter", "wish it came in darker colors",
    "scratches show more than I would like", "the buttons feel reassuringly solid",
    "a little louder than the listing suggests", "grip is comfortable even with gloves",
]
_TAIL = [
    "Would buy from this brand again.", "Hope it lasts past the warranty.",
    "Docking a star for the smell out of the box.", "Solid for everyday use.",
    "Not perfect but I have no real regrets.", "Doing exactly what I needed.",
    "Time will tell on durability.", "Recommended with minor caveats.",
    "Glad I waited for the reviews first.", "My second one for the office.",
    "", "", "",
]


def _clean_text(rng: random.Random) -> str:
    k = rng.randint(2, 4)
    frags = rng.sample(_FRAG, k)
    parts = []
    for f in frags:
        parts.append(f.format(n=rng.randint(2, 96)) if "{n}" in f else f)
    s = ", ".join(parts) + "."
    tail = rng.choice(_TAIL)
    if tail:
        s += " " + tail
    return s[0].upper() + s[1:]


# --- coordinated text: ONE skeleton, light synonym spin (skeleton survives) -----
# A real campaign reuses a skeleton near-verbatim with a few synonym swaps. Only a
# handful of slots vary, so every campaign review collides under MinHash even though
# no two are identical. (Deliberately generic: no numbers/units -> trips prose too.)
_SPIN = {
    "happy": ["happy", "pleased", "satisfied", "impressed"],
    "great": ["great", "perfectly", "flawlessly", "so well"],
    "recommend": ["highly recommend", "would recommend", "definitely recommend"],
}


def _spun_text(rng: random.Random, product: str) -> str:
    g = lambda k: rng.choice(_SPIN[k])
    return (
        f"I purchased this {product} and I am really {g('happy')} with it. "
        f"It works {g('great')} and the build quality is excellent. "
        f"{g('recommend')} this to anyone looking for one, will be buying again!"
    )


def _ts_spread(rng: random.Random, start: float, span: float, n: int, front_load: float = 0.0) -> list[float]:
    out = []
    for _ in range(n):
        u = rng.random()
        if front_load:
            u = u ** (1 + front_load)
        out.append(start + u * span)
    return out


def generate(seed: int = 7,
             n_coordinated: int = 8,
             n_clean: int = 20,
             n_sparse: int = 6,
             n_sparse_ring: int = 2) -> tuple[list[dict], dict[str, int]]:
    rng = random.Random(seed)
    reviews: list[dict] = []
    labels: dict[str, int] = {}

    coord_ids = [f"coord-product-{i+1:02d}" for i in range(n_coordinated)]

    ring_size = 25
    ring_accounts = [f"ring-acct-{i+1:02d}" for i in range(ring_size)]
    # Large pool so organic reviewers almost never co-review the same products by
    # chance -> no spurious rings (real reviewers overwhelmingly review few items).
    clean_pool = [f"u{n:06d}" for n in range(1, 200001)]

    # ---- coordinated products -------------------------------------------------
    for ci, pid in enumerate(coord_ids):
        labels[pid] = 1
        launch = rng.uniform(40, 600)
        burst_start = launch + 3
        burst_span = rng.uniform(7, 11)

        ts = _ts_spread(rng, burst_start, burst_span, ring_size)
        for acct, t in zip(ring_accounts, ts):
            reviews.append(dict(
                product_id=pid, reviewer_id=acct, rating=5,
                timestamp=_day(t), text=_spun_text(rng, "product"),
                verified_purchase=False, account_age_days=rng.randint(1, 20),
            ))

        n_extra = rng.randint(15, 30)
        for k in range(n_extra):
            acct = f"thin-{ci:02d}-{k:03d}"
            t = rng.uniform(burst_start, burst_start + burst_span)
            reviews.append(dict(
                product_id=pid, reviewer_id=acct, rating=5,
                timestamp=_day(t), text=_spun_text(rng, "product"),
                verified_purchase=False, account_age_days=rng.randint(1, 25),
            ))

        # organic camouflage — present but a minority, as in real egregious campaigns
        n_camo = rng.randint(40, 90)
        for t in _ts_spread(rng, launch, 400, n_camo, front_load=0.3):
            reviews.append(dict(
                product_id=pid, reviewer_id=rng.choice(clean_pool),
                rating=rng.choices([5, 4, 3, 2, 1], weights=[40, 30, 15, 8, 7])[0],
                timestamp=_day(t), text=_clean_text(rng),
                verified_purchase=rng.random() < 0.85,
                account_age_days=rng.randint(120, 2500),
            ))

    # ---- clean products -------------------------------------------------------
    for di in range(n_clean):
        pid = f"clean-product-{di+1:02d}"
        labels[pid] = 0
        n = rng.choice([180, 320, 520, 900, 1400, 2940])
        launch = rng.uniform(50, 650)
        active = min(700 - launch + 60, 760)
        for t in _ts_spread(rng, launch, active, n, front_load=0.2):
            reviews.append(dict(
                product_id=pid, reviewer_id=rng.choice(clean_pool),
                rating=rng.choices([5, 4, 3, 2, 1], weights=[42, 28, 14, 8, 8])[0],
                timestamp=_day(t), text=_clean_text(rng),
                verified_purchase=rng.random() < 0.88,
                account_age_days=rng.randint(90, 3000),
            ))

    # ---- viral-but-clean: a real launch spike, diverse text, no ring ----------
    pid = "viral-clean-product"
    labels[pid] = 0
    launch = 120.0
    n_viral = 600
    burst_n = int(n_viral * 0.7)
    for t in _ts_spread(rng, launch, 9, burst_n):
        reviews.append(dict(
            product_id=pid, reviewer_id=rng.choice(clean_pool),
            rating=rng.choices([5, 4, 3, 2, 1], weights=[45, 27, 13, 8, 7])[0],
            timestamp=_day(t), text=_clean_text(rng),
            verified_purchase=rng.random() < 0.9, account_age_days=rng.randint(90, 3000),
        ))
    for t in _ts_spread(rng, launch + 9, 300, n_viral - burst_n):
        reviews.append(dict(
            product_id=pid, reviewer_id=rng.choice(clean_pool),
            rating=rng.choices([5, 4, 3, 2, 1], weights=[40, 30, 15, 8, 7])[0],
            timestamp=_day(t), text=_clean_text(rng),
            verified_purchase=rng.random() < 0.9, account_age_days=rng.randint(90, 3000),
        ))

    # ---- sparse-ring campaign (the ring-sparsity adversarial case) -----------
    # A thin ring that co-reviews ONLY 2 products, with VARIED text (template stays
    # quiet) spread over weeks (burst stays quiet). Detection must rely entirely on
    # the tight/dense reviewer-ring path — the case the broad path used to miss.
    sr_products = [f"sparsering-product-{i+1:02d}" for i in range(n_sparse_ring)]
    sr_accounts = [f"sparsering-acct-{i+1:02d}" for i in range(18)]
    sr_launch = rng.uniform(60, 500)
    for pid in sr_products:
        labels[pid] = 1
        for acct in sr_accounts:                      # the thin ring, on every sr product
            reviews.append(dict(
                product_id=pid, reviewer_id=acct, rating=5,
                timestamp=_day(sr_launch + rng.uniform(0, 60)),   # spread -> weak burst
                text=_clean_text(rng),                            # varied -> weak template
                verified_purchase=False, account_age_days=rng.randint(1, 25),
            ))
        for _ in range(rng.randint(20, 40)):          # organic camouflage
            reviews.append(dict(
                product_id=pid, reviewer_id=rng.choice(clean_pool),
                rating=rng.choices([5, 4, 3, 2, 1], weights=[40, 30, 15, 8, 7])[0],
                timestamp=_day(sr_launch + rng.uniform(0, 220)), text=_clean_text(rng),
                verified_purchase=rng.random() < 0.85, account_age_days=rng.randint(120, 2500),
            ))

    # ---- sparse products ------------------------------------------------------
    for si in range(n_sparse):
        pid = f"sparse-product-{si+1:02d}"
        labels[pid] = 0
        n = rng.randint(4, 9)
        for t in _ts_spread(rng, rng.uniform(50, 600), 200, n):
            reviews.append(dict(
                product_id=pid, reviewer_id=rng.choice(clean_pool),
                rating=rng.choices([5, 4, 3, 2, 1], weights=[40, 30, 15, 8, 7])[0],
                timestamp=_day(t), text=_clean_text(rng),
                verified_purchase=rng.random() < 0.85, account_age_days=rng.randint(90, 3000),
            ))

    rng.shuffle(reviews)
    return reviews, labels


def main(argv: list[str] | None = None) -> int:
    import argparse
    ap = argparse.ArgumentParser(description="Generate a labeled synthetic review corpus.")
    ap.add_argument("--out", default="data/reviews.json")
    ap.add_argument("--labels", default="data/labels.json")
    ap.add_argument("--seed", type=int, default=7)
    args = ap.parse_args(argv)

    reviews, labels = generate(seed=args.seed)
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(json.dumps(reviews, indent=0), encoding="utf-8")
    Path(args.labels).write_text(json.dumps(labels, indent=2), encoding="utf-8")
    pos = sum(labels.values())
    print(f"wrote {len(reviews)} reviews across {len(labels)} products "
          f"({pos} coordinated / {len(labels)-pos} clean) -> {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
