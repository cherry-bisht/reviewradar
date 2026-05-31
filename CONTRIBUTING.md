# Contributing to ReviewRadar

Thanks for helping make review-fraud detection more honest. The guiding principle:
**we detect coordination, not "AI-ness", and we decide at the cohort level, never
per review.** Contributions that push toward per-review "guilty/innocent" verdicts
will be sent back — that's the failure mode the whole project is built to avoid.

## Dev setup

```bash
git clone <repo> && cd reviewradar
python3 -m venv .venv && . .venv/bin/activate
pip install -e ".[all,dev]"      # or skip — the core runs on pure stdlib
pytest -q                        # run the tests
python -m reviewradar demo       # smoke test end-to-end
```

The engine has **no required dependencies**. Every optional library
(`datasketch`, `networkx`, `fastapi`, `scikit-learn`) must have a pure-stdlib
fallback so `python -m reviewradar demo` works in a bare environment. If you add a
dependency, add the fallback in the same PR.

## Where things live

| Area | File |
|------|------|
| Data model / ingest | `reviewradar/models.py`, `reviewradar/ingest.py` |
| Signal 1 template | `reviewradar/features/template.py` |
| Signal 2 burst | `reviewradar/features/burst.py` |
| Signal 3 ring | `reviewradar/features/ring.py` |
| Signal 4 account | `reviewradar/features/account.py` |
| Signal 5 prose | `reviewradar/features/prose.py` |
| Scoring + floor | `reviewradar/score.py` |
| Bake-off | `reviewradar/bakeoff.py` |
| Reports | `reviewradar/report.py` |
| API + extension | `reviewradar/api.py`, `reviewradar/extension/` |

## Adding a signal

1. Create `reviewradar/features/<name>.py` exposing
   `analyze(reviews, ...) -> SignalScore`.
2. Wire it into `Scanner.score_product` with a weight (weights should sum to ~1.0).
3. Decide its role in `_coordination_floor` — only verifiable *structural* signals
   (ring, template) should floor a score. Behavioral/statistical/stylistic signals
   corroborate; they must not floor on their own (a viral product trips burst only
   and must stay under the bar).
4. Add a test in `tests/` that builds a tiny labeled cohort and asserts the signal
   fires on the planted case and stays quiet on the clean one.
5. Document its blind spots in `docs/WHERE_IT_FAILS.md`.

## Tests & style

- Tests use stdlib `unittest` (run with `pytest` or `python -m unittest`).
- Keep functions pure and deterministic — no wall-clock, seed all randomness.
- Match the surrounding style: type hints, short docstrings stating *why*.

## Adding a real-marketplace adapter

DOM scrapers belong in `extension/content.js` as a `fromX()` function returning
`[{review, node}]`. Keep selectors defensive and never block the page.
