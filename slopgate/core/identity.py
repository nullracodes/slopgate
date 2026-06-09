"""Name-distance / typosquat detection — the genuinely shared primitive.

Corpus-agnostic: callers pass their own popular-name set. The package gate
passes a package-name corpus; a future model-hub gate passes a model-repo
corpus. The detection logic (normalized collision + bounded edit distance) is
identical regardless of what is being impersonated.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class SimilarityHit:
    target: str          # the popular name it resembles
    distance: int        # edit distance (0 == normalized collision)
    kind: str            # "collision" | "edit"


def damerau_levenshtein(a: str, b: str, cap: int = 3) -> int:
    """Optimal string alignment distance with an early cap."""
    if a == b:
        return 0
    la, lb = len(a), len(b)
    if abs(la - lb) > cap:
        return cap + 1
    prev2: list[int] = []
    prev = list(range(lb + 1))
    for i in range(1, la + 1):
        cur = [i] + [0] * lb
        row_min = cur[0]
        for j in range(1, lb + 1):
            cost = 0 if a[i - 1] == b[j - 1] else 1
            cur[j] = min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + cost)
            if (i > 1 and j > 1 and a[i - 1] == b[j - 2]
                    and a[i - 2] == b[j - 1]):
                cur[j] = min(cur[j], prev2[j - 2] + 1)
            row_min = min(row_min, cur[j])
        if row_min > cap:
            return cap + 1
        prev2, prev = prev, cur
    return prev[lb]


def _normalize(name: str, tail_separator: str | None) -> str:
    n = name.lower()
    if tail_separator:
        n = n.split(tail_separator)[-1]
    for sep in ("-", "_", ".", "/"):
        n = n.replace(sep, "")
    return n


def _comparable(name: str, tail_separator: str | None) -> str:
    if tail_separator:
        return name.lower().split(tail_separator)[-1]
    return name.lower()


def _threshold(name: str) -> int:
    n = len(name)
    if n <= 4:
        return 0   # too short to tell a typo from a distinct name
    if n <= 7:
        return 1
    return 2


def nearest(name: str, corpus: set[str], *,
            tail_separator: str | None = None) -> SimilarityHit | None:
    """Closest popular-name match, or None. `tail_separator` (e.g. '/') compares
    only the trailing path element — used for Go modules and model repos."""
    if not corpus:
        return None
    lname = name.lower()
    if lname in {c.lower() for c in corpus}:
        return None  # it IS a popular name; never flag

    norm = _normalize(name, tail_separator)
    cand = _comparable(name, tail_separator)

    best: SimilarityHit | None = None
    for target in corpus:
        if _normalize(target, tail_separator) == norm:
            return SimilarityHit(target, 0, "collision")
        tcmp = _comparable(target, tail_separator)
        thr = min(_threshold(cand), _threshold(tcmp))
        if thr == 0:
            continue
        d = damerau_levenshtein(cand, tcmp, cap=thr)
        if d <= thr and (best is None or d < best.distance):
            best = SimilarityHit(target, d, "edit")
    return best
