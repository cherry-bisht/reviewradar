"""Cross-page aggregation store — lets the ring signal fire from the extension.

The honest limitation of the single-page extension is that the **ring** signal is
cross-product: one product page can't reveal a reviewer ring. This store closes that
gap without a heavy backend. As the user browses product pages, the content script
posts each page's reviews to ``POST /aggregate``; the store accumulates them across
pages (deduping by ``(product_id, reviewer_id, timestamp)``) and re-runs the FULL
engine — including ring detection — over everything seen so far.

So the more pages you visit in a session, the more cross-product structure the ring
detector has to work with. It is a process-local, in-memory store by default (no
database, no PII leaving the machine); pass a path to persist it as JSONL.

This is intentionally small — a *sketch* of the aggregation backend, not a product —
but it is real, tested code, and the API exposes it.
"""

from __future__ import annotations

import json
import threading
from pathlib import Path

from . import ingest
from .score import scan as scan_reviews


class AggregateStore:
    def __init__(self, persist_path: str | Path | None = None):
        self._records: dict[tuple, dict] = {}
        self._lock = threading.Lock()
        self._persist = Path(persist_path) if persist_path else None
        if self._persist and self._persist.exists():
            for line in self._persist.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    self._add_one(json.loads(line))

    @staticmethod
    def _key(rec: dict) -> tuple:
        return (str(rec.get("product_id")), str(rec.get("reviewer_id")),
                str(rec.get("timestamp", "")), (rec.get("text") or "")[:40])

    def _add_one(self, rec: dict) -> bool:
        k = self._key(rec)
        if k in self._records:
            return False
        self._records[k] = rec
        return True

    def add(self, data) -> dict:
        """Ingest an extension payload (``{product_id, reviews:[...]}`` or a list).
        Returns a summary of the store after the add."""
        reviews = ingest.load_records(data)
        added = 0
        with self._lock:
            for r in reviews:
                rec = r.to_dict()
                if self._add_one(rec):
                    added += 1
                    if self._persist:
                        with open(self._persist, "a", encoding="utf-8") as fh:
                            fh.write(json.dumps(rec) + "\n")
        return {"added": added, **self.summary()}

    def all_records(self) -> list[dict]:
        with self._lock:
            return list(self._records.values())

    def summary(self) -> dict:
        recs = self.all_records()
        return {
            "total_reviews": len(recs),
            "products": len({r["product_id"] for r in recs}),
            "reviewers": len({r["reviewer_id"] for r in recs}),
        }

    def scan(self) -> list[dict]:
        """Re-run the FULL engine (ring included) over everything accumulated."""
        recs = self.all_records()
        if not recs:
            return []
        reviews = ingest.load_records(recs)
        return [p.to_dict() for p in scan_reviews(reviews)]

    def clear(self) -> None:
        with self._lock:
            self._records.clear()
        if self._persist and self._persist.exists():
            self._persist.unlink()
