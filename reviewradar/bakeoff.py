"""Bake-off — honest, product-level metrics.

Reports the confusion matrix at the **shipping threshold (0.30)** — not an
F1-optimal cut — plus **precision/recall per signal** so it's visible which signal
carries the load. Everything is computed at the **product/cluster level**, because
that's the unit ReviewRadar actually decides on. Single-review accuracy is mediocre
by design; this tool does not pretend otherwise.

Works on any labeled corpus: a reviews file (JSON/CSV) + a ``{product_id: 0|1}``
labels JSON. With no paths given it runs on the bundled synthetic corpus.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from .models import BAND_LOOK
from .score import scan as scan_reviews

_SIGNALS = ["template", "burst", "ring", "account", "prose"]


@dataclass
class Confusion:
    tp: int = 0
    fp: int = 0
    fn: int = 0
    tn: int = 0

    @property
    def precision(self) -> float:
        d = self.tp + self.fp
        return self.tp / d if d else 0.0

    @property
    def recall(self) -> float:
        d = self.tp + self.fn
        return self.tp / d if d else 0.0

    @property
    def fpr(self) -> float:
        d = self.fp + self.tn
        return self.fp / d if d else 0.0

    @property
    def f1(self) -> float:
        p, r = self.precision, self.recall
        return 2 * p * r / (p + r) if (p + r) else 0.0

    @property
    def accuracy(self) -> float:
        tot = self.tp + self.fp + self.fn + self.tn
        return (self.tp + self.tn) / tot if tot else 0.0


def _confusion(pred: dict[str, bool], labels: dict[str, int]) -> Confusion:
    c = Confusion()
    for pid, y in labels.items():
        p = pred.get(pid, False)
        if y and p:
            c.tp += 1
        elif y and not p:
            c.fn += 1
        elif not y and p:
            c.fp += 1
        else:
            c.tn += 1
    return c


def run(reviews, labels: dict[str, int], threshold: float = BAND_LOOK,
        signal_threshold: float = 0.30) -> dict:
    scores = scan_reviews(reviews)
    by_id = {p.product_id: p for p in scores}

    combined_pred = {pid: (by_id[pid].suspicion >= threshold)
                     for pid in labels if pid in by_id}
    combined = _confusion(combined_pred, labels)

    per_signal = {}
    for sig in _SIGNALS:
        pred = {pid: (by_id[pid].signals[sig].score >= signal_threshold)
                for pid in labels if pid in by_id and sig in by_id[pid].signals}
        per_signal[sig] = _confusion(pred, labels)

    return {
        "threshold": threshold,
        "signal_threshold": signal_threshold,
        "n_products": len(labels),
        "n_positive": sum(labels.values()),
        "combined": combined,
        "per_signal": per_signal,
        "scores": scores,
    }


def format_report(res: dict) -> str:
    c: Confusion = res["combined"]
    lines = []
    lines.append("=" * 70)
    lines.append("ReviewRadar — Bake-Off (product/cluster level)")
    lines.append("=" * 70)
    lines.append(f"products: {res['n_products']}   coordinated (truth): {res['n_positive']}   "
                 f"shipping threshold: {res['threshold']:.2f}")
    lines.append("")
    lines.append("Confusion matrix @ combined suspicion >= {:.2f}".format(res["threshold"]))
    lines.append("                 pred coordinated   pred clean")
    lines.append(f"  truth coord         {c.tp:>5}            {c.fn:>5}")
    lines.append(f"  truth clean         {c.fp:>5}            {c.tn:>5}")
    lines.append("")
    lines.append(f"  precision {c.precision:.3f}   recall {c.recall:.3f}   "
                 f"FPR {c.fpr:.3f}   F1 {c.f1:.3f}   acc {c.accuracy:.3f}")
    lines.append("")
    lines.append(f"Per-signal precision/recall @ score >= {res['signal_threshold']:.2f}  "
                 f"(which signal carries the load)")
    lines.append(f"  {'signal':<10} {'prec':>6} {'recall':>7} {'FPR':>6}   TP/FP/FN/TN")
    for sig, sc in res["per_signal"].items():
        lines.append(f"  {sig:<10} {sc.precision:>6.3f} {sc.recall:>7.3f} {sc.fpr:>6.3f}   "
                     f"{sc.tp}/{sc.fp}/{sc.fn}/{sc.tn}")
    lines.append("")
    lines.append("Note: metrics are at the PRODUCT level (the unit the tool decides on).")
    lines.append("Per-review labelling is intentionally not attempted — a single fluent")
    lines.append("review carries no cohort signature. The ring and template signals carry")
    lines.append("the load; prose is corroborating only (lowest weight, highest FPR).")
    lines.append("=" * 70)
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    import argparse
    from . import ingest, gendata
    ap = argparse.ArgumentParser(description="Run the ReviewRadar bake-off on a labeled corpus.")
    ap.add_argument("--reviews", help="reviews JSON/CSV (default: bundled synthetic corpus)")
    ap.add_argument("--labels", help="labels JSON {product_id: 0|1}")
    ap.add_argument("--threshold", type=float, default=BAND_LOOK)
    ap.add_argument("--signal-threshold", type=float, default=0.30)
    args = ap.parse_args(argv)

    if args.reviews and args.labels:
        reviews = ingest.load(args.reviews)
        labels = json.loads(Path(args.labels).read_text())
    else:
        recs, labels = gendata.generate()
        reviews = ingest.load_records(recs)
        print("(no corpus given — running on the bundled synthetic corpus)\n")

    res = run(reviews, labels, args.threshold, args.signal_threshold)
    print(format_report(res))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
