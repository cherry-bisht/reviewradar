"""Regression tests for the ring-sparsity fix (tight/dense small-block path).

The critique found a real miss: a thin ring co-reviewing only TWO products produced
no broad-path edges and scored clean. These tests pin both halves of the fix:

  * the thin 2-product ring is now CAUGHT (recall), and
  * a legitimate complementary-purchase cluster of aged/verified buyers is NOT
    flagged (the false-positive guard that the provenance-only `ring_thinness`
    gate provides).
"""

import unittest

from reviewradar import ingest, gendata
from reviewradar.features import ring, account


def _day(o):
    return gendata._day(o)


def _profiles_thinness(reviews):
    profs = account.build_profiles(reviews)
    return {rid: p.ring_thinness for rid, p in profs.items()}


class TestRingSparsity(unittest.TestCase):
    def test_thin_two_product_ring_is_caught(self):
        """18 new/unverified accounts co-reviewing exactly 2 products -> tight ring."""
        recs = []
        accts = [f"ring{i}" for i in range(18)]
        for pid in ("P1", "P2"):
            for a in accts:                       # the ring, thin + unverified + new
                recs.append({"product_id": pid, "reviewer_id": a, "rating": 5,
                             "timestamp": _day(10), "text": "great product love it",
                             "verified_purchase": False, "account_age_days": 5})
            for o in range(25):                   # organic camouflage
                recs.append({"product_id": pid, "reviewer_id": f"org-{pid}-{o}", "rating": 4,
                             "timestamp": _day(o), "text": "decent enough for the price",
                             "verified_purchase": True, "account_age_days": 800})
        reviews = ingest.load_records(recs)
        thin = _profiles_thinness(reviews)

        # broad-only (old behaviour) finds nothing
        self.assertEqual(ring.detect_rings(reviews, thinness=None), [])
        # tight path finds the block
        rings = ring.detect_rings(reviews, thinness=thin)
        self.assertTrue(rings, "tight/dense path should detect the 2-product ring")
        self.assertEqual(rings[0].kind, "tight")
        self.assertGreaterEqual(len(rings[0].members), 6)

        cohort = [r for r in reviews if r.product_id == "P1"]
        sig = ring.analyze(cohort, rings=rings, thinness=thin)
        self.assertGreater(sig.score, 0.0)
        self.assertTrue(sig.detail["verifiable"])
        self.assertTrue(sig.detail["strong"])  # >=8 members -> floors to coordinated

    def test_legit_complementary_purchase_not_flagged(self):
        """Aged, verified buyers who co-purchase two related products (phone+case)
        must NOT form a ring — the provenance gate excludes them."""
        recs = []
        for i in range(40):                       # 40 honest buyers, both products
            for pid in ("phone", "case"):
                recs.append({"product_id": pid, "reviewer_id": f"buyer{i}", "rating": 5,
                             "timestamp": _day(i), "text": "works well, happy with it",
                             "verified_purchase": True, "account_age_days": 600})
        reviews = ingest.load_records(recs)
        thin = _profiles_thinness(reviews)
        rings = ring.detect_rings(reviews, thinness=thin)
        # no thin block: every account is aged + verified -> ring_thinness ~ 0
        self.assertEqual(rings, [], "aged/verified complementary buyers must not form a ring")

    def test_degrades_without_provenance_metadata(self):
        """With no verified/age metadata, the tight path must not fire on monotone
        ratings alone (avoids the honest-monotone-buyer false positive)."""
        recs = []
        accts = [f"u{i}" for i in range(18)]
        for pid in ("P1", "P2"):
            for a in accts:
                recs.append({"product_id": pid, "reviewer_id": a, "rating": 5,
                             "timestamp": _day(10), "text": "great"})  # no verified/age
        reviews = ingest.load_records(recs)
        thin = _profiles_thinness(reviews)
        # ring_thinness is neutral (0.0) without provenance -> no tight ring
        self.assertEqual(ring.detect_rings(reviews, thinness=thin), [])

    def test_synthetic_sparsering_products_flagged_end_to_end(self):
        """The bundled sparse-ring campaign products score coordinated end-to-end."""
        from reviewradar.score import scan
        recs, labels = gendata.generate(seed=7)
        reviews = ingest.load_records(recs)
        scores = {p.product_id: p for p in scan(reviews)}
        sr = [pid for pid in labels if pid.startswith("sparsering-product")]
        self.assertTrue(sr, "generator should emit sparse-ring products")
        for pid in sr:
            self.assertGreaterEqual(scores[pid].suspicion, 0.30,
                                    f"{pid} (thin 2-product ring) must be flagged")
            self.assertEqual(scores[pid].signals["ring"].detail.get("ring_kind"), "tight")


if __name__ == "__main__":
    unittest.main()
