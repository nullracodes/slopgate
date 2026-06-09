"""Parse Python / npm / Go manifests into a normalized list of dependencies.

Supported:
  pypi : requirements*.txt (with -r/-c includes and --hash detection),
         pyproject.toml ([project] PEP 621 and [tool.poetry])
  npm  : package.json; lockfile presence marks names as hash-pinnable
  go   : go.mod; go.sum presence -> hashed

Parsing is content+kind based (parse_text), not filename based, so the same
parsers work on text pulled from a git base ref without writing temp files.

By design this does NOT touch PHP (composer.json) or Java (pom.xml). Out of
scope, on purpose.
"""

from __future__ import annotations

import json
import re
import tomllib
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Dep:
    ecosystem: str          # "pypi" | "npm" | "go"
    name: str
    version_spec: str
    pinned: bool
    hashed: bool
    source_file: str
    indirect: bool = False
    line: int = 0           # 1-based line in source_file (0 == unknown)

    def key(self) -> str:
        return f"{self.ecosystem}:{self.name.lower()}"


# ---- kind detection ------------------------------------------------------

def manifest_kind(filename: str) -> str | None:
    if filename == "pyproject.toml":
        return "pyproject"
    if filename.startswith("requirements") and filename.endswith(".txt"):
        return "requirements"
    if filename == "package.json":
        return "package_json"
    if filename == "go.mod":
        return "go_mod"
    return None


# ---- PyPI: requirements.txt ----------------------------------------------

_REQ_LINE = re.compile(
    r"^\s*(?P<name>[A-Za-z0-9._-]+)\s*(?P<extras>\[[^\]]*\])?\s*(?P<spec>[^;#]*)"
)
_INCLUDE = re.compile(r"^\s*(?:-r|-c|--requirement|--constraint)\s+(?P<path>\S+)")


def _logical_lines(text: str):
    """Yield (start_line_no, joined_text) folding backslash continuations."""
    buf, start = [], 0
    for i, raw in enumerate(text.splitlines(), start=1):
        if not buf:
            start = i
        if raw.rstrip().endswith("\\"):
            buf.append(raw.rstrip()[:-1])
            continue
        buf.append(raw)
        yield start, " ".join(buf)
        buf = []
    if buf:
        yield start, " ".join(buf)


def _parse_requirements_text(text: str, source_file: str, parent: Path | None,
                             follow_includes: bool, _seen: set | None = None
                             ) -> list[Dep]:
    _seen = _seen if _seen is not None else set()
    deps: list[Dep] = []
    for lineno, logical in _logical_lines(text):
        stripped = logical.strip()
        if not stripped or stripped.startswith("#"):
            continue
        inc = _INCLUDE.match(stripped)
        if inc:
            if follow_includes and parent is not None:
                target = (parent / inc.group("path")).resolve()
                if target.exists() and str(target) not in _seen:
                    _seen.add(str(target))
                    deps.extend(_parse_requirements_text(
                        target.read_text(encoding="utf-8", errors="replace"),
                        str(target), target.parent, True, _seen))
            continue
        if stripped.startswith("-") or "://" in stripped:
            continue  # other flags, VCS/URL installs
        hashed = "--hash=" in stripped or "--hash " in stripped
        core = re.split(r"\s--", stripped)[0]  # drop trailing options
        m = _REQ_LINE.match(core)
        if not m:
            continue
        spec = (m.group("spec") or "").strip()
        deps.append(Dep("pypi", m.group("name"), spec,
                        pinned="==" in spec and "*" not in spec,
                        hashed=hashed, source_file=source_file, line=lineno))
    return deps


# ---- PyPI: pyproject.toml ------------------------------------------------

def _parse_pyproject_text(text: str, source_file: str) -> list[Dep]:
    data = tomllib.loads(text)
    deps: list[Dep] = []

    def add(entry: str):
        m = _REQ_LINE.match(entry)
        if m:
            spec = (m.group("spec") or "").strip()
            deps.append(Dep("pypi", m.group("name"), spec,
                            pinned="==" in spec, hashed=False,
                            source_file=source_file))

    project = data.get("project", {})
    for entry in project.get("dependencies", []) or []:
        add(entry)
    for group in (project.get("optional-dependencies", {}) or {}).values():
        for entry in group:
            add(entry)
    poetry = data.get("tool", {}).get("poetry", {})
    for table in ("dependencies", "dev-dependencies"):
        for name, spec in (poetry.get(table, {}) or {}).items():
            if name.lower() == "python":
                continue
            spec_str = spec if isinstance(spec, str) else json.dumps(spec)
            deps.append(Dep("pypi", name, spec_str,
                            pinned=isinstance(spec, str) and spec.startswith("=="),
                            hashed=False, source_file=source_file))
    return deps


# ---- npm: package.json ---------------------------------------------------

_EXACT_SEMVER = re.compile(r"^\d+\.\d+\.\d+(?:[-+].*)?$")


def _line_of(text: str, name: str) -> int:
    needle = f'"{name}"'
    for i, raw in enumerate(text.splitlines(), start=1):
        if needle in raw:
            return i
    return 0


def _parse_package_json_text(text: str, source_file: str,
                             parent: Path | None) -> list[Dep]:
    data = json.loads(text)
    lock_present = bool(parent) and any(
        (parent / f).exists() for f in
        ("package-lock.json", "npm-shrinkwrap.json", "yarn.lock", "pnpm-lock.yaml"))
    deps: list[Dep] = []
    for field_name in ("dependencies", "devDependencies",
                       "optionalDependencies", "peerDependencies"):
        for name, spec in (data.get(field_name, {}) or {}).items():
            spec = spec if isinstance(spec, str) else ""
            deps.append(Dep("npm", name, spec,
                            pinned=bool(_EXACT_SEMVER.match(spec)),
                            hashed=lock_present, source_file=source_file,
                            line=_line_of(text, name)))
    return deps


# ---- Go: go.mod ----------------------------------------------------------

_GO_REQUIRE = re.compile(
    r"^\s*(?P<mod>[^\s]+)\s+(?P<ver>v[^\s]+)(?P<indirect>\s*//\s*indirect)?\s*$"
)


def _parse_go_mod_text(text: str, source_file: str,
                       parent: Path | None) -> list[Dep]:
    gosum_present = bool(parent) and (parent / "go.sum").exists()
    deps: list[Dep] = []
    in_block = False
    for lineno, raw in enumerate(text.splitlines(), start=1):
        line = raw.strip()
        if line.startswith("require ("):
            in_block = True
            continue
        if in_block and line == ")":
            in_block = False
            continue
        target = line
        if line.startswith("require ") and "(" not in line:
            target = line[len("require "):].strip()
        elif not in_block:
            continue
        m = _GO_REQUIRE.match(target)
        if m:
            deps.append(Dep("go", m.group("mod"), m.group("ver"),
                            pinned=True, hashed=gosum_present,
                            source_file=source_file,
                            indirect=bool(m.group("indirect")), line=lineno))
    return deps


# ---- dispatch ------------------------------------------------------------

def parse_text(kind: str, text: str, source_file: str,
               parent: Path | None = None,
               follow_includes: bool = False) -> list[Dep]:
    if kind == "pyproject":
        return _parse_pyproject_text(text, source_file)
    if kind == "requirements":
        return _parse_requirements_text(text, source_file, parent,
                                        follow_includes)
    if kind == "package_json":
        return _parse_package_json_text(text, source_file, parent)
    if kind == "go_mod":
        return _parse_go_mod_text(text, source_file, parent)
    return []


def parse_file(path: Path) -> list[Dep]:
    kind = manifest_kind(path.name)
    if not kind:
        return []
    text = path.read_text(encoding="utf-8", errors="replace")
    return parse_text(kind, text, str(path), path.parent, follow_includes=True)


# ---- discovery -----------------------------------------------------------

def discover(paths: list[Path]) -> list[Path]:
    found: list[Path] = []
    patterns = ["requirements*.txt", "pyproject.toml", "package.json", "go.mod"]
    for p in paths:
        if p.is_dir():
            for pat in patterns:
                found.extend(
                    q for q in p.rglob(pat)
                    if "node_modules" not in q.parts and ".venv" not in q.parts)
        elif p.is_file():
            found.append(p)
    return sorted({f for f in found}, key=str)


def parse_all(paths: list[Path]) -> list[Dep]:
    out: list[Dep] = []
    for f in discover(paths):
        try:
            out.extend(parse_file(f))
        except Exception as e:
            print(f"warning: failed to parse {f}: {e}")
    seen: set[str] = set()
    deduped: list[Dep] = []
    for d in out:
        if d.key() not in seen:
            seen.add(d.key())
            deduped.append(d)
    return deduped
