import unittest

from reviewradar import ingest, gendata
from reviewradar.features import ring


def _build(co_reviewers, products, organic_per_product):
    """A ring of `co_reviewers` accounts that all review every product in
    `products`, plus organic reviewers unique to each product."""
    recs = []
    for pi, p in enumerate(products):
        for a in range(co_reviewers):
            recs.append({"product_id": p, "reviewer_id": f"ring{a}", "rating": 5,
                         "timestamp": gendata._day(pi + a), "text": "great"})
        for o in range(organic_per_product):
            recs.append({"product_id": p, "reviewer_id": f"org-{p}-{o}", "rating": 4,
                         "timestamp": gendata._day(100 + o), "text": "fine"})
    return ingest.load_records(recs)


class TestRing(unittest.TestCase):
    def test_detects_co_review_block(self):
        products = [f"P{i}" for i in range(6)]   # 6 shared products
        reviews = _build(co_reviewers=8, products=products, organic_per_product=10)
        rings = ring.detect_rings(reviews)
        self.assertTrue(rings, "expected at least one ring")
        r0 = rings[0]
        self.assertGreaterEqual(len(r0.members), 4)
        self.assertGreaterEqual(len(r0.products), 5)
        # attribution to a product
        p0 = [rv for rv in reviews if rv.product_id == "P0"]
        sig = ring.analyze(p0, rings=rings)
        self.assertGreater(sig.score, 0.0)
        self.assertGreaterEqual(len(sig.detail["ring_members_here"]), 4)

    def test_no_ring_in_organic(self):
        # each reviewer reviews exactly one product -> no co-review structure
        recs = []
        for p in range(8):
            for o in range(20):
                recs.append({"product_id": f"P{p}", "reviewer_id": f"u-{p}-{o}", "rating": 4,
                             "timestamp": gendata._day(o), "text": "ok"})
        reviews = ingest.load_records(recs)
        self.assertEqual(ring.detect_rings(reviews), [])

    def test_camouflage_does_not_dissolve_ring(self):
        products = [f"P{i}" for i in range(6)]
        reviews = _build(co_reviewers=8, products=products, organic_per_product=10)
        # ring accounts each add a few honest reviews on unique products (camouflage)
        extra = []
        for a in range(8):
            for c in range(3):
                extra.append({"product_id": f"camo-{a}-{c}", "reviewer_id": f"ring{a}",
                              "rating": 3, "timestamp": gendata._day(200 + c), "text": "meh"})
        reviews = reviews + ingest.load_records(extra)
        rings = ring.detect_rings(reviews)
        self.assertTrue(rings)
        self.assertGreaterEqual(len(rings[0].members), 4)


if __name__ == "__main__":
    unittest.main()
