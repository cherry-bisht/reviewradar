import unittest
from datetime import timezone

from reviewradar import ingest


class TestIngest(unittest.TestCase):
    def test_list_of_dicts(self):
        revs = ingest.load_records([
            {"product_id": "p1", "reviewer_id": "u1", "rating": 5,
             "timestamp": "2026-01-01T00:00:00Z", "text": "great", "verified_purchase": True},
        ])
        self.assertEqual(len(revs), 1)
        self.assertEqual(revs[0].product_id, "p1")
        self.assertEqual(revs[0].rating, 5.0)
        self.assertTrue(revs[0].verified_purchase)
        self.assertEqual(revs[0].timestamp.tzinfo, timezone.utc)

    def test_aliases(self):
        revs = ingest.load_records([
            {"asin": "B01", "user": "bob", "stars": "4", "date": "2026-02-03",
             "body": "ok product", "verified": "yes"},
        ])
        r = revs[0]
        self.assertEqual(r.product_id, "B01")
        self.assertEqual(r.reviewer_id, "bob")
        self.assertEqual(r.rating, 4.0)
        self.assertEqual(r.text, "ok product")
        self.assertTrue(r.verified_purchase)

    def test_epoch_and_ms(self):
        secs = ingest.review_from_dict({"timestamp": 1700000000})
        ms = ingest.review_from_dict({"timestamp": 1700000000000})
        self.assertAlmostEqual(secs.epoch, 1700000000, places=0)
        self.assertAlmostEqual(ms.epoch, 1700000000, places=0)

    def test_extension_payload_top_level_pid(self):
        revs = ingest.load_records({"product_id": "page-url",
                                    "reviews": [{"reviewer_id": "a", "rating": 5, "text": "x"}]})
        self.assertEqual(revs[0].product_id, "page-url")

    def test_grouped_mapping(self):
        revs = ingest.load_records({"p1": [{"reviewer_id": "a", "rating": 5, "text": "x"}],
                                    "p2": [{"reviewer_id": "b", "rating": 1, "text": "y"}]})
        self.assertEqual({r.product_id for r in revs}, {"p1", "p2"})

    def test_rating_clamped(self):
        self.assertEqual(ingest.review_from_dict({"rating": 99}).rating, 5.0)
        self.assertEqual(ingest.review_from_dict({"rating": "bad"}).rating, 0.0)

    def test_group_by_product_sorted(self):
        revs = ingest.load_records([
            {"product_id": "p", "reviewer_id": "a", "rating": 5, "timestamp": "2026-02-01", "text": "b"},
            {"product_id": "p", "reviewer_id": "b", "rating": 5, "timestamp": "2026-01-01", "text": "a"},
        ])
        grouped = ingest.group_by_product(revs)
        self.assertEqual([r.text for r in grouped["p"]], ["a", "b"])  # chronological


if __name__ == "__main__":
    unittest.main()
