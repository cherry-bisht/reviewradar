"""Signal 4 — Account behavior (behavioral).

Per-reviewer features that *corroborate* the cohort signals — never convict an
account alone: lifetime review count, verified-purchase ratio, rating monotony
(only-ever-5★ accounts), account age, and review-burst tenure. The product-level
sub-score is the mean "thinness" of the cohort's reviewers.

Degrades gracefully: whichever metadata the platform doesn't expose (verified
flags, account ages) is simply dropped from the per-reviewer average rather than
guessed at. See WHERE_IT_FAILS.md (#4).
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field

from ..models import Review, SignalScore


def _clamp(x: float) -> float:
    return max(0.0, min(1.0, x))


@dataclass
class ReviewerProfile:
    reviewer_id: str
    n_reviews: int                     # observed in THIS dataset (may be a sample)
    n_products: int
    distinct_ratings: int
    only_extreme: bool                 # every review is 5★ (or every review 1★)
    verified_ratio: float | None
    account_age_days: int | None
    tenure_days: float | None
    platform_reviews: int | None = None  # platform-wide lifetime count, if the data exposes it
    ratings: list[float] = field(default_factory=list)

    @property
    def thinness(self) -> float:
        """0..1 — higher means thinner / more single-purpose. Averages only the
        components we actually have evidence for.

        IMPORTANT: a dataset is usually a *sample* of a platform, so an organic
        reviewer typically appears only once here even though they have a real
        history elsewhere. We therefore judge lifetime-count and rating-monotony
        ONLY when we've observed the reviewer more than once (or platform-wide
        ``reviewer_total_reviews`` is supplied); otherwise we lean on the signals
        that are valid per-observation: verified-purchase and account age. This
        keeps honest single-review users from looking thin (see WHERE_IT_FAILS #4)."""
        comps: list[float] = []
        # Lifetime count + rating monotony — only meaningful with >1 observation
        # (or an explicit platform-wide count).
        lifetime = self.platform_reviews if self.platform_reviews is not None else self.n_reviews
        if lifetime >= 2 or self.platform_reviews is not None:
            comps.append(_clamp((3 - lifetime) / 2))
            if self.distinct_ratings <= 1:
                comps.append(1.0)
            elif self.distinct_ratings == 2:
                comps.append(0.4)
            else:
                comps.append(0.0)
            comps.append(1.0 if self.only_extreme else 0.0)
        if self.verified_ratio is not None:                    # unverified (if exposed)
            comps.append(1.0 - self.verified_ratio)
        if self.account_age_days is not None:                  # brand-new account (if exposed)
            comps.append(_clamp((30 - self.account_age_days) / 30))
        if self.tenure_days is not None and self.n_reviews >= 3:
            comps.append(_clamp((3 - self.tenure_days) / 3))   # all activity in a tiny window
        return sum(comps) / len(comps) if comps else 0.0

    @property
    def ring_thinness(self) -> float:
        """A STRICTER thinness used only to gate the tight/dense ring path.

        It uses ONLY account *provenance* — new account + unverified purchase — and
        deliberately ignores rating-monotony and low review-count, because honest
        low-activity buyers exhibit those too. The thing that separates a paid ring
        account from an honest complementary-purchase buyer ("phone" + "case") is
        that the ring account is freshly created and didn't really buy. When NEITHER
        provenance signal is available we return 0.0 (neutral) so the tight path
        simply doesn't fire rather than guessing — see WHERE_IT_FAILS #4."""
        comps: list[float] = []
        if self.verified_ratio is not None:
            comps.append(1.0 - self.verified_ratio)
        if self.account_age_days is not None:
            comps.append(_clamp((45 - self.account_age_days) / 45))
        if self.tenure_days is not None and self.n_reviews >= 3:
            comps.append(_clamp((3 - self.tenure_days) / 3))
        return sum(comps) / len(comps) if comps else 0.0

    def to_dict(self) -> dict:
        return {
            "reviewer_id": self.reviewer_id,
            "n_reviews": self.n_reviews,
            "n_products": self.n_products,
            "distinct_ratings": self.distinct_ratings,
            "only_extreme": self.only_extreme,
            "verified_ratio": self.verified_ratio,
            "account_age_days": self.account_age_days,
            "thinness": round(self.thinness, 3),
        }


def build_profiles(reviews: list[Review]) -> dict[str, ReviewerProfile]:
    by_reviewer: dict[str, list[Review]] = defaultdict(list)
    for r in reviews:
        by_reviewer[r.reviewer_id].append(r)

    profiles: dict[str, ReviewerProfile] = {}
    for rid, revs in by_reviewer.items():
        ratings = [r.rating for r in revs]
        rounded = {round(x) for x in ratings}
        verifieds = [r.verified_purchase for r in revs if r.verified_purchase is not None]
        verified_ratio = (sum(1 for v in verifieds if v) / len(verifieds)) if verifieds else None
        ages = [r.account_age_days for r in revs if r.account_age_days is not None]
        epochs = [r.epoch for r in revs if r.epoch > 86400]
        tenure = ((max(epochs) - min(epochs)) / 86400.0) if len(epochs) >= 2 else None
        only_extreme = all(x >= 4.5 for x in ratings) or all(x <= 1.5 for x in ratings)
        platform = [r.reviewer_total_reviews for r in revs if r.reviewer_total_reviews is not None]
        profiles[rid] = ReviewerProfile(
            reviewer_id=rid,
            n_reviews=len(revs),
            n_products=len({r.product_id for r in revs}),
            distinct_ratings=len(rounded),
            only_extreme=only_extreme,
            verified_ratio=verified_ratio,
            account_age_days=min(ages) if ages else None,
            tenure_days=tenure,
            platform_reviews=max(platform) if platform else None,
            ratings=ratings,
        )
    return profiles


def analyze(reviews: list[Review], profiles: dict[str, ReviewerProfile] | None = None,
            all_reviews: list[Review] | None = None) -> SignalScore:
    weight = 0.16
    if profiles is None:
        profiles = build_profiles(all_reviews or reviews)
    n = len(reviews)
    if n == 0:
        return SignalScore("account", 0.0, weight, [], {})

    reviewer_ids = {r.reviewer_id for r in reviews}
    thin_vals = [profiles[rid].thinness for rid in reviewer_ids if rid in profiles]
    score = sum(thin_vals) / len(thin_vals) if thin_vals else 0.0

    first_ever = sum(1 for rid in reviewer_ids
                     if rid in profiles and profiles[rid].n_reviews == 1)
    verifieds = [r.verified_purchase for r in reviews if r.verified_purchase is not None]
    verified_ratio = (sum(1 for v in verifieds if v) / len(verifieds)) if verifieds else None

    evidence = []
    frac_first = first_ever / len(reviewer_ids) if reviewer_ids else 0.0
    if frac_first >= 0.4 or score >= 0.4:
        parts = [f"{int(frac_first*100)}% of reviewers are first-ever (single-purpose)"]
        if verified_ratio is not None:
            parts.append(f"{int((1-verified_ratio)*100)}% unverified purchases")
        evidence.append("; ".join(parts))

    detail = {
        "mean_thinness": round(score, 3),
        "fraction_first_ever": round(frac_first, 3),
        "verified_ratio": round(verified_ratio, 3) if verified_ratio is not None else None,
        "verified_available": verified_ratio is not None,
    }
    return SignalScore("account", round(score, 4), weight, evidence, detail)
