"""Shared text normalisation used by the template and prose signals.

The template signal works on the *skeleton* of a review, not its words. We strip
the things a campaign varies cheaply (the product name, numbers, proper nouns,
punctuation, casing) so that two reviews built from the same template collide even
after light synonym "spin".
"""

from __future__ import annotations

import re

_WORD = re.compile(r"[a-z']+")
_NON_ALNUM = re.compile(r"[^a-z0-9\s]+")

# A small, deliberately generic stopword list. We keep most function words because
# clause *order* (the skeleton) is exactly what we want to preserve.
_DROP = {
    "the", "a", "an", "this", "that", "these", "those", "it", "its",
}


def _product_tokens(product_name: str | None) -> set[str]:
    if not product_name:
        return set()
    return {t for t in _WORD.findall(product_name.lower()) if len(t) > 2}


def normalize(text: str, product_name: str | None = None) -> str:
    """Lowercase, strip product-name tokens, numbers and punctuation.

    Returns a normalised token string (space-joined) — the *skeleton*.
    """
    t = text.lower()
    t = _NON_ALNUM.sub(" ", t)
    drop = _DROP | _product_tokens(product_name)
    toks = []
    for w in t.split():
        if w.isdigit():
            continue            # numbers are slot fillers, not skeleton
        if w in drop:
            continue
        toks.append(w)
    return " ".join(toks)


def shingles(normalized: str, k: int = 3) -> set[str]:
    """Word k-shingles. Falls back to single words for very short reviews."""
    words = normalized.split()
    if len(words) < k:
        return set(words) if words else {""}
    return {" ".join(words[i : i + k]) for i in range(len(words) - k + 1)}


def tokens(text: str) -> list[str]:
    return _WORD.findall(text.lower())
