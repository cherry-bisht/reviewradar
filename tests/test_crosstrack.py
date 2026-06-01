"""Tests for the cross-track text adapter and the Ott corpus loader.

The Ott test self-skips when the corpus hasn't been downloaded, so the suite stays
green in a bare checkout.
"""

import unittest
from pathlib import Path

from reviewradar import crosstrack


class TestCrossTrack(unittest.TestCase):
    def test_spun_docs_cluster_independent_dont(self):
        # A realistic content-farm skeleton: a long fixed body with only a few slots
        # spun. (Short, heavily-varied text is genuinely below the similarity bar —
        # that's correct behaviour, not a miss; see WHERE_IT_FAILS on short docs.)
        def farm(adj, verb, season):
            return (
                f"When it comes to choosing the {adj} wireless earbuds, there are a few "
                f"things every shopper should keep in mind before they decide to {verb}. "
                f"Our team spent weeks testing battery life, comfort, and sound quality "
                f"across a wide range of popular models on the market right now. In this "
                f"detailed guide we walk you through the most important features, explain "
                f"what actually matters for everyday use, and highlight the standout "
                f"options that deliver real value for your money this {season}. Read on "
                f"for our complete breakdown, hands-on impressions, and the exclusive "
                f"deals we managed to track down for our readers.")
        spun = [
            farm("best", "buy", "spring"),
            farm("top", "purchase", "summer"),
            farm("greatest", "order", "fall"),
            farm("finest", "grab", "winter"),
        ]
        indep = [
            "I stress-tested the hinge to 5000 cycles on a rig I built from an old "
            "printer; it loosened slightly after about 3000 and I logged the torque.",
            "The firmware update bricked mine until I reflashed over USB in recovery "
            "mode, which meant shorting two pads on the board with tweezers. Annoying.",
        ]
        docs = [(f"s{i}", t) for i, t in enumerate(spun)] + \
               [(f"i{i}", t) for i, t in enumerate(indep)]
        res = crosstrack.analyze_documents(docs, shingle_k=4, threshold=0.5)
        self.assertTrue(res.clusters, "spun docs should cluster")
        # the largest cluster should be the spun set, not the independent articles
        biggest = res.clusters[0]
        self.assertGreaterEqual(biggest["size"], 3)
        self.assertTrue(all(m.startswith("s") for m in biggest["members"]))

    def test_short_seo_template_clusters_adaptively(self):
        """Regression: a 3-doc SHORT SEO template clustered 0 at the old fixed
        (k=4, min_cluster=3) settings (post-normalisation Jaccard ~0.36 < 0.5) but
        must cluster under the adaptive defaults (shorter k + min_cluster=2)."""
        short = [
            "Top 10 best wireless earbuds under 50 dollars for running in 2026 reviewed",
            "Top 10 best wireless earbuds under 50 dollars for gym workouts in 2026 reviewed",
            "Top 10 best wireless earbuds under 50 dollars for commuting in 2026 reviewed",
        ]
        docs = [(f"s{i}", t) for i, t in enumerate(short)]
        # old behaviour misses it
        old = crosstrack.analyze_documents(docs, shingle_k=4, min_cluster_size=3)
        self.assertEqual(len(old.clusters), 0)
        # adaptive defaults catch it
        new = crosstrack.analyze_documents(docs)
        self.assertTrue(new.clusters, "short SEO template should cluster adaptively")
        self.assertGreaterEqual(new.clusters[0]["size"], 3)

    def test_adaptive_k_picks_smaller_for_short_docs(self):
        short = [("a", "best cheap vpn deals reviewed")]
        long = [("a", " ".join(["sentence number %d about durability" % i for i in range(40)]))]
        self.assertEqual(crosstrack._adaptive_shingle_k(short, None), 2)
        self.assertEqual(crosstrack._adaptive_shingle_k(long, None), 4)
        # explicit request always wins
        self.assertEqual(crosstrack._adaptive_shingle_k(short, 4), 4)

    def test_load_documents_json_strings(self, ):
        import json, tempfile, os
        fd, path = tempfile.mkstemp(suffix=".json")
        os.close(fd)
        Path(path).write_text(json.dumps(["a doc", {"id": "x", "text": "another"}]))
        docs = crosstrack.load_documents(path)
        os.unlink(path)
        self.assertEqual(len(docs), 2)
        self.assertEqual(docs[1][0], "x")


class TestOttLoader(unittest.TestCase):
    def test_ott_if_present(self):
        from reviewradar import corpora
        root = corpora.find_ott_root("data/raw")
        if root is None:
            self.skipTest("Ott corpus not downloaded (run data/download.sh)")
        reviews, labels = corpora.load_ott("data/raw")
        self.assertEqual(len(reviews), 1600)
        self.assertEqual(sum(labels.values()), 2)  # 2 deceptive pseudo-cohorts (pos+neg)
        # template must stay quiet on independent fakes
        from reviewradar import ott
        res = ott.run("data/raw")
        for pid, d in res["template_by_class"].items():
            self.assertLess(d["clustered_fraction"], 0.1,
                            f"{pid} should not look like a coordinated campaign")


if __name__ == "__main__":
    unittest.main()
