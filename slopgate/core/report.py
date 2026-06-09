"""Output renderers over the generic Finding model: table (humans / CI logs),
JSON, and SARIF (GitHub code scanning). Source-agnostic — works for the package
gate, the model gate, or anything else built on this core."""

from __future__ import annotations

import json
from .finding import Finding

_GLYPH = {"BLOCK": "✗ BLOCK", "WARN": "! WARN", "OK": "✓ ok"}


def render_table(findings: list[Finding], show_ok: bool = False,
                 tool: str = "slopgate") -> str:
    rows = [f for f in findings if show_ok or f.level != "OK"]
    if not rows:
        return f"{tool}: no risky subjects found.\n"
    rows.sort(key=lambda f: {"BLOCK": 0, "WARN": 1, "OK": 2}[f.level])
    out = ["", f"{tool} findings", "=" * 60]
    for f in rows:
        out.append(f"{_GLYPH[f.level]:<9} {f.subject.label()}")
        for r in f.reasons:
            out.append(f"            - {r}")
    n_block = sum(f.level == "BLOCK" for f in rows)
    n_warn = sum(f.level == "WARN" for f in rows)
    out += ["-" * 60, f"{n_block} blocking, {n_warn} warning(s).", ""]
    return "\n".join(out)


def to_json(findings: list[Finding]) -> str:
    payload = []
    for f in findings:
        payload.append({
            "source": f.subject.source,
            "name": f.subject.name,
            "detail": f.subject.detail,
            "level": f.level,
            "reasons": f.reasons,
            "locator": f.subject.locator,
            **f.meta,
        })
    return json.dumps({"findings": payload}, indent=2)


_SARIF_LEVEL = {"BLOCK": "error", "WARN": "warning", "OK": "note"}


def to_sarif(findings: list[Finding], tool: str = "slopgate",
             rule_id: str = "slopgate/suspicious-dependency",
             rule_desc: str = "Subject matches a slopsquat / "
                              "hallucinated-package signature",
             info_uri: str = "https://github.com/nullracodes/slopgate") -> str:
    results = []
    for f in findings:
        if f.level == "OK":
            continue
        physical: dict = {"artifactLocation": {"uri": f.subject.locator}}
        if f.subject.line > 0:
            physical["region"] = {"startLine": f.subject.line}
        results.append({
            "ruleId": rule_id,
            "level": _SARIF_LEVEL[f.level],
            "message": {"text": f"{f.subject.label()} — "
                                + "; ".join(f.reasons)},
            "locations": [{"physicalLocation": physical}],
        })
    sarif = {
        "$schema": "https://json.schemastore.org/sarif-2.1.0.json",
        "version": "2.1.0",
        "runs": [{
            "tool": {"driver": {
                "name": tool,
                "informationUri": info_uri,
                "rules": [{
                    "id": rule_id,
                    "shortDescription": {"text": rule_desc},
                }],
            }},
            "results": results,
        }],
    }
    return json.dumps(sarif, indent=2)
