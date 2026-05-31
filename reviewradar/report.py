"""Reporting — terminal and self-contained HTML.

The terminal report mirrors the README's at-a-glance format (product line +
suspicion band + per-signal tree). The HTML report adds cluster drill-down (the
reused skeleton, side by side), an arrival sparkline, and the ring roster.
"""

from __future__ import annotations

import html as _html
import json
from .models import ProductScore

_C = {
    "coordinated": "\033[1;31m", "look": "\033[1;33m", "clean": "\033[1;32m",
    "dim": "\033[2m", "bold": "\033[1m", "reset": "\033[0m",
}
_BAND_LABEL = {"coordinated": "COORDINATED", "look": "LOOK", "clean": "CLEAN"}
_SIGNAL_LABEL = {
    "template": "TEMPLATE CLUSTER", "burst": "BURST", "ring": "REVIEWER RING",
    "account": "THIN ACCOUNTS", "prose": "PROSE REGISTER",
}
_SIGNAL_ORDER = ["template", "burst", "ring", "account", "prose"]


def _c(s: str, key: str, color: bool) -> str:
    return f"{_C[key]}{s}{_C['reset']}" if color else s


def terminal_report(scores: list[ProductScore], color: bool = True,
                    top: int | None = None, show_clean: bool = True,
                    min_band: str = "clean") -> str:
    order = {"clean": 0, "look": 1, "coordinated": 2}
    lines: list[str] = []
    shown = 0
    for ps in scores:
        if order[ps.band] < order[min_band]:
            continue
        if not show_clean and ps.band == "clean":
            continue
        if top is not None and shown >= top:
            break
        shown += 1
        lines.append(_render_product(ps, color))
        lines.append("")
    if not lines:
        lines = ["(no products at or above the requested band)"]
    header = _summary_line(scores, color)
    return header + "\n\n" + "\n".join(lines).rstrip() + "\n"


def _summary_line(scores: list[ProductScore], color: bool) -> str:
    n = len(scores)
    coord = sum(1 for p in scores if p.band == "coordinated")
    look = sum(1 for p in scores if p.band == "look")
    clean = n - coord - look
    return (f"{_c('ReviewRadar', 'bold', color)}  scanned {n} products  ->  "
            f"{_c(str(coord)+' coordinated', 'coordinated', color)} · "
            f"{_c(str(look)+' worth a look', 'look', color)} · "
            f"{_c(str(clean)+' clean', 'clean', color)}")


def _render_product(ps: ProductScore, color: bool) -> str:
    band = _BAND_LABEL[ps.band]
    title = f' PRODUCT  "{ps.product_id}"'
    score_str = f"SUSPICION {ps.suspicion:.2f}  {band}"
    pad = max(1, 76 - len(title) - len(score_str))
    head = _c(title, "bold", color) + " " * pad + _c(score_str, ps.band, color)
    rule = " " + "─" * 77
    body = ["   " + ps.headline]

    ev_signals = [(k, ps.signals[k]) for k in _SIGNAL_ORDER
                  if k in ps.signals and ps.signals[k].evidence]
    for i, (k, sig) in enumerate(ev_signals):
        branch = "└─" if i == len(ev_signals) - 1 else "├─"
        body.append(f"   {branch} {_SIGNAL_LABEL[k]:<16} {sig.evidence[0]}")

    if "__note__" in ps.signals and ps.signals["__note__"].evidence:
        body.append(_c(f"   · {ps.signals['__note__'].evidence[0]}", "dim", color))
    if ps.floored and ps.floor_reason:
        body.append(_c(f"   » floored to {ps.suspicion:.2f}: {ps.floor_reason}", "dim", color))

    return head + "\n" + rule + "\n" + "\n".join(body)


def _sparkline(series: list[dict], width: int = 320, height: int = 40) -> str:
    if not series:
        return ""
    counts = [p["count"] for p in series]
    mx = max(counts) or 1
    n = len(counts)
    bw = max(1.0, width / n)
    bars = []
    for i, c in enumerate(counts):
        h = (c / mx) * (height - 2)
        x = i * bw
        y = height - h
        bars.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{max(0.6,bw-0.4):.1f}" '
                    f'height="{h:.1f}" fill="#c0392b" opacity="0.8"></rect>')
    return (f'<svg width="{width}" height="{height}" '
            f'style="background:#faf6f5;border-radius:4px">{"".join(bars)}</svg>')


def html_report(scores: list[ProductScore]) -> str:
    cards = "\n".join(_html_card(ps) for ps in scores)
    n = len(scores)
    coord = sum(1 for p in scores if p.band == "coordinated")
    look = sum(1 for p in scores if p.band == "look")
    return f"""<!doctype html><html><head><meta charset="utf-8">
<title>ReviewRadar report</title><style>{_CSS}</style></head>
<body><header><h1>⭐ ReviewRadar</h1>
<p class="sub">Scanned <b>{n}</b> products — <span class="b-coordinated">{coord} coordinated</span>,
<span class="b-look">{look} worth a look</span>. The unit is the cohort, not the review.</p></header>
<main>{cards}</main>
<footer>Suspicion is a calibrated score with contributing evidence — not a per-review verdict.
Bands: &lt;0.30 clean · 0.30–0.55 look · ≥0.55 coordinated.</footer>
</body></html>"""


def _html_card(ps: ProductScore) -> str:
    e = _html.escape
    bars = []
    for k in _SIGNAL_ORDER:
        sig = ps.signals.get(k)
        if not sig:
            continue
        pct = int(sig.score * 100)
        ev = e(sig.evidence[0]) if sig.evidence else ""
        bars.append(
            f'<div class="sig"><div class="sig-h"><span>{_SIGNAL_LABEL[k]}</span>'
            f'<span class="sig-w">w={sig.weight}</span><span class="sig-s">{sig.score:.2f}</span></div>'
            f'<div class="bar"><div class="fill" style="width:{pct}%"></div></div>'
            f'<div class="ev">{ev}</div></div>')

    drill = ""
    tdet = ps.signals.get("template")
    if tdet and tdet.detail.get("representative_pair"):
        a, b = tdet.detail["representative_pair"]
        drill += (f'<div class="drill"><h4>Template cluster — representative pair</h4>'
                  f'<div class="pair"><pre>{e(a)}</pre><pre>{e(b)}</pre></div></div>')
    rdet = ps.signals.get("ring")
    if rdet and rdet.detail.get("ring_members_here"):
        mem = ", ".join(e(m) for m in rdet.detail["ring_members_here"][:30])
        shared = ", ".join(e(p) for p in rdet.detail.get("shared_products", [])[:12])
        drill += (f'<div class="drill"><h4>Reviewer ring</h4>'
                  f'<p><b>Members on this product:</b> {mem}</p>'
                  f'<p><b>Shared products:</b> {shared}</p></div>')
    bdet = ps.signals.get("burst")
    if bdet and bdet.detail.get("arrival_series"):
        drill += f'<div class="drill"><h4>Arrival series</h4>{_sparkline(bdet.detail["arrival_series"])}</div>'

    floor = ""
    if ps.floored and ps.floor_reason:
        floor = f'<p class="floor">⚑ floored to {ps.suspicion:.2f} — {e(ps.floor_reason)}</p>'
    sparse = '<span class="tag">sparse</span>' if ps.sparse else ""

    return f"""<section class="card {ps.band}">
<div class="card-h"><h3>{e(ps.product_id)} {sparse}</h3>
<div class="score b-{ps.band}">{ps.suspicion:.2f}<span>{ps.band}</span></div></div>
<p class="headline">{e(ps.headline)}</p>{floor}
<div class="sigs">{''.join(bars)}</div>
{drill}
</section>"""


def json_report(scores: list[ProductScore]) -> str:
    return json.dumps([p.to_dict() for p in scores], indent=2)


_CSS = """
*{box-sizing:border-box}body{font:15px/1.5 -apple-system,Segoe UI,Roboto,sans-serif;
margin:0;background:#f4f1ee;color:#222}header{padding:28px 32px;background:#1c1c22;color:#fff}
header h1{margin:0 0 4px}.sub{margin:0;color:#cfcfd6}main{padding:24px 32px;display:grid;
grid-template-columns:repeat(auto-fill,minmax(420px,1fr));gap:18px}
.card{background:#fff;border-radius:10px;padding:18px 20px;box-shadow:0 1px 3px rgba(0,0,0,.08);
border-left:6px solid #ccc}.card.coordinated{border-left-color:#c0392b}
.card.look{border-left-color:#e0a800}.card.clean{border-left-color:#2e9e5b}
.card-h{display:flex;justify-content:space-between;align-items:flex-start}
.card h3{margin:0;font-size:16px;word-break:break-all}
.score{text-align:right;font-weight:700;font-size:26px;line-height:1}
.score span{display:block;font-size:11px;text-transform:uppercase;letter-spacing:.5px;font-weight:600}
.b-coordinated{color:#c0392b}.b-look{color:#c98a00}.b-clean{color:#2e9e5b}
.headline{color:#555;margin:6px 0 12px;font-size:13px}.floor{color:#c0392b;font-size:12px;margin:4px 0}
.sig{margin:8px 0}.sig-h{display:flex;gap:8px;font-size:12px;font-weight:600}
.sig-h span:first-child{flex:1}.sig-w{color:#999;font-weight:400}.sig-s{color:#333}
.bar{height:6px;background:#eee;border-radius:3px;overflow:hidden;margin:3px 0}
.fill{height:100%;background:#c0392b}.ev{font-size:12px;color:#666}
.drill{margin-top:12px;padding-top:10px;border-top:1px dashed #ddd}
.drill h4{margin:0 0 6px;font-size:12px;text-transform:uppercase;letter-spacing:.5px;color:#888}
.pair{display:grid;grid-template-columns:1fr 1fr;gap:8px}
.pair pre{background:#faf6f5;padding:8px;border-radius:4px;font-size:11px;white-space:pre-wrap;margin:0}
.tag{font-size:10px;background:#eee;color:#777;padding:2px 6px;border-radius:8px;vertical-align:middle}
footer{padding:18px 32px;color:#888;font-size:12px}
"""
