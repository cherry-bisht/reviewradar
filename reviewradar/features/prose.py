"""Signal 5 — Prose register (lowest weight; honest about it).

The only *per-review* stylistic signal: filler/marketing density and a specificity
deficit (does the review mention anything concrete about the product, or could it
describe literally anything?). It carries the least weight (0.08) because it
false-positives on terse honest reviews — so it only ever corroborates a cohort
signal and is reported as a cohort average, never as a lone-review verdict.

No model download. (The README's optional ML path sits behind an extra; this
default is a transparent lexical heuristic.)
"""

from __future__ import annotations

import re

from ..models import Review, SignalScore
from ..text_norm import tokens

_FILLER = [
    "highly recommend", "best purchase", "exceeded my expectations", "value for money",
    "must have", "must buy", "game changer", "five stars", "great product",
    "works as described", "easy to use", "love it", "loved it", "amazing product",
    "worth every penny", "would buy again", "great quality", "couldn't be happier",
    "exactly what i needed", "very happy", "very satisfied", "highly satisfied",
    "great value", "perfect product", "absolutely love", "super happy",
    "no complaints", "great deal", "top notch", "well worth",
]

# Concrete-attribute lexicon: units, measurements, and product-part nouns.
_CONCRETE = {
    "mm", "cm", "inch", "inches", "in", "ft", "lb", "lbs", "kg", "oz", "g",
    "hour", "hours", "hrs", "minute", "minutes", "min", "day", "days", "week",
    "weeks", "month", "months", "year", "years", "gb", "tb", "mb", "mah", "watt",
    "watts", "volt", "volts", "amp", "amps", "degree", "degrees", "fahrenheit",
    "celsius", "battery", "screen", "button", "buttons", "strap", "zipper",
    "handle", "blade", "motor", "cord", "cable", "charge", "charging", "size",
    "color", "colour", "weight", "length", "width", "height", "fit", "fits",
    "material", "stitching", "seam", "lid", "spout", "knob", "hinge", "bristles",
    "settings", "speed", "temperature", "capacity", "wattage", "resolution",
}
_NUM = re.compile(r"\d")


def _clamp(x: float) -> float:
    return max(0.0, min(1.0, x))


def _filler_hits(text: str) -> int:
    low = text.lower()
    return sum(1 for phrase in _FILLER if phrase in low)


def _concrete_count(text: str) -> int:
    toks = tokens(text)
    c = sum(1 for t in toks if t in _CONCRETE)
    c += len(_NUM.findall(text))
    return c


def review_prose_score(text: str) -> float:
    n_words = max(1, len(tokens(text)))
    filler = _clamp(_filler_hits(text) / 2.0)
    concrete = _concrete_count(text)
    deficit = _clamp((2 - concrete) / 2.0)
    brevity = _clamp((6 - n_words) / 6.0) * 0.5
    return _clamp(0.45 * filler + 0.45 * deficit + 0.10 * brevity)


def analyze(reviews: list[Review]) -> SignalScore:
    weight = 0.08
    if not reviews:
        return SignalScore("prose", 0.0, weight, [], {})
    scores = [review_prose_score(r.text) for r in reviews]
    mean = sum(scores) / len(scores)
    high = sum(1 for s in scores if s >= 0.6)
    evidence = []
    if mean >= 0.45:
        evidence.append(
            f"{high}/{len(reviews)} reviews are high-filler / low-specificity "
            f"(mean register score {mean:.2f})"
        )
    detail = {
        "mean_register": round(mean, 3),
        "high_filler_reviews": high,
    }
    return SignalScore("prose", round(mean, 4), weight, evidence, detail)
