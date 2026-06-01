"""Signal 2 — Temporal burst / co-bursting (statistical).

Real reviews arrive as a slow, Poisson-ish trickle. Campaigns arrive in a spike —
often right after launch or a promo — and concentrate the rating distribution at one
extreme. We build the per-product arrival series, derive a *robust* baseline
(median + MAD, so a genuinely viral product doesn't auto-flag), and flag windows
where the count z-score is high **and** the rating distribution collapses toward one
extreme. Co-bursting (many first-time reviewers entering together) sharpens it.

Burst alone never floors the product score — see ``score.py`` and WHERE_IT_FAILS.md.
"""

from __future__ import annotations

import math
import statistics
from datetime import datetime, timezone

from ..models import Review, SignalScore

_DAY = 86400.0
_WINDOWS = (1, 3, 7, 14)   # day-window sizes to scan


def _daily_counts(epochs: list[float]) -> tuple[list[int], datetime]:
    """Dense per-day counts from first to last review day."""
    days = [int(e // _DAY) for e in epochs]
    d0, d1 = min(days), max(days)
    span = d1 - d0 + 1
    counts = [0] * span
    for d in days:
        counts[d - d0] += 1
    start = datetime.fromtimestamp(d0 * _DAY, tz=timezone.utc)
    return counts, start


def _robust_sigma(counts: list[int]) -> tuple[float, float]:
    """Return (median, robust sigma). Falls back to a Poisson std if MAD is 0."""
    med = statistics.median(counts)
    mad = statistics.median([abs(c - med) for c in counts])
    sigma = 1.4826 * mad
    if sigma <= 1e-9:
        mean = sum(counts) / len(counts)
        sigma = max(1.0, math.sqrt(max(mean, 1.0)))
    return med, sigma


def _extreme_fraction(ratings: list[float]) -> tuple[float, str]:
    """Fraction at the dominant extreme (5★ side or 1★ side)."""
    if not ratings:
        return 0.0, "5"
    hi = sum(1 for r in ratings if r >= 4.5) / len(ratings)
    lo = sum(1 for r in ratings if r <= 1.5) / len(ratings)
    return (hi, "5") if hi >= lo else (lo, "1")


def analyze(reviews: list[Review], first_seen: dict[str, float] | None = None,
            min_reviews: int = 8) -> SignalScore:
    weight = 0.24
    n = len(reviews)
    epochs = [r.epoch for r in reviews if r.epoch > _DAY]  # drop unknown (epoch 0) ts
    if n < min_reviews or len(epochs) < min_reviews:
        return SignalScore("burst", 0.0, weight, [], {"reason": "insufficient dated reviews"})

    counts, start = _daily_counts(epochs)
    if len(counts) < 3:
        return _single_window_result(reviews, weight, start)

    med, sigma = _robust_sigma(counts)
    overall_extreme, side = _extreme_fraction([r.rating for r in reviews])

    best = None  # (z, w, i, count)
    for w in _WINDOWS:
        if w > len(counts):
            continue
        run = sum(counts[:w])
        for i in range(len(counts) - w + 1):
            if i > 0:
                run += counts[i + w - 1] - counts[i - 1]
            expected = med * w
            std = sigma * math.sqrt(w)
            z = (run - expected) / std if std > 0 else 0.0
            if best is None or z > best[0]:
                best = (z, w, i, run)

    assert best is not None  # counts is non-empty here, so the window loop set best
    z, w, i, win_count = best
    win_start = start.timestamp() + i * _DAY
    win_end = win_start + w * _DAY
    win_reviews = [r for r in reviews if win_start <= r.epoch < win_end + _DAY]
    win_extreme, _ = _extreme_fraction([r.rating for r in win_reviews])

    if first_seen is None:
        first_seen = {}
        for r in sorted(reviews, key=lambda r: r.epoch):
            first_seen.setdefault(r.reviewer_id, r.epoch)
    win_ids = {r.reviewer_id for r in win_reviews}
    first_timers = sum(1 for rid in win_ids
                       if win_start <= first_seen.get(rid, 0) < win_end + _DAY)
    coburst = first_timers / len(win_ids) if win_ids else 0.0

    z_component = _clamp((z - 4.0) / (15.0 - 4.0))
    conc_component = _clamp((win_extreme - overall_extreme) / (1.0 - overall_extreme + 1e-9))
    conc_component = max(conc_component, _clamp((win_extreme - 0.8) / 0.2) * 0.5)
    score = z_component * (0.45 + 0.55 * conc_component)
    score = min(1.0, score + 0.15 * coburst)

    frac_in_window = win_count / n
    evidence = []
    if score > 0.05:
        ds = datetime.fromtimestamp(win_start, tz=timezone.utc).date().isoformat()
        evidence.append(
            f"{win_count} reviews in a {w}-day window from {ds} "
            f"(z = {z:.1f} vs baseline ~{med:.1f}/day); {int(win_extreme*100)}% at {side}★; "
            f"{int(coburst*100)}% first-time reviewers"
        )
    detail = {
        "z": round(z, 2),
        "window_days": w,
        "window_start": datetime.fromtimestamp(win_start, tz=timezone.utc).date().isoformat(),
        "window_count": win_count,
        "fraction_in_window": round(frac_in_window, 3),
        "baseline_per_day": round(med, 2),
        "window_extreme_fraction": round(win_extreme, 3),
        "overall_extreme_fraction": round(overall_extreme, 3),
        "extreme_side": side,
        "coburst_first_timer_fraction": round(coburst, 3),
        "arrival_series": _series_for_report(counts, start),
    }
    return SignalScore("burst", round(score, 4), weight, evidence, detail)


def _single_window_result(reviews, weight, start):
    extreme, side = _extreme_fraction([r.rating for r in reviews])
    score = min(1.0, 0.6 + 0.4 * extreme)
    ev = [f"all {len(reviews)} reviews within ~2 days; {int(extreme*100)}% at {side}★"]
    return SignalScore("burst", round(score, 4), weight, ev,
                       {"window_days": 2, "window_count": len(reviews),
                        "window_extreme_fraction": round(extreme, 3), "extreme_side": side})


def _series_for_report(counts: list[int], start: datetime) -> list[dict]:
    out = []
    for idx, c in enumerate(counts):
        d = datetime.fromtimestamp(start.timestamp() + idx * _DAY, tz=timezone.utc)
        out.append({"date": d.date().isoformat(), "count": c})
    return out


def _clamp(x: float) -> float:
    return max(0.0, min(1.0, x))
