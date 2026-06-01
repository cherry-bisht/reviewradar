"""Tests for corroboration-above-floor (triage dynamic range).

A product tripping multiple ground-truth signals must score strictly higher than one
tripping a single signal at the same floor — while a clean/viral product is never
pushed over the bar (corroboration only ever raises an already-floored product).
"""

import unittest

from reviewradar import ingest, gendata
from reviewradar.score import scan


class TestCorroboration(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        recs, cls.labels = gendata.generate(seed=7)
        cls.scores = {p.product_id: p for p in scan(ingest.load_records(recs))}

    def _fired(self, p):
        return [k for k in ("template", "burst", "ring", "account")
                if p.signals[k].score >= 0.30]

    def test_multi_signal_outranks_single_signal(self):
        # full campaigns trip 3-4 signals; sparse rings trip ~2
        full = [p for pid, p in self.scores.items()
                if pid.startswith("coord-product") and len(self._fired(p)) >= 3]
        sparse = [p for pid, p in self.scores.items()
                  if pid.startswith("sparsering-product")]
        self.assertTrue(full and sparse)
        self.assertGreater(min(p.suspicion for p in full),
                           max(p.suspicion for p in sparse),
                           "more corroborating signals must score strictly higher")

    def test_dynamic_range_not_collapsed(self):
        flagged = [p.suspicion for p in self.scores.values() if p.suspicion >= 0.30]
        self.assertGreater(max(flagged) - min(flagged), 0.2,
                           "corroboration should spread flagged scores, not flatten them")

    def test_corroboration_never_flags_viral_clean(self):
        p = self.scores["viral-clean-product"]
        self.assertLess(p.suspicion, 0.30)
        self.assertFalse(p.floored)

    def test_floored_products_carry_corroboration_note(self):
        full = [p for pid, p in self.scores.items()
                if pid.startswith("coord-product") and len(self._fired(p)) >= 3]
        self.assertTrue(any("corroborating" in (p.floor_reason or "") for p in full))


if __name__ == "__main__":
    unittest.main()
