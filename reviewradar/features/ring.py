"""Signal 3 — Reviewer ring (graph). The strongest signal, the hardest to fake.

Build a bipartite reviewer<->product graph over the *whole* dataset. The suspicious
structure is a dense block: a set of accounts that keep co-reviewing the same set of
otherwise-unrelated products together, far more than chance allows (the
FRAUDAR / dense-subgraph idea). Rings are robust to camouflage — padding a ring
account with a few honest reviews doesn't dissolve the dense block.

A single shared product is noise; a handful of unrelated shared products is a ring.
Rings are detected once for the dataset (``detect_rings``) and then attributed to
each product (``analyze``).

Pure-stdlib graph + greedy bicluster refinement; uses ``networkx`` for connected
components automatically if it is installed.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass

from ..models import Review, SignalScore

try:  # optional accelerator
    import networkx as _nx
    _HAVE_NX = True
except Exception:  # pragma: no cover
    _HAVE_NX = False


@dataclass
class RingConfig:
    min_shared_edge: int = 3        # two reviewers are linked if they share >= this many products
    min_ring_size: int = 4          # a ring needs at least this many accounts
    min_shared_products: int = 5    # ...co-reviewing at least this many products together
    max_pivot_degree: int = 600     # skip ultra-popular products when building pair counts
    max_iter: int = 12


@dataclass
class Ring:
    members: list[str]
    products: list[str]
    density: float                  # mean fraction of the shared core each member covers

    def to_dict(self) -> dict:
        return {
            "members": self.members,
            "n_members": len(self.members),
            "shared_products": self.products,
            "n_shared": len(self.products),
            "density": round(self.density, 3),
        }


def _reviewer_products(reviews: list[Review]) -> dict[str, set[str]]:
    rp: dict[str, set[str]] = defaultdict(set)
    for r in reviews:
        rp[r.reviewer_id].add(r.product_id)
    return rp


def _co_review_edges(rp: dict[str, set[str]], cfg: RingConfig) -> dict[frozenset, int]:
    """Pair-count via an inverted index: reviewers sharing each product co-occur.

    Products with more than ``max_pivot_degree`` reviewers are skipped for pair
    generation — they're cost bombs and, being blockbusters, poor ring evidence.
    """
    product_reviewers: dict[str, list[str]] = defaultdict(list)
    for rid, prods in rp.items():
        if len(prods) < 2:           # single-product accounts can't anchor a co-review ring
            continue
        for p in prods:
            product_reviewers[p].append(rid)

    pair_counts: dict[frozenset, int] = defaultdict(int)
    for p, revs in product_reviewers.items():
        if len(revs) > cfg.max_pivot_degree:
            continue
        for i in range(len(revs)):
            for j in range(i + 1, len(revs)):
                pair_counts[frozenset((revs[i], revs[j]))] += 1
    return {pair: c for pair, c in pair_counts.items() if c >= cfg.min_shared_edge}


def _components(edges: dict[frozenset, int]) -> list[set[str]]:
    adj: dict[str, set[str]] = defaultdict(set)
    for pair in edges:
        a, b = tuple(pair)
        adj[a].add(b)
        adj[b].add(a)
    if _HAVE_NX:
        g = _nx.Graph()
        g.add_edges_from(tuple(p) for p in edges)
        return [set(c) for c in _nx.connected_components(g)]
    seen: set[str] = set()
    comps = []
    for node in adj:
        if node in seen:
            continue
        stack, comp = [node], set()
        while stack:
            x = stack.pop()
            if x in seen:
                continue
            seen.add(x)
            comp.add(x)
            stack.extend(adj[x] - seen)
        comps.append(comp)
    return comps


def _refine_ring(members: set[str], rp: dict[str, set[str]], cfg: RingConfig) -> Ring | None:
    """Greedy bicluster refinement: alternately tighten the member set and the
    shared-product core until both stabilise."""
    members = set(members)
    core: set[str] = set()
    for _ in range(cfg.max_iter):
        support = Counter(p for m in members for p in rp[m])
        core = {p for p, c in support.items() if c >= cfg.min_ring_size}
        new_members = {m for m in members if len(rp[m] & core) >= cfg.min_shared_products}
        if len(new_members) < cfg.min_ring_size:
            return None
        if new_members == members:
            break
        members = new_members
    support = Counter(p for m in members for p in rp[m])
    core = {p for p, c in support.items() if c >= cfg.min_ring_size}
    if len(members) < cfg.min_ring_size or len(core) < cfg.min_shared_products:
        return None
    density = sum(len(rp[m] & core) for m in members) / (len(members) * len(core))
    return Ring(sorted(members), sorted(core), density)


def detect_rings(reviews: list[Review], cfg: RingConfig | None = None) -> list[Ring]:
    cfg = cfg or RingConfig()
    rp = _reviewer_products(reviews)
    edges = _co_review_edges(rp, cfg)
    rings: list[Ring] = []
    for comp in _components(edges):
        if len(comp) < cfg.min_ring_size:
            continue
        ring = _refine_ring(comp, rp, cfg)
        if ring:
            rings.append(ring)
    rings.sort(key=lambda r: (len(r.members), len(r.products), r.density), reverse=True)
    return rings


def analyze(reviews: list[Review], rings: list[Ring] | None = None,
            all_reviews: list[Review] | None = None,
            cfg: RingConfig | None = None) -> SignalScore:
    """Attribute detected rings to one product's review cohort.

    Pass pre-computed ``rings`` (detected once for the dataset). If omitted, rings
    are detected from ``all_reviews`` (or, as a last resort, the product's own
    reviews — which cannot reveal cross-product rings, so prefer passing them in).
    """
    cfg = cfg or RingConfig()
    weight = 0.24
    if rings is None:
        rings = detect_rings(all_reviews or reviews, cfg)

    n = len(reviews)
    if n == 0:
        return SignalScore("ring", 0.0, weight, [], {"rings": []})

    members_here = {r.reviewer_id for r in reviews}
    best = None
    for ring in rings:
        overlap = members_here & set(ring.members)
        if len(overlap) < 2:
            continue
        ring_reviews = sum(1 for r in reviews if r.reviewer_id in overlap)
        frac = ring_reviews / n
        cand = (frac, ring, overlap, ring_reviews)
        if best is None or cand[0] > best[0]:
            best = cand

    if best is None:
        return SignalScore("ring", 0.0, weight, [], {"rings": [r.to_dict() for r in rings[:3]]})

    frac, ring, overlap, ring_reviews = best
    score = min(1.0, frac * (0.6 + 0.4 * ring.density) + (0.1 if len(overlap) >= cfg.min_ring_size else 0.0))
    evidence = [
        f"{len(overlap)} accounts from a {len(ring.members)}-member ring "
        f"(co-reviewing {len(ring.products)} shared products) wrote "
        f"{ring_reviews} of this product's {n} reviews"
    ]
    detail = {
        "ring_members_here": sorted(overlap),
        "ring_size": len(ring.members),
        "shared_products": ring.products,
        "ring_density": round(ring.density, 3),
        "ring_review_fraction": round(frac, 3),
        "rings": [ring.to_dict()],
    }
    return SignalScore("ring", round(score, 4), weight, evidence, detail)
