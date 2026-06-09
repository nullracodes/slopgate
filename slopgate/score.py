"""Package-gate decision logic — the threat model for the PACKAGE supply chain.

This is deliberately NOT in core. The decision logic (which signals mean
block/warn/ok) is source-specific: a package's signals are existence + age +
maturity + name-distance; a model's signals are format policy + pickle scan +
trust_remote_code + publisher. Sharing a generic "decide" step between them
would be the premature abstraction we're avoiding. What IS shared is the Finding
model this produces (slopgate.core.finding).

The defaults below are starting points, not gospel — tuned for low false
positives. Read every threshold and set it to your own risk tolerance.
"""

from __future__ import annotations

from dataclasses import dataclass

from .core.finding import Finding, Subject
from .manifests import Dep
from .registry import RegistryInfo
from .similarity import SimilarityHit


@dataclass(frozen=True)
class Config:
    fresh_days: int = 14          # slopsquat-registration window
    young_days: int = 90          # worth a warning, not a block
    immature_versions: int = 2    # below this == immature
    flag_unpinned: bool = True
    strict: bool = False          # warnings become blocks


def _subject(dep: Dep) -> Subject:
    return Subject(source=dep.ecosystem, name=dep.name,
                   detail=dep.version_spec, locator=dep.source_file,
                   line=dep.line)


def evaluate(dep: Dep, reg: RegistryInfo, sim: SimilarityHit | None,
             cfg: Config) -> Finding:
    f = Finding(subject=_subject(dep))
    f.meta = {
        "age_days": reg.age_days,
        "exists": reg.exists,
        "resembles": sim.target if sim else None,
    }

    if reg.error:
        f.escalate("WARN", f"registry lookup inconclusive: {reg.error}")
        return f

    # 1) Nonexistent: hallucination not-yet-squatted, or a typo.
    if not reg.exists:
        if sim is not None:
            f.escalate("BLOCK",
                       f"name does not exist on the registry and closely "
                       f"resembles '{sim.target}' ({sim.kind}, distance "
                       f"{sim.distance}) — typo/slopsquat signature")
        else:
            f.escalate("BLOCK",
                       "name does not exist on the registry — likely a "
                       "hallucinated dependency")
        return f

    age = reg.age_days
    fresh = age is not None and age <= cfg.fresh_days
    young = age is not None and age <= cfg.young_days

    # 2) The bullseye: fresh registration that looks like a popular package.
    if fresh and sim is not None:
        f.escalate("BLOCK",
                   f"registered {age}d ago and resembles popular package "
                   f"'{sim.target}' ({sim.kind}, distance {sim.distance}) — "
                   f"high-confidence slopsquat")
    elif sim is not None:
        f.escalate("WARN",
                   f"name resembles popular package '{sim.target}' "
                   f"({sim.kind}, distance {sim.distance})")

    # 3) Fresh + no source repo + single version: throwaway publish.
    if fresh and not reg.repo_url and reg.version_count <= 1:
        f.escalate("BLOCK",
                   f"registered {age}d ago with no source repo and a single "
                   f"published version — throwaway-package signature")
    elif fresh:
        f.escalate("WARN", f"registered only {age}d ago")
    elif young and reg.version_count < cfg.immature_versions:
        f.escalate("WARN",
                   f"young package ({age}d) with few published versions "
                   f"({reg.version_count})")

    # 4) Pinning hygiene — contributory, never the sole reason to block.
    if cfg.flag_unpinned and not dep.pinned and not dep.hashed:
        if f.level != "OK":
            f.reasons.append("also unpinned (no exact version / lockfile hash)")
        elif young:
            f.escalate("WARN", "unpinned and recently published")

    if cfg.strict and f.level == "WARN":
        f.level = "BLOCK"
        f.reasons.append("(strict mode: warnings fail the build)")

    return f
