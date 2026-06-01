"""Tests for the cross-page aggregation store (the extension's ring-enabling backend)."""

import unittest

from reviewradar.aggregate import AggregateStore
from reviewradar import gendata, ingest


class TestAggregateStore(unittest.TestCase):
    def test_dedup_and_summary(self):
        store = AggregateStore()
        payload = {"product_id": "p1", "reviews": [
            {"reviewer_id": "a", "rating": 5, "timestamp": "2026-01-01", "text": "x"},
            {"reviewer_id": "b", "rating": 4, "timestamp": "2026-01-02", "text": "y"},
        ]}
        s1 = store.add(payload)
        self.assertEqual(s1["added"], 2)
        s2 = store.add(payload)               # same page again -> deduped
        self.assertEqual(s2["added"], 0)
        self.assertEqual(store.summary()["products"], 1)
        self.assertEqual(store.summary()["reviewers"], 2)

    def test_ring_fires_only_after_cross_product_accumulation(self):
        # Feed a ring campaign one product at a time; the ring signal needs >=2
        # of the shared products present before it can fire.
        recs, labels = gendata.generate(seed=7, n_coordinated=6, n_clean=0,
                                        n_sparse=0, n_sparse_ring=0)
        reviews = ingest.load_records(recs)
        by_pid = {}
        for r in reviews:
            by_pid.setdefault(r.product_id, []).append(r.to_dict())
        coord = [pid for pid in by_pid if pid.startswith("coord-product")]

        store = AggregateStore()
        # after ONE product: no cross-product ring possible
        store.add({"product_id": coord[0], "reviews": by_pid[coord[0]]})
        first = {p["product_id"]: p for p in store.scan()}
        self.assertEqual(first[coord[0]]["signals"]["ring"]["score"], 0.0)

        # after accumulating several products, the ring becomes visible
        for pid in coord[1:]:
            store.add({"product_id": pid, "reviews": by_pid[pid]})
        full = {p["product_id"]: p for p in store.scan()}
        self.assertGreater(full[coord[0]]["signals"]["ring"]["score"], 0.0)
        self.assertGreaterEqual(full[coord[0]]["suspicion"], 0.30)

    def test_persist_roundtrip(self):
        import tempfile, os
        fd, path = tempfile.mkstemp(suffix=".jsonl")
        os.close(fd)
        try:
            s1 = AggregateStore(persist_path=path)
            s1.add({"product_id": "p", "reviews": [
                {"reviewer_id": "a", "rating": 5, "timestamp": "2026-01-01", "text": "x"}]})
            s2 = AggregateStore(persist_path=path)   # reload from disk
            self.assertEqual(s2.summary()["total_reviews"], 1)
        finally:
            os.path.exists(path) and os.unlink(path)


if __name__ == "__main__":
    unittest.main()
