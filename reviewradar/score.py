"""Scoring — product/cluster suspicion blend + the coordination floor.

The unit of output is the **product** (drill down to the **cluster**), never the
review. The product suspicion is a weighted blend of the five signal sub-scores,
with a *floor*: a strong reviewer-ring or a high-confidence template cluster floors
the product at "needs a look", because a verifiable coordination structure should
not be averaged away by a large tail of organic reviews. Burst alone never floors
(a viral product trips burst only and stays under the bar).

Bands:  <0.30 clean · 0.30-0.55 worth a look · >=0.55 likely coordinated.
"""

from __future__ import annotations

from dataclasses import dataclass

from .models import Review, ProductScore, SignalScore, band_for, BAND_LOOK, BAND_COORDINATED
from .ingest import group_by_product
from .features import template, burst, ring, account, prose


@dataclass
class ScanConfig:
    sparse_min_reviews: int = 10        # below this, cohort stats are unreliable -> score floored near 0
    sparse_cap: float = 0.20
    template_cfg: "template.TemplateConfig | None" = None
    ring_cfg: "ring.RingConfig | None" = None


class Scanner:
    """Precomputes population-level structures (reviewer profiles, rings, first-seen
    map) once, then scores each product against them."""

    def __init__(self, reviews: list[Review], cfg: ScanConfig | None = None):
        self.cfg = cfg or ScanConfig()
        self.reviews = reviews
        self.by_product = group_by_product(reviews)
        self.profiles = account.build_profiles(reviews)
        # Per-reviewer *provenance* thinness feeds the tight/dense ring path so it
        # only fires on blocks of new/unverified accounts — never legitimate
        # complementary-purchase clusters of aged, verified buyers.
        self.thinness = {rid: p.ring_thinness for rid, p in self.profiles.items()}
        self.rings = ring.detect_rings(reviews, self.cfg.ring_cfg, thinness=self.thinness)
        self.first_seen: dict[str, float] = {}
        for r in sorted(reviews, key=lambda r: r.epoch):
            if r.epoch > 86400:
                self.first_seen.setdefault(r.reviewer_id, r.epoch)

    def score_product(self, product_id: str) -> ProductScore:
        revs = self.by_product[product_id]
        n = len(revs)
        avg_rating = sum(r.rating for r in revs) / n if n else 0.0

        sigs = {
            "template": template.analyze(revs, product_name=product_id, cfg=self.cfg.template_cfg),
            "burst": burst.analyze(revs, first_seen=self.first_seen,
                                   min_reviews=min(8, self.cfg.sparse_min_reviews)),
            "ring": ring.analyze(revs, rings=self.rings, cfg=self.cfg.ring_cfg),
            "account": account.analyze(revs, profiles=self.profiles),
            "prose": prose.analyze(revs),
        }

        raw = sum(s.weighted for s in sigs.values())
        suspicion = raw
        floored = False
        floor_reason = None

        floor, reason = self._coordination_floor(sigs, n)
        corroboration = 0.0
        if floor > 0.0:
            # Corroboration stacks ABOVE the floor: a verifiable structure sets the
            # floor, and every *additional* independent signal that fires pushes the
            # score up into the headroom, so ring+burst+template reads hotter than
            # ring alone. This only ever raises an already-flagged product, so it
            # cannot create a false positive (a clean product is never floored).
            corroboration = self._corroboration_bonus(sigs, floor, trigger_reason=reason)
            floored_value = min(1.0, floor + corroboration)
            if floored_value > suspicion:
                suspicion = floored_value
                floored = True
                floor_reason = reason

        sparse = n < self.cfg.sparse_min_reviews
        if sparse:
            suspicion = min(suspicion, self.cfg.sparse_cap)
            floored = False
            floor_reason = None
            sigs["__note__"] = SignalScore(
                "note", 0.0, 0.0,
                [f"sparse cohort ({n} reviews): too few for reliable burst/ring statistics"], {})

        suspicion = max(0.0, min(1.0, suspicion))
        ps = ProductScore(
            product_id=product_id,
            n_reviews=n,
            avg_rating=avg_rating,
            suspicion=suspicion,
            raw_suspicion=raw,
            band=band_for(suspicion),
            signals=sigs,
            floored=floored,
            floor_reason=floor_reason,
            sparse=sparse,
        )
        if floored and corroboration > 0.005:
            ps.floor_reason = f"{floor_reason} (+{corroboration:.2f} from corroborating signals)"
        ps.headline = self._headline(ps)
        return ps

    # signals that count as independent corroboration (structural + behavioral +
    # statistical) — prose is excluded (lowest-trust, per-review stylistic).
    _CORROB_SIGNALS = ("template", "burst", "ring", "account")

    def _corroboration_bonus(self, sigs: dict[str, SignalScore], floor: float,
                             trigger_reason: str | None) -> float:
        """Bonus added on top of the floor, scaled by how many OTHER signals fire.

        The signal that set the floor is the 'trigger'; only the *remaining* firing
        signals add to the bonus, so a single-signal hit stays exactly at the floor
        while a multi-signal hit climbs toward 1.0. The bonus consumes the headroom
        between the floor and 1.0, so it can never lower a score or cross a band
        downward."""
        firing = [(k, sigs[k].score) for k in self._CORROB_SIGNALS if sigs[k].score >= 0.30]
        if not firing:
            return 0.0
        trigger = "ring" if (trigger_reason and "ring" in trigger_reason) else (
            "template" if (trigger_reason and "template" in trigger_reason) else None)
        # extra strength = sum of firing-signal scores, minus the trigger's own score
        extra = sum(s for k, s in firing if k != trigger)
        if extra <= 0:
            return 0.0
        headroom = 1.0 - floor
        # two strongly-corroborating signals (~score 1.0 each) consume ~the full
        # headroom; one moderate signal consumes a fraction. Saturating, bounded.
        return headroom * min(1.0, extra / 2.0)

    def _coordination_floor(self, sigs: dict[str, SignalScore], n: int) -> tuple[float, str | None]:
        """Only *verifiable structural* signals (ring, template) may floor a score —
        never burst, account, or prose (those can fire on honest cohorts). Thresholds
        are set above what coincidental near-duplication produces in large organic
        cohorts, so a clean blockbuster product is not floored.

        The ring's ``verifiable``/``strong`` flags come from ``ring.analyze`` and cover
        BOTH a wide broad-path ring AND a tight dense block of thin accounts sharing
        as few as two products (the ring-sparsity fix)."""
        t, r = sigs["template"], sigs["ring"]
        ring_members = r.detail.get("n_members_here", len(r.detail.get("ring_members_here", [])))
        ring_shared = len(r.detail.get("shared_products", []))
        largest = t.detail.get("largest_cluster", 0)
        clustered = t.detail.get("clustered_fraction", 0.0)
        big_template = largest >= max(5, 0.1 * n) and clustered >= 0.35

        # Strong, verifiable structure -> "likely coordinated".
        if r.detail.get("strong"):
            return BAND_COORDINATED, (
                f"reviewer ring: {ring_members} ring accounts sharing {ring_shared} products")
        if big_template:
            return BAND_COORDINATED, (
                f"template cluster: {largest} reviews share one skeleton")
        # A verifiable but smaller structure -> "worth a look".
        if r.detail.get("verifiable"):
            return BAND_LOOK, (
                f"reviewer ring present: {ring_members} accounts share {ring_shared} products")
        return 0.0, None

    def _headline(self, ps: ProductScore) -> str:
        parts = [f"{ps.n_reviews} reviews", f"{ps.avg_rating:.1f}★"]
        b = ps.signals.get("burst")
        if b and b.detail.get("fraction_in_window", 0) >= 0.3:
            frac = int(b.detail["fraction_in_window"] * 100)
            w = b.detail.get("window_days")
            ds = b.detail.get("window_start", "")
            parts.append(f"{frac}% in a {w}-day window from {ds}")
        a = ps.signals.get("account")
        if a and a.detail.get("verified_available") and a.detail.get("verified_ratio") is not None:
            parts.append(f"{int(a.detail['verified_ratio']*100)}% verified")
        return " · ".join(parts)

    def scan(self) -> list[ProductScore]:
        out = [self.score_product(pid) for pid in self.by_product]
        out.sort(key=lambda p: p.suspicion, reverse=True)
        return out


def scan(reviews: list[Review], cfg: ScanConfig | None = None) -> list[ProductScore]:
    """Convenience: build a Scanner and score every product."""
    return Scanner(reviews, cfg).scan()
