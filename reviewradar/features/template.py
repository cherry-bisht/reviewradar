"""Signal 1 — Template reuse (structural near-duplicate clustering).

Bot and paid campaigns reuse a *skeleton*: the same clause order with the product
name / numbers swapped into slots. We normalise that skeleton away from the
content, shingle it, MinHash each review, and bucket with LSH. A cluster of reviews
whose structural similarity is far above the product's background rate is the
signal — not the words themselves.

Pure-stdlib MinHash + LSH by default; uses ``datasketch`` automatically if it is
installed.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass

from ..models import Review, SignalScore
from ..text_norm import normalize, shingles

try:  # optional accelerator
    from datasketch import MinHash as _DSMinHash, MinHashLSH as _DSLSH  # noqa: F401
    _HAVE_DATASKETCH = True
except Exception:  # pragma: no cover - exercised only when lib absent
    _HAVE_DATASKETCH = False

_MERSENNE = (1 << 61) - 1


def _perm_params(num_perm: int) -> list[tuple[int, int]]:
    """Deterministic (a, b) pairs for the universal hash family (no RNG state)."""
    params = []
    seed = 0x9E3779B97F4A7C15
    for i in range(num_perm):
        h = hashlib.blake2b(f"perm:{i}:{seed}".encode(), digest_size=16).digest()
        a = (int.from_bytes(h[:8], "big") % (_MERSENNE - 1)) + 1
        b = int.from_bytes(h[8:], "big") % _MERSENNE
        params.append((a, b))
    return params


def _shingle_hash(s: str) -> int:
    return int.from_bytes(hashlib.blake2b(s.encode(), digest_size=8).digest(), "big")


class _PureMinHash:
    def __init__(self, num_perm: int = 128):
        self.num_perm = num_perm
        self.params = _perm_params(num_perm)

    def signature(self, shingle_set: set[str]) -> tuple[int, ...]:
        if not shingle_set:
            return tuple([_MERSENNE] * self.num_perm)
        base = [_shingle_hash(s) for s in shingle_set]
        sig = []
        for a, b in self.params:
            sig.append(min(((a * x + b) % _MERSENNE) for x in base))
        return tuple(sig)


def estimated_jaccard(sig_a: tuple[int, ...], sig_b: tuple[int, ...]) -> float:
    if not sig_a:
        return 0.0
    same = sum(1 for x, y in zip(sig_a, sig_b) if x == y)
    return same / len(sig_a)


class _UnionFind:
    def __init__(self, n: int):
        self.p = list(range(n))

    def find(self, x: int) -> int:
        while self.p[x] != x:
            self.p[x] = self.p[self.p[x]]
            x = self.p[x]
        return x

    def union(self, a: int, b: int) -> None:
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.p[ra] = rb


@dataclass
class TemplateConfig:
    num_perm: int = 128
    bands: int = 32          # bands * rows == num_perm; threshold ~ (1/bands)^(1/rows)
    rows: int = 4
    shingle_k: int = 3
    confirm_jaccard: float = 0.5    # candidate pairs must clear this to form an edge
    min_cluster_size: int = 3


def _candidate_pairs(sigs: list[tuple[int, ...]], cfg: TemplateConfig) -> set[tuple[int, int]]:
    """LSH banding -> candidate pairs that collide in at least one band."""
    pairs: set[tuple[int, int]] = set()
    for band in range(cfg.bands):
        buckets: dict[tuple, list[int]] = {}
        lo = band * cfg.rows
        hi = lo + cfg.rows
        for idx, sig in enumerate(sigs):
            key = (band,) + sig[lo:hi]
            buckets.setdefault(key, []).append(idx)
        for members in buckets.values():
            if len(members) < 2:
                continue
            for i in range(len(members)):
                for j in range(i + 1, len(members)):
                    pairs.add((members[i], members[j]))
    return pairs


def _build_minhashes_ds(shings: list[set[str]], cfg: TemplateConfig):
    from datasketch import MinHash
    mhs = []
    for s in shings:
        m = MinHash(num_perm=cfg.num_perm)
        for sh in s:
            m.update(sh.encode("utf-8"))
        mhs.append(m)
    return mhs


def _candidate_pairs_ds(mhs, cfg: TemplateConfig) -> set[tuple[int, int]]:
    from datasketch import MinHashLSH
    lsh = MinHashLSH(threshold=cfg.confirm_jaccard, num_perm=cfg.num_perm)
    for i, m in enumerate(mhs):
        lsh.insert(str(i), m)
    pairs: set[tuple[int, int]] = set()
    for i, m in enumerate(mhs):
        for key in lsh.query(m):
            j = int(key)
            if i < j:
                pairs.add((i, j))
            elif j < i:
                pairs.add((j, i))
    return pairs


def cluster(reviews: list[Review], product_name: str | None = None,
            cfg: TemplateConfig | None = None) -> list[dict]:
    """Return structural near-duplicate clusters.

    Each cluster dict: ``{members:[idx...], size, avg_jaccard, representative:(i,j)}``.

    Uses ``datasketch`` (MinHash + MinHashLSH) when available, else the bundled
    pure-Python MinHash/LSH. Both produce the same kind of candidate pairs, which
    are then confirmed by estimated Jaccard before forming a cluster edge.
    """
    cfg = cfg or TemplateConfig()
    norms = [normalize(r.text, product_name) for r in reviews]
    shings = [shingles(n, cfg.shingle_k) for n in norms]

    if _HAVE_DATASKETCH:
        mhs = _build_minhashes_ds(shings, cfg)
        candidates = _candidate_pairs_ds(mhs, cfg)
        def jacc(a: int, b: int) -> float:
            return mhs[a].jaccard(mhs[b])
    else:
        mh = _PureMinHash(cfg.num_perm)
        sigs = [mh.signature(s) for s in shings]
        candidates = _candidate_pairs(sigs, cfg)
        def jacc(a: int, b: int) -> float:
            return estimated_jaccard(sigs[a], sigs[b])

    uf = _UnionFind(len(reviews))
    edge_sims: dict[tuple[int, int], float] = {}
    for a, b in candidates:
        j = jacc(a, b)
        if j >= cfg.confirm_jaccard:
            uf.union(a, b)
            edge_sims[(a, b)] = j

    groups: dict[int, list[int]] = {}
    for i in range(len(reviews)):
        groups.setdefault(uf.find(i), []).append(i)

    clusters = []
    for members in groups.values():
        if len(members) < cfg.min_cluster_size:
            continue
        member_set = set(members)
        sims = [s for (a, b), s in edge_sims.items() if a in member_set and b in member_set]
        avg_j = sum(sims) / len(sims) if sims else cfg.confirm_jaccard
        rep = max(((a, b) for (a, b) in edge_sims if a in member_set and b in member_set),
                  key=lambda e: edge_sims[e], default=(members[0], members[1]))
        clusters.append({
            "members": sorted(members),
            "size": len(members),
            "avg_jaccard": round(avg_j, 3),
            "representative": rep,
        })
    clusters.sort(key=_cluster_size, reverse=True)
    return clusters


def _cluster_size(c: dict) -> int:
    return int(c["size"])


def analyze(reviews: list[Review], product_name: str | None = None,
            cfg: TemplateConfig | None = None) -> SignalScore:
    cfg = cfg or TemplateConfig()
    n = len(reviews)
    weight = 0.28
    if n < cfg.min_cluster_size:
        return SignalScore("template", 0.0, weight, [], {"clusters": [], "engine": _engine()})

    clusters = cluster(reviews, product_name, cfg)
    clustered_mass = sum(c["size"] for c in clusters)
    frac = clustered_mass / n if n else 0.0

    largest = clusters[0]["size"] if clusters else 0
    tightness = clusters[0]["avg_jaccard"] if clusters else 0.0
    score = min(1.0, frac * (0.6 + 0.4 * tightness) + (0.15 if largest >= max(5, 0.1 * n) else 0.0))

    evidence = []
    detail = {
        "n_clusters": len(clusters),
        "clustered_fraction": round(frac, 3),
        "largest_cluster": largest,
        "engine": _engine(),
        "clusters": clusters[:10],
    }
    if clusters:
        c0 = clusters[0]
        i, j = c0["representative"]
        evidence.append(
            f"{clustered_mass} of {n} reviews share a reused skeleton across "
            f"{len(clusters)} cluster(s); largest = {largest} reviews "
            f"(~{int(c0['avg_jaccard']*100)}% structural match)"
        )
        detail["representative_pair"] = [reviews[i].text, reviews[j].text]
    return SignalScore("template", round(score, 4), weight, evidence, detail)


def _engine() -> str:
    return "datasketch" if _HAVE_DATASKETCH else "stdlib-minhash"
