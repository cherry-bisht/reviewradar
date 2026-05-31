"""The five cohort-level signals.

Each module exposes a single ``analyze(reviews, **cfg) -> SignalScore`` entry point
(plus richer helpers used by the report). Signals are computed over *all* reviews of
a product (1, 2, 4, 5) or over the whole reviewer population (3, the ring).
"""
