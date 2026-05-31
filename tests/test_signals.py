import random
import unittest

from reviewradar import ingest, gendata
from reviewradar.features import template, burst, account, prose


def _day(o):
    return gendata._day(o)


class TestTemplate(unittest.TestCase):
    def test_clusters_templated_not_diverse(self):
        rng = random.Random(1)
        recs = []
        # 8 reviews from one spun skeleton
        for i in range(8):
            recs.append({"product_id": "p", "reviewer_id": f"t{i}", "rating": 5,
                         "timestamp": _day(i), "text": gendata._spun_text(rng, "widget")})
        # 8 genuinely diverse reviews
        for i in range(8):
            recs.append({"product_id": "p", "reviewer_id": f"o{i}", "rating": 4,
                         "timestamp": _day(i), "text": gendata._clean_text(rng)})
        reviews = ingest.load_records(recs)
        sig = template.analyze(reviews, product_name="p")
        self.assertGreaterEqual(sig.detail["largest_cluster"], 4)
        self.assertGreater(sig.score, 0.25)

    def test_diverse_only_low(self):
        rng = random.Random(2)
        recs = [{"product_id": "p", "reviewer_id": f"o{i}", "rating": 4,
                 "timestamp": _day(i), "text": gendata._clean_text(rng)} for i in range(20)]
        reviews = ingest.load_records(recs)
        sig = template.analyze(reviews, product_name="p")
        self.assertLess(sig.score, 0.2)


class TestBurst(unittest.TestCase):
    def test_spike_flagged(self):
        rng = random.Random(3)
        recs = []
        # 40 five-star reviews in a 5-day burst
        for i in range(40):
            recs.append({"product_id": "p", "reviewer_id": f"b{i}", "rating": 5,
                         "timestamp": _day(100 + rng.uniform(0, 5)),
                         "text": gendata._clean_text(rng)})
        # 12 spread out before
        for i in range(12):
            recs.append({"product_id": "p", "reviewer_id": f"s{i}", "rating": rng.randint(3, 5),
                         "timestamp": _day(rng.uniform(0, 90)), "text": gendata._clean_text(rng)})
        reviews = ingest.load_records(recs)
        sig = burst.analyze(reviews)
        self.assertGreater(sig.score, 0.35)
        self.assertGreaterEqual(sig.detail["z"], 4)

    def test_steady_not_flagged(self):
        rng = random.Random(4)
        recs = [{"product_id": "p", "reviewer_id": f"u{i}", "rating": rng.randint(1, 5),
                 "timestamp": _day(i * 2), "text": gendata._clean_text(rng)} for i in range(60)]
        reviews = ingest.load_records(recs)
        sig = burst.analyze(reviews)
        self.assertLess(sig.score, 0.3)


class TestAccount(unittest.TestCase):
    def test_thin_vs_healthy(self):
        recs = [
            # thin: single review, unverified, 5-star, new account
            {"product_id": "p", "reviewer_id": "thin", "rating": 5, "timestamp": _day(1),
             "text": "great", "verified_purchase": False, "account_age_days": 2},
        ]
        # healthy reviewer with history across products, varied ratings, verified, old
        for i in range(5):
            recs.append({"product_id": f"q{i}", "reviewer_id": "healthy", "rating": (i % 5) + 1,
                         "timestamp": _day(i * 40), "text": "x", "verified_purchase": True,
                         "account_age_days": 1000})
        profiles = account.build_profiles(ingest.load_records(recs))
        self.assertGreater(profiles["thin"].thinness, 0.6)
        self.assertLess(profiles["healthy"].thinness, 0.3)

    def test_degrades_without_verified(self):
        recs = [{"product_id": "p", "reviewer_id": "u", "rating": 5, "timestamp": _day(1), "text": "x"}]
        prof = account.build_profiles(ingest.load_records(recs))["u"]
        self.assertIsNone(prof.verified_ratio)  # not guessed


class TestProse(unittest.TestCase):
    def test_filler_high_specific_low(self):
        filler = prose.review_prose_score("Amazing product, highly recommend, works great, love it!")
        specific = prose.review_prose_score(
            "The 10 inch blade stayed sharp for 4 months and the handle is 5 inches.")
        self.assertGreater(filler, specific)
        self.assertGreater(filler, 0.5)


if __name__ == "__main__":
    unittest.main()
