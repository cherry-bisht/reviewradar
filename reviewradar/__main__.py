"""ReviewRadar CLI.

    reviewradar scan <reviews.json|csv> [--html out.html] [--json out.json]
                                        [--threshold 0.30] [--top N] [--all]
    reviewradar bakeoff [--reviews f --labels f]
    reviewradar serve [--host 127.0.0.1] [--port 8000]
    reviewradar gen-data [--out data/reviews.json --labels data/labels.json]
    reviewradar demo [--html report.html]      # generate corpus, scan, report
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path


def _cmd_scan(args) -> int:
    from . import ingest, report
    from .score import scan as scan_reviews
    reviews = ingest.load(args.path)
    scores = scan_reviews(reviews)
    print(report.terminal_report(
        scores, color=not args.no_color, top=args.top,
        show_clean=args.all, min_band=args.min_band))
    if args.html:
        Path(args.html).write_text(report.html_report(scores), encoding="utf-8")
        print(f"HTML report -> {args.html}")
    if args.json:
        Path(args.json).write_text(report.json_report(scores), encoding="utf-8")
        print(f"JSON report -> {args.json}")
    return 0


def _cmd_bakeoff(args) -> int:
    from . import bakeoff
    passthrough = []
    if args.reviews:
        passthrough += ["--reviews", args.reviews]
    if args.labels:
        passthrough += ["--labels", args.labels]
    passthrough += ["--threshold", str(args.threshold),
                    "--signal-threshold", str(args.signal_threshold)]
    return bakeoff.main(passthrough)


def _cmd_serve(args) -> int:
    from . import api
    api.serve(host=args.host, port=args.port, prefer=args.prefer)
    return 0


def _cmd_gendata(args) -> int:
    from . import gendata
    return gendata.main(["--out", args.out, "--labels", args.labels, "--seed", str(args.seed)])


def _cmd_demo(args) -> int:
    from . import ingest, report, gendata
    from .score import scan as scan_reviews
    print("Generating synthetic corpus (seeded) ...")
    recs, labels = gendata.generate()
    reviews = ingest.load_records(recs)
    print(f"  {len(reviews)} reviews across {len(labels)} products "
          f"({sum(labels.values())} coordinated by construction)\n")
    scores = scan_reviews(reviews)
    print(report.terminal_report(scores, color=not args.no_color, min_band="clean", top=args.top))
    out = args.html or "reviewradar_demo.html"
    Path(out).write_text(report.html_report(scores), encoding="utf-8")
    print(f"\nFull HTML report (cluster drill-down + arrival plots) -> {out}")
    return 0


def _cmd_ui(args) -> int:
    """Write a self-contained dashboard with the scored demo corpus baked in, so it
    opens straight from disk (no server needed for browsing)."""
    from . import ingest, gendata, ui
    from .score import scan as scan_reviews
    try:
        from .features.template import _HAVE_DATASKETCH
        from .features.ring import _HAVE_NX
    except Exception:
        _HAVE_DATASKETCH = _HAVE_NX = False
    if args.reviews:
        scores = scan_reviews(ingest.load(args.reviews))
    else:
        recs, _ = gendata.generate()
        scores = scan_reviews(ingest.load_records(recs))
    engine = {"ok": True,
              "minhash": "datasketch" if _HAVE_DATASKETCH else "stdlib",
              "graph": "networkx" if _HAVE_NX else "stdlib"}
    html = ui.render(scores=[p.to_dict() for p in scores], engine=engine)
    Path(args.out).write_text(html, encoding="utf-8")
    print(f"Static dashboard ({len(scores)} products) -> {args.out}")
    print("Open it directly in a browser, or run `reviewradar serve` for live scanning.")
    return 0


def _cmd_ott(args) -> int:
    from . import ott
    argv = ["--base", args.base]
    if args.download:
        argv.append("--download")
    return ott.main(argv)


def _cmd_clustertext(args) -> int:
    from . import crosstrack
    argv = [args.path, "--threshold", str(args.threshold)]
    if args.k is not None:
        argv += ["--k", str(args.k)]
    if args.json:
        argv += ["--json", args.json]
    return crosstrack.main(argv)


def _cmd_realeval(args) -> int:
    from . import realeval
    argv = ["--base", args.base, "--campaigns", str(args.campaigns)]
    if args.download:
        argv.append("--download")
    return realeval.main(argv)


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="reviewradar",
                                description="Population-level slop detector for marketplace reviews.")
    sub = p.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("scan", help="score a reviews file")
    s.add_argument("path")
    s.add_argument("--html")
    s.add_argument("--json")
    s.add_argument("--threshold", type=float, default=0.30)
    s.add_argument("--top", type=int, default=None)
    s.add_argument("--min-band", choices=["clean", "look", "coordinated"], default="clean")
    s.add_argument("--all", action="store_true", help="include clean products in output")
    s.add_argument("--no-color", action="store_true")
    s.set_defaults(func=_cmd_scan)

    b = sub.add_parser("bakeoff", help="confusion matrix + per-signal precision/recall")
    b.add_argument("--reviews")
    b.add_argument("--labels")
    b.add_argument("--threshold", type=float, default=0.30)
    b.add_argument("--signal-threshold", type=float, default=0.30)
    b.set_defaults(func=_cmd_bakeoff)

    sv = sub.add_parser("serve", help="run the local scoring API for the extension")
    sv.add_argument("--host", default="127.0.0.1")
    sv.add_argument("--port", type=int, default=8000)
    sv.add_argument("--prefer", choices=["auto", "fastapi", "stdlib"], default="auto")
    sv.set_defaults(func=_cmd_serve)

    g = sub.add_parser("gen-data", help="write a labeled synthetic corpus")
    g.add_argument("--out", default="data/reviews.json")
    g.add_argument("--labels", default="data/labels.json")
    g.add_argument("--seed", type=int, default=7)
    g.set_defaults(func=_cmd_gendata)

    d = sub.add_parser("demo", help="generate corpus, scan, write HTML report")
    d.add_argument("--html", default=None)
    d.add_argument("--top", type=int, default=None)
    d.add_argument("--no-color", action="store_true")
    d.set_defaults(func=_cmd_demo)

    u = sub.add_parser("ui", help="write a self-contained dashboard (opens from disk)")
    u.add_argument("--out", default="reviewradar_ui.html")
    u.add_argument("--reviews", default=None, help="score this file instead of the demo corpus")
    u.set_defaults(func=_cmd_ui)

    o = sub.add_parser("ott-eval", help="validate text signals on the real Ott corpus")
    o.add_argument("--base", default="data/raw")
    o.add_argument("--download", action="store_true", help="download the corpus if missing")
    o.set_defaults(func=_cmd_ott)

    c = sub.add_parser("cluster-text",
                       help="cross-track: template+prose over a generic text corpus (Track E/H)")
    c.add_argument("path", help="JSON list of strings/objects, or a dir of .txt/.md")
    c.add_argument("--k", type=int, default=None, help="shingle size (default: adapt to length)")
    c.add_argument("--threshold", type=float, default=0.5)
    c.add_argument("--json", default=None)
    c.set_defaults(func=_cmd_clustertext)

    r = sub.add_parser("real-eval",
                       help="real Amazon background + injected campaigns (specificity + recall)")
    r.add_argument("--base", default="data/raw")
    r.add_argument("--download", action="store_true", help="download the Amazon category if missing")
    r.add_argument("--campaigns", type=int, default=4)
    r.set_defaults(func=_cmd_realeval)
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
