import unittest

from reviewradar import ingest, gendata
from reviewradar.score import scan
from reviewradar import bakeoff


class TestEndToEnd(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # 6 coordinated products so the ring (needs >=5 shared products) can form.
        cls.recs, cls.labels = gendata.generate(seed=11, n_coordinated=6, n_clean=4, n_sparse=2)
        cls.reviews = ingest.load_records(cls.recs)
        cls.scores = {p.product_id: p for p in scan(cls.reviews)}

    def test_coordinated_flagged(self):
        for pid, y in self.labels.items():
            if y == 1:
                ps = self.scores[pid]
                self.assertGreaterEqual(ps.suspicion, 0.30,
                                        f"{pid} should be flagged, got {ps.suspicion}")

    def test_clean_not_flagged(self):
        for pid in self.scores:
            if pid.startswith("clean-product"):
                self.assertLess(self.scores[pid].suspicion, 0.30,
                                f"{pid} should be clean, got {self.scores[pid].suspicion}")

    def test_viral_clean_stays_under_bar(self):
        ps = self.scores["viral-clean-product"]
        self.assertLess(ps.suspicion, 0.30,
                        f"viral-but-clean should not be flagged, got {ps.suspicion}")
        # ...even though its burst signal is elevated
        self.assertGreater(ps.signals["burst"].score, 0.2)

    def test_sparse_near_zero(self):
        for pid in self.scores:
            if pid.startswith("sparse-product"):
                self.assertTrue(self.scores[pid].sparse)
                self.assertLessEqual(self.scores[pid].suspicion, 0.20)

    def test_floor_excludes_burst(self):
        # a product floored to coordinated must cite ring or template, never burst alone
        for ps in self.scores.values():
            if ps.floored and ps.floor_reason:
                self.assertNotIn("burst", ps.floor_reason.lower())

    def test_bakeoff_recall_perfect_on_synthetic(self):
        res = bakeoff.run(self.reviews, self.labels)
        # On the (clean-by-construction) synthetic corpus we expect strong separation.
        self.assertEqual(res["combined"].fn, 0, "no coordinated product should be missed")
        self.assertGreaterEqual(res["combined"].precision, 0.8)


if __name__ == "__main__":
    unittest.main()
