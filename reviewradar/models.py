"""Core data structures shared across the engine.

These are deliberately plain dataclasses so they serialise cleanly to/from JSON
(the dataset path, the extension payload, and the API all speak JSON).
"""

from __future__ import annotations

from dataclasses import dataclass, field, asdict
from datetime import datetime, timezone
from typing import Any, Optional


@dataclass
class Review:
    """A single normalised review.

    Only ``product_id`` and ``text`` are strictly required to exist; everything
    else degrades gracefully (see ``account.py`` and ``WHERE_IT_FAILS.md``) so the
    engine still runs on partial scrapes where, e.g., verified-purchase flags or
    account ages are not exposed by the marketplace.
    """

    product_id: str
    reviewer_id: str
    rating: float
    timestamp: datetime
    text: str
    verified_purchase: Optional[bool] = None
    # Optional reviewer metadata when the platform exposes it (often it doesn't).
    account_age_days: Optional[int] = None
    reviewer_total_reviews: Optional[int] = None
    raw: dict = field(default_factory=dict, repr=False)

    @property
    def epoch(self) -> float:
        return self.timestamp.timestamp()

    def to_dict(self) -> dict:
        d = asdict(self)
        d.pop("raw", None)
        d["timestamp"] = self.timestamp.astimezone(timezone.utc).isoformat()
        return d


@dataclass
class SignalScore:
    """One signal's contribution to a product, plus the human-facing evidence."""

    name: str
    score: float            # 0..1
    weight: float           # contribution weight in the blend
    evidence: list[str] = field(default_factory=list)
    detail: dict[str, Any] = field(default_factory=dict)

    @property
    def weighted(self) -> float:
        return self.score * self.weight

    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "score": round(self.score, 4),
            "weight": self.weight,
            "weighted": round(self.weighted, 4),
            "evidence": self.evidence,
            "detail": self.detail,
        }


@dataclass
class ProductScore:
    """The unit of output: one product, its suspicion score, and why."""

    product_id: str
    n_reviews: int
    avg_rating: float
    suspicion: float                 # final, floored, 0..1
    raw_suspicion: float             # pre-floor weighted blend
    band: str                        # clean | look | coordinated
    signals: dict[str, SignalScore] = field(default_factory=dict)
    floored: bool = False
    floor_reason: Optional[str] = None
    sparse: bool = False
    headline: str = ""

    def to_dict(self) -> dict:
        return {
            "product_id": self.product_id,
            "n_reviews": self.n_reviews,
            "avg_rating": round(self.avg_rating, 3),
            "suspicion": round(self.suspicion, 4),
            "raw_suspicion": round(self.raw_suspicion, 4),
            "band": self.band,
            "floored": self.floored,
            "floor_reason": self.floor_reason,
            "sparse": self.sparse,
            "headline": self.headline,
            "signals": {k: v.to_dict() for k, v in self.signals.items()},
        }


# Band thresholds — the shipping cut is 0.30 (see README "Bake-Off").
BAND_LOOK = 0.30
BAND_COORDINATED = 0.55


def band_for(score: float) -> str:
    if score >= BAND_COORDINATED:
        return "coordinated"
    if score >= BAND_LOOK:
        return "look"
    return "clean"
