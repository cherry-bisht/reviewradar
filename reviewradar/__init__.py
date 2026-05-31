"""ReviewRadar — a population-level slop detector for marketplace reviews.

The unit of analysis is the *cohort* (all reviews of a product, and the reviewer
population), never the single review. ReviewRadar reports a calibrated suspicion
score with the contributing evidence — it never emits a per-review "guilty" verdict.

The package runs with **zero third-party dependencies** (pure stdlib MinHash/LSH,
bipartite ring graph, robust burst statistics, and an HTTP server). If the
"production" libraries named in the README (``datasketch``, ``networkx``,
``fastapi``) are installed, they are used automatically — see the per-module
``_HAVE_*`` flags.
"""

from .models import Review, ProductScore, SignalScore

__version__ = "0.1.0"

__all__ = ["Review", "ProductScore", "SignalScore", "__version__"]
