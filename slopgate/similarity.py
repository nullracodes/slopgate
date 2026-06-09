"""Package-gate binding over the shared name-distance engine.

The detection logic lives in slopgate.core.identity (shared). This module just
binds it to the package-name corpus and the per-ecosystem comparison rules.
"""

from __future__ import annotations

from .core.identity import SimilarityHit, damerau_levenshtein, nearest
from .corpus import corpus_for

__all__ = ["SimilarityHit", "damerau_levenshtein", "nearest_popular"]


def nearest_popular(ecosystem: str, name: str) -> SimilarityHit | None:
    # Go module paths are compared on their trailing path element.
    sep = "/" if ecosystem == "go" else None
    return nearest(name, corpus_for(ecosystem), tail_separator=sep)
