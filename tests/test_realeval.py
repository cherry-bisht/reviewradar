"""Tests for the real-world eval harness.

The Amazon-dependent test self-skips when the category isn't downloaded, so the
suite stays green in a bare checkout. The injection logic is tested directly with a
tiny synthetic 'real' background so it runs everywhere.
"""

import unittest

from reviewradar import realeval, ingest, gendata
from reviewradar.score import scan
from reviewradar.models import BAND_LOOK


class TestRealEvalInjection(unittest.TestCase):
    def test_injection_relabels_and_is_detected_against_a_background(self):
        # Build a small ORGANIC background (diverse text, unique reviewers, verified).
        import random
        rng = random.Random(3)
        bg = []
        for pi in range(6):
            for _ in range(40):
                bg.append({"product_id": f"real-{pi}", "reviewer_id": f"u{rng.randint(0, 99999)}",
                           "rating": rng.randint(3, 5), "timestamp": gendata._day(rng.uniform(0, 300)),
                           "text": gendata._clean_text(rng), "verified_purchase": True})
        mixed, injected = realeval.inject_campaigns(bg, n_campaigns=4, seed=19)
        self.assertEqual(len(injected), 4)
        self.assertTrue(all(pid.startswith("INJECTED::") for pid in injected))

        scores = {p.product_id: p for p in scan(ingest.load_records(mixed))}
        caught = [pid for pid in injected if scores[pid].suspicion >= BAND_LOOK]
        self.assertEqual(len(caught), 4, "all injected campaigns should be caught")
        # the organic background should stay mostly clean
        real_flagged = [pid for pid in scores
                        if pid.startswith("real-") and scores[pid].suspicion >= BAND_LOOK]
        self.assertEqual(len(real_flagged), 0)


class TestRealEvalAmazon(unittest.TestCase):
    def test_amazon_if_present(self):
        from pathlib import Path
        if not realeval._amazon_path("data/raw").exists():
            self.skipTest("Amazon category not downloaded (run real-eval --download)")
        res = realeval.run("data/raw", n_campaigns=4)
        self.assertEqual(res["n_injected_caught"], res["n_injected"])
        # specificity: the tool must not invent rings from the real organic crowd
        self.assertEqual(res["real_rings_detected"], 0)
        # and flag only a tiny fraction of real products
        self.assertLess(len(res["real_flagged"]) / max(1, res["n_real_products"]), 0.05)


if __name__ == "__main__":
    unittest.main()
