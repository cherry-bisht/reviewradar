"""Ingest: dataset/CSV/extension-JSON -> normalised ``Review`` objects.

Three inputs, one normalised shape:

* **JSON / dataset** — a list of review dicts (the offline path for the demo and
  the bake-off).
* **CSV** — for analysts running over an exported review table.
* **Extension payload** — ``{"product_id": ..., "reviews": [...]}`` posted by the
  browser content script.

Timestamps are accepted as ISO-8601 strings (with or without ``Z``), ``YYYY-MM-DD``,
or epoch seconds/milliseconds. Ratings are coerced to float; ``verified_purchase``
accepts bool / "yes"/"no" / 1/0 / None.
"""

from __future__ import annotations

import csv as _csv
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

from .models import Review

_TRUE = {"true", "t", "yes", "y", "1", "verified", "verified purchase"}
_FALSE = {"false", "f", "no", "n", "0", "unverified", ""}


def _parse_bool(v: Any) -> bool | None:
    if v is None:
        return None
    if isinstance(v, bool):
        return v
    if isinstance(v, (int, float)):
        return bool(v)
    s = str(v).strip().lower()
    if s in _TRUE:
        return True
    if s in _FALSE:
        return None if s == "" else False
    return None


def _parse_ts(v: Any) -> datetime:
    """Best-effort timestamp parser. Always returns a tz-aware UTC datetime."""
    if v is None or v == "":
        # Unknown timestamps go to the epoch; burst analysis simply won't fire.
        return datetime.fromtimestamp(0, tz=timezone.utc)
    if isinstance(v, datetime):
        return v if v.tzinfo else v.replace(tzinfo=timezone.utc)
    if isinstance(v, (int, float)):
        ts = float(v)
        if ts > 1e12:  # milliseconds
            ts /= 1000.0
        return datetime.fromtimestamp(ts, tz=timezone.utc)
    s = str(v).strip()
    # Pure epoch in a string.
    if s.isdigit() or (s.replace(".", "", 1).isdigit() and s.count(".") <= 1):
        ts = float(s)
        if ts > 1e12:
            ts /= 1000.0
        return datetime.fromtimestamp(ts, tz=timezone.utc)
    iso = s.replace("Z", "+00:00")
    try:
        dt = datetime.fromisoformat(iso)
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except ValueError:
        pass
    for fmt in ("%Y-%m-%d", "%Y/%m/%d", "%m/%d/%Y", "%d-%m-%Y", "%Y-%m-%d %H:%M:%S"):
        try:
            return datetime.strptime(s, fmt).replace(tzinfo=timezone.utc)
        except ValueError:
            continue
    return datetime.fromtimestamp(0, tz=timezone.utc)


def _parse_rating(v: Any) -> float:
    try:
        r = float(v)
    except (TypeError, ValueError):
        return 0.0
    return max(0.0, min(5.0, r))


def _alias(d: dict, *names: str, default: Any = None) -> Any:
    for n in names:
        if n in d and d[n] not in (None, ""):
            return d[n]
    return default


def _to_int(v: Any) -> int | None:
    if v is None or v == "":
        return None
    try:
        return int(float(v))
    except (TypeError, ValueError):
        return None


def review_from_dict(d: dict) -> Review:
    """Map a loosely-shaped dict (any of the accepted schemas) to a Review."""
    return Review(
        product_id=str(_alias(d, "product_id", "product", "asin", "item_id", "prod_id", default="?")),
        reviewer_id=str(_alias(d, "reviewer_id", "reviewer", "user_id", "user", "author", "author_id", default="?")),
        rating=_parse_rating(_alias(d, "rating", "stars", "score", "star_rating", default=0)),
        timestamp=_parse_ts(_alias(d, "timestamp", "date", "time", "created_at", "review_date")),
        text=str(_alias(d, "text", "review", "body", "content", "comment", "review_text", default="")),
        verified_purchase=_parse_bool(_alias(d, "verified_purchase", "verified", "verified_buyer")),
        account_age_days=_to_int(_alias(d, "account_age_days", "account_age")),
        reviewer_total_reviews=_to_int(_alias(d, "reviewer_total_reviews", "total_reviews", "review_count")),
        raw=d,
    )


def load_json(path: str | Path) -> list[Review]:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    return load_records(data)


def load_records(data: Any) -> list[Review]:
    """Accept a list of reviews, or an extension/grouped payload, or {'reviews':[...]}."""
    if isinstance(data, dict):
        if "reviews" in data:
            records = data["reviews"]
            top_pid = data.get("product_id")
            out = []
            for r in records:
                if top_pid and not _alias(r, "product_id", "product", "asin"):
                    r = {**r, "product_id": top_pid}
                out.append(review_from_dict(r))
            return out
        # A mapping product_id -> [reviews]
        out = []
        for pid, revs in data.items():
            for r in revs:
                r = {**r, "product_id": r.get("product_id", pid)}
                out.append(review_from_dict(r))
        return out
    if isinstance(data, list):
        return [review_from_dict(r) for r in data]
    raise ValueError(f"Unrecognised review payload of type {type(data).__name__}")


def load_csv(path: str | Path) -> list[Review]:
    with open(path, newline="", encoding="utf-8") as fh:
        reader = _csv.DictReader(fh)
        return [review_from_dict(row) for row in reader]


def load(path: str | Path) -> list[Review]:
    """Dispatch on file extension."""
    p = Path(path)
    if p.suffix.lower() == ".csv":
        return load_csv(p)
    return load_json(p)


def group_by_product(reviews: Iterable[Review]) -> dict[str, list[Review]]:
    out: dict[str, list[Review]] = {}
    for r in reviews:
        out.setdefault(r.product_id, []).append(r)
    for revs in out.values():
        revs.sort(key=lambda r: r.epoch)
    return out
