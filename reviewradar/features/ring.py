"""Signal 3 — Reviewer ring (graph). The strongest signal, the hardest to fake.

Build a bipartite reviewer<->product graph over the *whole* dataset. The suspicious
structure is a dense block: a set of accounts that keep co-reviewing the same set of
otherwise-unrelated products together, far more than chance allows (the
FRAUDAR / dense-subgraph idea). Rings are robust to camouflage — padding a ring
account with a few honest reviews doesn't dissolve the dense block.

Two detectors run and their results are merged:

* **Broad path** — accounts linked when they share >= ``min_shared_edge`` products,
  then a greedy bicluster refinement keeps blocks of >= ``min_ring_size`` accounts
  sharing >= ``min_shared_products`` products. Catches wide rings (the classic case).

* **Tight / dense path** (closes the ring-sparsity blind spot) — a large block of
  *thin* accounts that co-review as few as ``tight_min_shared`` (default 2) products.
  A real ring that spreads thin across only two products produces no broad-path
  edges at all, so it was previously invisible. The discriminator that keeps this
  from firing on legitimate complementary purchases ("phone" + "case", bought
  together by thousands of *aged, verified* buyers) is **account thinness**: only
  accounts above ``tight_thin_threshold`` are counted, so a dense block of new,
  unverified, single-rating accounts on two products is flagged while an organic
  complementary-purchase cluster is not.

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
    # --- broad path -----------------------------------------------------------
    min_shared_edge: int = 3        # two reviewers are linked if they share >= this many products
    min_ring_size: int = 4          # a ring needs at least this many accounts
    min_shared_products: int = 5    # ...co-reviewing at least this many products together
    max_pivot_degree: int = 600     # skip ultra-popular products when building pair counts
    max_iter: int = 12
    # --- tight / dense small-block path (ring-sparsity fix) -------------------
    tight_min_accounts: int = 6     # a small dense block needs >= this many accounts...
    tight_min_shared: int = 2       # ...co-reviewing as few as 2 products
    tight_thin_threshold: float = 0.5   # but ONLY thin accounts count (gates legit complementary buys)
    tight_max_products_per_acct: int = 8  # thin ring accounts review few products; bounds cost
    tight_min_density: float = 0.6  # block members must cover this fraction of the shared core
    strong_block_accounts: int = 8  # a dense thin block this big floors to "coordinated"
    merge_overlap_jaccard: float = 0.5  # merge rings whose member sets overlap this much
    max_blocks_for_merge: int = 4000


@dataclass
class Ring:
    members: list[str]
    products: list[str]
    density: float                  # mean fraction of the shared core each member covers
    kind: str = "broad"             # "broad" | "tight"

    def to_dict(self) -> dict:
        return {
            "members": self.members,
            "n_members": len(self.members),
            "shared_products": self.products,
            "n_shared": len(self.products),
            "density": round(self.density, 3),
            "kind": self.kind,
        }


def _reviewer_products(reviews: list[Review]) -> dict[str, set[str]]:
    rp: dict[str, set[str]] = defaultdict(set)
    for r in reviews:
        rp[r.reviewer_id].add(r.product_id)
    return rp


# --- broad path ---------------------------------------------------------------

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
    return Ring(sorted(members), sorted(core), density, kind="broad")


# --- tight / dense small-block path -------------------------------------------

def _tight_blocks(rp: dict[str, set[str]], thinness: dict[str, float],
                  cfg: RingConfig) -> list[Ring]:
    """Find small, dense blocks of THIN accounts co-reviewing >= ``tight_min_shared``
    products. Only thin accounts are counted, so a legitimate complementary-purchase
    cluster of aged/verified buyers never forms a block. Cost is bounded because thin
    accounts (by definition low-activity) review few products."""
    if not thinness:
        return []

    # product-pair -> set of thin reviewers who reviewed BOTH products of the pair
    pair_reviewers: dict[tuple[str, str], set[str]] = defaultdict(set)
    for rid, prods in rp.items():
        if thinness.get(rid, 0.0) < cfg.tight_thin_threshold:
            continue
        if not (2 <= len(prods) <= cfg.tight_max_products_per_acct):
            continue
        pl = sorted(prods)
        for i in range(len(pl)):
            for j in range(i + 1, len(pl)):
                pair_reviewers[(pl[i], pl[j])].add(rid)

    blocks = [(set(revs), {p1, p2})
              for (p1, p2), revs in pair_reviewers.items()
              if len(revs) >= cfg.tight_min_accounts]
    blocks = _merge_blocks(blocks, cfg)

    rings: list[Ring] = []
    for members, products in blocks:
        if len(members) < cfg.tight_min_accounts or len(products) < cfg.tight_min_shared:
            continue
        density = sum(len(rp[m] & products) for m in members) / (len(members) * len(products))
        if density < cfg.tight_min_density:
            continue
        rings.append(Ring(sorted(members), sorted(products), density, kind="tight"))
    return rings


def _merge_blocks(blocks: list[tuple[set[str], set[str]]],
                  cfg: RingConfig) -> list[tuple[set[str], set[str]]]:
    """Merge blocks that describe the same ring seen through different product-pairs
    (high member overlap) into one block with the union of members and products."""
    if len(blocks) <= 1:
        return blocks
    if len(blocks) > cfg.max_blocks_for_merge:
        # Safety valve: merge any blocks sharing a member (cheaper, slightly looser).
        return _merge_blocks_by_shared_member(blocks)

    parent = list(range(len(blocks)))

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a, b):
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[ra] = rb

    for i in range(len(blocks)):
        mi = blocks[i][0]
        for j in range(i + 1, len(blocks)):
            mj = blocks[j][0]
            inter = len(mi & mj)
            if not inter:
                continue
            jacc = inter / len(mi | mj)
            if jacc >= cfg.merge_overlap_jaccard or inter >= cfg.tight_min_accounts:
                union(i, j)

    groups: dict[int, tuple[set[str], set[str]]] = {}
    for idx in range(len(blocks)):
        root = find(idx)
        m, p = blocks[idx]
        if root not in groups:
            groups[root] = (set(m), set(p))
        else:
            groups[root][0].update(m)
            groups[root][1].update(p)
    return list(groups.values())


def _merge_blocks_by_shared_member(blocks):
    member_to_blocks: dict[str, list[int]] = defaultdict(list)
    for idx, (m, _) in enumerate(blocks):
        for acct in m:
            member_to_blocks[acct].append(idx)
    parent = list(range(len(blocks)))

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for idxs in member_to_blocks.values():
        for k in range(1, len(idxs)):
            a, b = find(idxs[0]), find(idxs[k])
            if a != b:
                parent[a] = b
    groups: dict[int, tuple[set[str], set[str]]] = {}
    for idx in range(len(blocks)):
        root = find(idx)
        m, p = blocks[idx]
        if root not in groups:
            groups[root] = (set(m), set(p))
        else:
            groups[root][0].update(m)
            groups[root][1].update(p)
    return list(groups.values())


# --- combine + dedup ----------------------------------------------------------

def _dedup_rings(rings: list[Ring], cfg: RingConfig) -> list[Ring]:
    """Drop a ring whose members are largely covered by a kept ring with at least as
    many shared products (keeps the broad ring, drops its tight shadows)."""
    rings = sorted(rings, key=lambda r: (len(r.products), len(r.members), r.density),
                   reverse=True)
    kept: list[Ring] = []
    for r in rings:
        rset = set(r.members)
        redundant = False
        for k in kept:
            kset = set(k.members)
            inter = len(rset & kset)
            if inter and inter / len(rset) >= 0.8 and len(k.products) >= len(r.products):
                redundant = True
                break
        if not redundant:
            kept.append(r)
    return kept


def detect_rings(reviews: list[Review], cfg: RingConfig | None = None,
                 thinness: dict[str, float] | None = None) -> list[Ring]:
    """Detect reviewer rings (broad + tight/dense). Pass ``thinness`` (reviewer_id ->
    0..1, from ``account.build_profiles``) to enable the tight small-block path that
    catches rings spread thin across only a couple of products."""
    cfg = cfg or RingConfig()
    rp = _reviewer_products(reviews)

    rings: list[Ring] = []
    edges = _co_review_edges(rp, cfg)
    for comp in _components(edges):
        if len(comp) < cfg.min_ring_size:
            continue
        ring = _refine_ring(comp, rp, cfg)
        if ring:
            rings.append(ring)

    rings.extend(_tight_blocks(rp, thinness or {}, cfg))
    rings = _dedup_rings(rings, cfg)
    rings.sort(key=lambda r: (len(r.members), len(r.products), r.density), reverse=True)
    return rings


# --- attribution to one product's cohort --------------------------------------

def analyze(reviews: list[Review], rings: list[Ring] | None = None,
            all_reviews: list[Review] | None = None,
            cfg: RingConfig | None = None,
            thinness: dict[str, float] | None = None) -> SignalScore:
    """Attribute detected rings to one product's review cohort.

    Pass pre-computed ``rings`` (detected once for the dataset). If omitted, rings
    are detected from ``all_reviews`` (or, as a last resort, the product's own
    reviews — which cannot reveal cross-product rings, so prefer passing them in).
    """
    cfg = cfg or RingConfig()
    weight = 0.24
    if rings is None:
        rings = detect_rings(all_reviews or reviews, cfg, thinness)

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
        n_here, n_shared = len(overlap), len(ring.products)
        broad = n_here >= 4 and n_shared >= cfg.min_shared_products
        tight = (n_here >= cfg.tight_min_accounts and n_shared >= cfg.tight_min_shared
                 and ring.density >= cfg.tight_min_density)
        verifiable = broad or tight
        strong = broad or (tight and n_here >= cfg.strong_block_accounts)
        frac = ring_reviews / n
        # rank: prefer a verifiable/strong structure, then by review share.
        rank = (1 if strong else 0, 1 if verifiable else 0, frac)
        cand = (rank, frac, ring, overlap, ring_reviews, verifiable, strong)
        if best is None or cand[0] > best[0]:
            best = cand

    if best is None:
        return SignalScore("ring", 0.0, weight, [], {"rings": [r.to_dict() for r in rings[:3]]})

    _, frac, ring, overlap, ring_reviews, verifiable, strong = best
    score = min(1.0, frac * (0.6 + 0.4 * ring.density)
                + (0.1 if len(overlap) >= cfg.min_ring_size else 0.0))
    evidence = [
        f"{len(overlap)} accounts from a {len(ring.members)}-member {ring.kind} ring "
        f"(co-reviewing {len(ring.products)} shared products) wrote "
        f"{ring_reviews} of this product's {n} reviews"
    ]
    detail = {
        "ring_members_here": sorted(overlap),
        "n_members_here": len(overlap),
        "ring_size": len(ring.members),
        "shared_products": ring.products,
        "ring_density": round(ring.density, 3),
        "ring_review_fraction": round(frac, 3),
        "ring_kind": ring.kind,
        "verifiable": verifiable,
        "strong": strong,
        "rings": [ring.to_dict()],
    }
    return SignalScore("ring", round(score, 4), weight, evidence, detail)
