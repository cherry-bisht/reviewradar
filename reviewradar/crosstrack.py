"""Cross-track adapter — the template+prose engine over a generic text corpus.

ReviewRadar's structural-template detector ("do many items share one skeleton beyond
chance?") is not specific to reviews. The same MinHash/LSH clustering that catches a
paid review campaign catches:

  * **Track E — SEO content farms**: many pages spun from one article skeleton.
  * **Track H — social**: a botnet posting the same message with light spin.

This adapter runs the *existing* engine (``features.template`` + ``features.prose``)
over a list of plain documents — no per-document "AI or not" call, same cohort-level
thesis: independent authors don't reuse a skeleton; a spinning operation does.

Input: a JSON list of strings, or a list of ``{"id":..., "text":...}`` objects, or a
``.txt``/``.md`` directory (one document per file). Output: template clusters (the
reused skeletons) + a corpus-level prose-register summary.

CLI:  python -m reviewradar cluster-text <path> [--k 4] [--threshold 0.5] [--json out]
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from .models import Review
from .features import template, prose

_EPOCH = datetime.fromtimestamp(0, tz=timezone.utc)


def _docs_to_reviews(docs: list[tuple[str, str]]) -> list[Review]:
    """Wrap (id, text) docs as Reviews so the existing signal code applies verbatim."""
    return [Review(product_id="corpus", reviewer_id=did, rating=0.0,
                   timestamp=_EPOCH, text=text, raw={"doc_id": did})
            for did, text in docs]


def load_documents(path: str | Path) -> list[tuple[str, str]]:
    p = Path(path)
    if p.is_dir():
        out = []
        for f in sorted(p.rglob("*")):
            if f.suffix.lower() in (".txt", ".md") and f.is_file():
                out.append((f.name, f.read_text(encoding="utf-8", errors="ignore")))
        return out
    data = json.loads(p.read_text(encoding="utf-8"))
    if isinstance(data, list):
        out = []
        for i, item in enumerate(data):
            if isinstance(item, str):
                out.append((f"doc-{i}", item))
            elif isinstance(item, dict):
                out.append((str(item.get("id", f"doc-{i}")),
                            str(item.get("text", item.get("content", "")))))
        return out
    raise ValueError("Expected a JSON list of strings/objects or a text directory.")


@dataclass
class CrossTrackResult:
    n_docs: int
    clusters: list[dict]
    clustered_fraction: float
    prose_mean: float
    high_filler: int

    def to_dict(self) -> dict:
        return {
            "n_docs": self.n_docs,
            "clustered_fraction": round(self.clustered_fraction, 3),
            "n_clusters": len(self.clusters),
            "prose_mean": round(self.prose_mean, 3),
            "high_filler": self.high_filler,
            "clusters": self.clusters,
        }


def _adaptive_shingle_k(docs: list[tuple[str, str]], requested: int | None) -> int:
    """Short docs (SEO snippets, social posts) leave too few k-shingles to collide
    after noun/number stripping. Drop k for short corpora so a genuine 3-doc template
    still clusters. ``requested=None`` -> auto; an explicit value is respected."""
    if requested is not None:
        return requested
    from .text_norm import normalize, tokens
    lengths = [len(tokens(normalize(t, None))) for _, t in docs]
    med = sorted(lengths)[len(lengths) // 2] if lengths else 0
    if med < 12:
        return 2
    if med < 30:
        return 3
    return 4


def analyze_documents(docs: list[tuple[str, str]], shingle_k: int | None = None,
                      threshold: float = 0.5, min_cluster_size: int = 2) -> CrossTrackResult:
    """Cluster documents by reused skeleton. ``shingle_k=None`` adapts to doc length.

    ``min_cluster_size`` defaults to 2 (not 3) for the cross-track use: in SEO/social,
    even a 2-document reused skeleton is meaningful coordination evidence."""
    reviews = _docs_to_reviews(docs)
    k = _adaptive_shingle_k(docs, shingle_k)
    cfg = template.TemplateConfig(shingle_k=k, confirm_jaccard=threshold,
                                  min_cluster_size=min_cluster_size)
    clusters = template.cluster(reviews, product_name=None, cfg=cfg)
    # map member indices back to doc ids + a representative snippet
    enriched = []
    for c in clusters:
        ids = [docs[i][0] for i in c["members"]]
        i, j = c["representative"]
        enriched.append({
            "size": c["size"],
            "avg_jaccard": c["avg_jaccard"],
            "members": ids,
            "representative_pair": [docs[i][1][:280], docs[j][1][:280]],
        })
    clustered = sum(c["size"] for c in clusters)
    p = prose.analyze(reviews)
    return CrossTrackResult(
        n_docs=len(docs),
        clusters=enriched,
        clustered_fraction=clustered / len(docs) if docs else 0.0,
        prose_mean=p.detail.get("mean_register", 0.0),
        high_filler=p.detail.get("high_filler_reviews", 0),
    )


def format_report(res: CrossTrackResult) -> str:
    L = []
    L.append("=" * 70)
    L.append("ReviewRadar — Cross-Track text-coordination scan (Track E / H)")
    L.append("=" * 70)
    L.append(f"documents: {res.n_docs}   reused-skeleton fraction: "
             f"{res.clustered_fraction:.1%}   prose-register mean: {res.prose_mean:.2f}")
    L.append("")
    if not res.clusters:
        L.append("No structural template clusters found — documents look independently")
        L.append("authored. (Coordination, not 'AI-ness', is what this flags.)")
    else:
        L.append(f"{len(res.clusters)} template cluster(s) — reused skeletons across docs:")
        for ci, c in enumerate(res.clusters[:10], 1):
            L.append(f"  cluster #{ci}: {c['size']} docs (~{int(c['avg_jaccard']*100)}% "
                     f"structural match)  e.g. {', '.join(c['members'][:6])}"
                     + (" …" if len(c['members']) > 6 else ""))
        L.append("")
        a, b = res.clusters[0]["representative_pair"]
        L.append("  representative pair from cluster #1:")
        L.append(f"    A: {a!r}")
        L.append(f"    B: {b!r}")
    L.append("=" * 70)
    return "\n".join(L)


def main(argv: list[str] | None = None) -> int:
    import argparse
    ap = argparse.ArgumentParser(
        description="Run ReviewRadar's template+prose engine over a generic text corpus.")
    ap.add_argument("path", help="JSON list of strings/objects, or a dir of .txt/.md")
    ap.add_argument("--k", type=int, default=None,
                    help="shingle size (default: adapt to document length)")
    ap.add_argument("--threshold", type=float, default=0.5, help="cluster Jaccard threshold")
    ap.add_argument("--min-cluster", type=int, default=2, help="min docs to call a cluster")
    ap.add_argument("--json", help="write the full result as JSON to this path")
    args = ap.parse_args(argv)

    docs = load_documents(args.path)
    res = analyze_documents(docs, shingle_k=args.k, threshold=args.threshold,
                            min_cluster_size=args.min_cluster)
    print(format_report(res))
    if args.json:
        Path(args.json).write_text(json.dumps(res.to_dict(), indent=2), encoding="utf-8")
        print(f"\nJSON -> {args.json}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
