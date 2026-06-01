"""Loaders for public labeled corpora used in the bake-off.

Currently: the **Ott et al. deceptive opinion spam** corpus (1,600 reviews, balanced
gold labels). It is openly downloadable, so ``data/download.sh`` fetches it and this
module parses it.

IMPORTANT framing: Ott provides only review *text* + a deceptive/truthful label. It
has **no reviewer ids, product ids, or timestamps**, so it cannot exercise
ReviewRadar's cohort signals (burst, ring) — and, just as importantly, Ott's
deceptive reviews were each written *independently* by a different Mechanical Turk
worker. They are independent fabrications, **not a coordinated campaign**. That makes
Ott the perfect honesty test for two claims:

  1. the per-review *prose* signal should separate deceptive from truthful, and
  2. *template* clustering should stay QUIET on Ott's fakes — because independent
     fabrications share no skeleton. A tool that "detects fake reviews" by flagging
     Ott's deceptive set as a template campaign would be lying; ReviewRadar does not.
"""

from __future__ import annotations

import urllib.request
from datetime import datetime, timezone
from pathlib import Path

from .models import Review

OTT_URL = "https://myleott.com/op_spam_v1.4.zip"
_EPOCH = datetime.fromtimestamp(0, tz=timezone.utc)


def find_ott_root(base: str | Path = "data/raw") -> Path | None:
    base = Path(base)
    for cand in (base / "op_spam_v1.4", base):
        if cand.exists() and any(cand.rglob("*.txt")):
            # prefer the dir that actually contains the polarity folders
            if (cand / "positive_polarity").exists() or (cand / "negative_polarity").exists():
                return cand
    # search for the marker folder anywhere under base
    for d in base.rglob("positive_polarity"):
        return d.parent
    return None


def ensure_ott(base: str | Path = "data/raw") -> Path | None:
    """Return the Ott corpus root, downloading + extracting if needed and possible."""
    root = find_ott_root(base)
    if root:
        return root
    base = Path(base)
    base.mkdir(parents=True, exist_ok=True)
    zip_path = base / "op_spam_v1.4.zip"
    try:
        if not zip_path.exists():
            urllib.request.urlretrieve(OTT_URL, zip_path)  # noqa: S310
        import zipfile
        with zipfile.ZipFile(zip_path) as zf:
            zf.extractall(base)
    except Exception:
        return None
    return find_ott_root(base)


def load_ott(base: str | Path = "data/raw") -> tuple[list[Review], dict[str, int]]:
    """Load Ott reviews. Returns (reviews, labels) where labels maps the synthetic
    per-review product_id -> 1 (deceptive) / 0 (truthful).

    We assign each review a ``product_id`` of ``ott:<polarity>:<label>`` so the
    template signal can be run over each class as a pseudo-cohort, and a unique
    ``reviewer_id`` per file (no reviewer metadata exists in Ott)."""
    root = find_ott_root(base)
    if root is None:
        raise FileNotFoundError(
            "Ott corpus not found under data/raw. Run data/download.sh first.")

    reviews: list[Review] = []
    labels: dict[str, int] = {}
    for txt in sorted(root.rglob("*.txt")):
        parts = txt.parts
        polarity = "positive" if "positive_polarity" in parts else "negative"
        deceptive = any("deceptive" in p for p in parts)
        label = 1 if deceptive else 0
        pid = f"ott:{polarity}:{'deceptive' if deceptive else 'truthful'}"
        labels[pid] = label
        reviews.append(Review(
            product_id=pid,
            reviewer_id=f"ott-{txt.stem}",
            rating=5.0 if polarity == "positive" else 1.0,
            timestamp=_EPOCH,
            text=txt.read_text(encoding="utf-8", errors="ignore").strip(),
            verified_purchase=None,
            raw={"polarity": polarity, "deceptive": deceptive},
        ))
    return reviews, labels
