"""slopgate CLI.

Examples:
  slopgate scan .                         # scan all manifests under cwd
  slopgate scan requirements.txt          # one file
  slopgate scan . --added-only --base-ref origin/main   # only new deps in a PR
  slopgate scan . --strict --format sarif --output slopgate.sarif
  slopgate scan . --offline               # similarity only, no registry calls
"""

from __future__ import annotations

import argparse
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import __version__
from .manifests import Dep, discover, manifest_kind, parse_all, parse_text
from .registry import RegistryInfo, lookup
from .report import exit_code, render_table, to_json, to_sarif
from .score import Config, evaluate
from .similarity import nearest_popular


def _git_show(ref: str, path: str) -> str | None:
    """Return a manifest's contents at a git ref, or None if absent there.
    Resolves the path relative to the repo root so it works regardless of cwd
    or whether `path` is absolute."""
    p = Path(path).resolve()
    try:
        root = subprocess.run(
            ["git", "-C", str(p.parent), "rev-parse", "--show-toplevel"],
            capture_output=True, text=True, check=True).stdout.strip()
        rel = p.relative_to(root).as_posix()
        out = subprocess.run(
            ["git", "-C", root, "show", f"{ref}:{rel}"],
            capture_output=True, text=True, check=True)
        return out.stdout
    except Exception:
        return None  # file didn't exist at base ref / not a repo


def _added_keys(paths: list[Path], base_ref: str) -> set[str]:
    """Dependency keys present at HEAD but not at base_ref."""
    manifests = discover(paths)
    base_keys: set[str] = set()
    for m in manifests:
        content = _git_show(base_ref, str(m))
        if content is None:
            continue  # file didn't exist at base -> all its deps are "added"
        kind = manifest_kind(m.name)
        if not kind:
            continue
        # Parse the base content directly (no temp file): parsing is keyed on
        # manifest KIND, not on a filename, so this works regardless of path.
        for d in parse_text(kind, content, str(m), m.parent):
            base_keys.add(f"{d.ecosystem}:{d.name.lower()}")
    head_deps = parse_all(paths)
    return {d.key() for d in head_deps} - base_keys


def _resolve(dep: Dep, offline: bool) -> RegistryInfo:
    if offline:
        return RegistryInfo(True, None, None, 99, "offline", error=None)
    return lookup(dep.ecosystem, dep.name)


def run_scan(args: argparse.Namespace) -> int:
    paths = [Path(p) for p in args.paths]
    deps = parse_all(paths)

    if args.no_indirect:
        deps = [d for d in deps if not d.indirect]

    if args.added_only:
        if not args.base_ref:
            print("error: --added-only requires --base-ref", file=sys.stderr)
            return 2
        added = _added_keys(paths, args.base_ref)
        deps = [d for d in deps if d.key() in added]

    ignore = {x.strip().lower() for x in (args.ignore or [])}
    deps = [d for d in deps if d.name.lower() not in ignore]

    if not deps:
        print("slopgate: nothing to scan (no matching new dependencies).")
        return 0

    cfg = Config(strict=args.strict)

    # Resolve registry metadata concurrently (I/O bound).
    with ThreadPoolExecutor(max_workers=args.concurrency) as ex:
        regs = list(ex.map(lambda d: _resolve(d, args.offline), deps))

    findings = []
    for dep, reg in zip(deps, regs):
        sim = nearest_popular(dep.ecosystem, dep.name)
        findings.append(evaluate(dep, reg, sim, cfg))

    if args.format == "json":
        out = to_json(findings)
    elif args.format == "sarif":
        out = to_sarif(findings)
    else:
        out = render_table(findings, show_ok=args.verbose)

    if args.output:
        Path(args.output).write_text(out, encoding="utf-8")
        # still print a human summary to the log
        print(render_table(findings))
    else:
        print(out)

    return exit_code(findings)


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="slopgate",
        description="CI gate against slopsquatting and hallucinated "
                    "dependencies (Python / npm / Go).")
    p.add_argument("--version", action="version",
                   version=f"slopgate {__version__}")
    sub = p.add_subparsers(dest="command", required=True)

    s = sub.add_parser("scan", help="scan manifests for risky dependencies")
    s.add_argument("paths", nargs="*", default=["."],
                   help="files or directories to scan (default: .)")
    s.add_argument("--added-only", action="store_true",
                   help="only evaluate deps added since --base-ref")
    s.add_argument("--base-ref", default=None,
                   help="git ref to diff against (e.g. origin/main)")
    s.add_argument("--strict", action="store_true",
                   help="fail the build on warnings too")
    s.add_argument("--offline", action="store_true",
                   help="skip registry calls; run name-similarity only")
    s.add_argument("--no-indirect", action="store_true",
                   help="skip Go indirect dependencies")
    s.add_argument("--ignore", nargs="*", default=[],
                   help="package names to skip (e.g. internal packages)")
    s.add_argument("--format", choices=["table", "json", "sarif"],
                   default="table")
    s.add_argument("--output", default=None, help="write report to a file")
    s.add_argument("--concurrency", type=int, default=16)
    s.add_argument("--verbose", action="store_true",
                   help="show OK rows too")
    s.set_defaults(func=run_scan)
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
