"""Source-agnostic finding model. A Subject is whatever is being admitted —
a package, a model, anything — described generically enough that the report
layer never needs to know which."""

from __future__ import annotations

from dataclasses import dataclass, field

LEVELS = ("OK", "WARN", "BLOCK")


@dataclass(frozen=True)
class Subject:
    source: str                 # "pypi" | "npm" | "go" | (future) "hf"
    name: str                   # "requests" | "org/model"
    detail: str = ""            # version spec / revision, for display
    locator: str = ""           # file path or URI, for SARIF locations
    line: int = 0               # 1-based line in locator (0 == unknown)

    def label(self) -> str:
        return f"{self.source}:{self.name} {self.detail}".strip()


@dataclass
class Finding:
    subject: Subject
    level: str = "OK"
    reasons: list[str] = field(default_factory=list)
    meta: dict = field(default_factory=dict)   # structured extras for JSON

    def escalate(self, level: str, reason: str) -> None:
        if LEVELS.index(level) > LEVELS.index(self.level):
            self.level = level
        self.reasons.append(reason)


def exit_code(findings: list[Finding]) -> int:
    """0 if clean, 1 if any BLOCK. WARN alone does not fail (use --strict)."""
    return 1 if any(f.level == "BLOCK" for f in findings) else 0
