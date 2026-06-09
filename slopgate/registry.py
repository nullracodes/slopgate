"""Registry lookups. Stdlib only (urllib), small timeouts, in-process cache.

Returns existence + age + maturity signals. Download counts are intentionally
NOT used in v0.1: the public download endpoints (pypistats, api.npmjs.org) are
separate hosts with their own rate limits, and age + maturity already carry the
slopsquat signal. Wiring downloads in is a documented future knob.
"""

from __future__ import annotations

import json
import re
import urllib.error
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timezone
from functools import lru_cache
from urllib.parse import quote

USER_AGENT = "slopgate/0.1 (+https://github.com/nullracodes/slopgate)"
TIMEOUT = 8.0

# A Go module path is a slash-separated set of segments of letters, digits, and
# a limited punctuation set. We keep slashes (they are URL path structure) but
# refuse anything outside this grammar rather than blindly interpolating it.
_GO_MODULE_OK = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._~/+-]*$")


@dataclass(frozen=True)
class RegistryInfo:
    exists: bool
    first_release: datetime | None      # earliest publish time (UTC)
    latest_release: datetime | None
    version_count: int
    repo_url: str | None
    error: str | None = None

    @property
    def age_days(self) -> float | None:
        if self.first_release is None:
            return None
        return (datetime.now(timezone.utc) - self.first_release).days


def _get_json(url: str) -> tuple[dict | None, int]:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
            return json.loads(resp.read().decode("utf-8")), resp.status
    except urllib.error.HTTPError as e:
        return None, e.code
    except Exception:
        return None, -1


def _parse_iso(s: str) -> datetime | None:
    if not s:
        return None
    try:
        dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


@lru_cache(maxsize=4096)
def pypi_meta(name: str) -> RegistryInfo:
    data, status = _get_json(
        f"https://pypi.org/pypi/{quote(name, safe='')}/json")
    if status == 404:
        return RegistryInfo(False, None, None, 0, None)
    if data is None:
        return RegistryInfo(False, None, None, 0, None,
                            error=f"pypi lookup failed (status {status})")
    times: list[datetime] = []
    for files in (data.get("releases") or {}).values():
        for f in files:
            dt = _parse_iso(f.get("upload_time_iso_8601", ""))
            if dt:
                times.append(dt)
    info = data.get("info", {}) or {}
    urls = info.get("project_urls") or {}
    repo = (urls.get("Source") or urls.get("Repository")
            or urls.get("Homepage") or info.get("home_page") or None)
    return RegistryInfo(
        exists=True,
        first_release=min(times) if times else None,
        latest_release=max(times) if times else None,
        version_count=len(data.get("releases") or {}),
        repo_url=repo,
    )


@lru_cache(maxsize=4096)
def npm_meta(name: str) -> RegistryInfo:
    # Keep a leading @ (scope marker) literal; encode the scope slash and
    # anything else. quote(..., safe="@") -> @scope%2Fpkg
    enc = quote(name, safe="@")
    data, status = _get_json(f"https://registry.npmjs.org/{enc}")
    if status == 404:
        return RegistryInfo(False, None, None, 0, None)
    if data is None:
        return RegistryInfo(False, None, None, 0, None,
                            error=f"npm lookup failed (status {status})")
    time_obj = data.get("time", {}) or {}
    first = _parse_iso(time_obj.get("created", ""))
    latest = _parse_iso(time_obj.get("modified", ""))
    repo = None
    rep = data.get("repository")
    if isinstance(rep, dict):
        repo = rep.get("url")
    elif isinstance(rep, str):
        repo = rep
    return RegistryInfo(
        exists=True,
        first_release=first,
        latest_release=latest,
        version_count=len(data.get("versions") or {}),
        repo_url=repo,
    )


@lru_cache(maxsize=4096)
def go_meta(module: str) -> RegistryInfo:
    if not _GO_MODULE_OK.match(module):
        return RegistryInfo(False, None, None, 0, None,
                            error="module path contains unexpected characters")
    # Go proxy requires lowercase escaping of capitals (!a). Handle the common
    # all-lowercase case directly; escape uppercase per the GOPROXY spec.
    escaped = "".join(f"!{c.lower()}" if c.isupper() else c for c in module)
    versions, status = _get_text(f"https://proxy.golang.org/{escaped}/@v/list")
    if status == 404 or versions is None:
        return RegistryInfo(False, None, None, 0, None,
                            error=None if status == 404
                            else f"go proxy failed (status {status})")
    vlist = [v for v in versions.splitlines() if v.strip()]
    first = latest = None
    if vlist:
        info_first, _ = _get_json(
            f"https://proxy.golang.org/{escaped}/@v/{vlist[0]}.info")
        info_last, _ = _get_json(
            f"https://proxy.golang.org/{escaped}/@v/{vlist[-1]}.info")
        if info_first:
            first = _parse_iso(info_first.get("Time", ""))
        if info_last:
            latest = _parse_iso(info_last.get("Time", ""))
    host = module.split("/")[0]
    repo = f"https://{module}" if host.count(".") else None
    return RegistryInfo(True, first, latest, len(vlist), repo)


def _get_text(url: str) -> tuple[str | None, int]:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
            return resp.read().decode("utf-8"), resp.status
    except urllib.error.HTTPError as e:
        return None, e.code
    except Exception:
        return None, -1


def lookup(ecosystem: str, name: str) -> RegistryInfo:
    if ecosystem == "pypi":
        return pypi_meta(name)
    if ecosystem == "npm":
        return npm_meta(name)
    if ecosystem == "go":
        return go_meta(name)
    return RegistryInfo(False, None, None, 0, None, error="unknown ecosystem")
