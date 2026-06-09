"""Unit tests. Run: python -m unittest discover -s tests  (no deps needed).

These mock the registry so the scoring logic is tested deterministically and
offline. A separate live smoke test (smoke.py) hits real registries.
"""

import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
import tempfile

from slopgate.manifests import parse_file, Dep
from slopgate.similarity import nearest_popular, damerau_levenshtein
from slopgate.score import Config, evaluate
from slopgate.registry import RegistryInfo


def reg(exists=True, age_days=400, versions=10, repo="https://x", error=None):
    first = (datetime.now(timezone.utc) - timedelta(days=age_days)
             if age_days is not None else None)
    return RegistryInfo(exists, first, first, versions, repo, error)


class TestSimilarity(unittest.TestCase):
    def test_edit_distance(self):
        self.assertEqual(damerau_levenshtein("requests", "requests"), 0)
        self.assertEqual(damerau_levenshtein("requests", "reqeusts"), 1)  # swap
        self.assertEqual(damerau_levenshtein("requests", "request"), 1)

    def test_normalized_collision(self):
        hit = nearest_popular("pypi", "python-dateutils")  # extra s
        self.assertIsNotNone(hit)

    def test_popular_not_flagged(self):
        self.assertIsNone(nearest_popular("pypi", "requests"))
        self.assertIsNone(nearest_popular("npm", "react"))

    def test_typo_flagged(self):
        hit = nearest_popular("npm", "lodahs")  # transposed lodash
        self.assertIsNotNone(hit)
        self.assertEqual(hit.target, "lodash")

    def test_unrelated_not_flagged(self):
        self.assertIsNone(nearest_popular("pypi", "my-internal-thing-xyz"))


class TestScoring(unittest.TestCase):
    cfg = Config()

    def _f(self, name, eco="pypi", **rkw):
        dep = Dep(eco, name, "==1.0.0", True, False, "requirements.txt")
        r = reg(**rkw)
        sim = nearest_popular(eco, name)
        return evaluate(dep, r, sim, self.cfg)

    def test_established_ok(self):
        self.assertEqual(self._f("django", age_days=4000).level, "OK")

    def test_nonexistent_blocks(self):
        self.assertEqual(self._f("totally-made-up-pkg-zzz",
                                 exists=False, age_days=None,
                                 versions=0, repo=None).level, "BLOCK")

    def test_fresh_lookalike_blocks(self):
        # name resembles 'requests', registered 3 days ago
        f = self._f("reqeusts", age_days=3, versions=1, repo=None)
        self.assertEqual(f.level, "BLOCK")

    def test_fresh_alone_warns(self):
        f = self._f("brand-new-internal-lib", age_days=3, versions=3,
                    repo="https://x")
        self.assertEqual(f.level, "WARN")

    def test_lookalike_old_warns(self):
        # resembles requests but is years old -> warn, not block
        f = self._f("reqeusts", age_days=2000, versions=20)
        self.assertEqual(f.level, "WARN")

    def test_strict_promotes(self):
        cfg = Config(strict=True)
        dep = Dep("pypi", "brand-new-thing", "==1.0", True, False, "r.txt")
        f = evaluate(dep, reg(age_days=3, versions=3), None, cfg)
        self.assertEqual(f.level, "BLOCK")

    def test_registry_error_warns_not_blocks(self):
        dep = Dep("pypi", "whatever", "==1.0", True, False, "r.txt")
        f = evaluate(dep, reg(error="timeout"), None, self.cfg)
        self.assertEqual(f.level, "WARN")


class TestManifests(unittest.TestCase):
    def test_requirements(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "requirements.txt"
            p.write_text("requests==2.31.0\nflask>=2.0\n# comment\n-e .\n")
            deps = parse_file(p)
            names = {x.name for x in deps}
            self.assertIn("requests", names)
            self.assertIn("flask", names)
            req = next(x for x in deps if x.name == "requests")
            self.assertTrue(req.pinned)

    def test_package_json(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "package.json"
            p.write_text('{"dependencies": {"react": "18.2.0", '
                         '"axios": "^1.0.0"}}')
            deps = parse_file(p)
            react = next(x for x in deps if x.name == "react")
            axios = next(x for x in deps if x.name == "axios")
            self.assertTrue(react.pinned)      # exact semver
            self.assertFalse(axios.pinned)     # caret range

    def test_go_mod(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "go.mod"
            p.write_text("module example.com/m\n\ngo 1.22\n\nrequire (\n"
                         "\tgithub.com/gin-gonic/gin v1.9.1\n"
                         "\tgithub.com/x/y v0.1.0 // indirect\n)\n")
            deps = parse_file(p)
            self.assertEqual(len(deps), 2)
            indirect = next(x for x in deps if x.name == "github.com/x/y")
            self.assertTrue(indirect.indirect)


class TestAddedOnly(unittest.TestCase):
    """Regression test for the --added-only launch-blocker: base parsing must
    work so only newly-added deps are evaluated."""

    def _git(self, d, *args):
        import subprocess
        subprocess.run(["git", "-C", str(d), *args], check=True,
                       capture_output=True)

    def test_only_new_deps_are_added(self):
        import subprocess
        from slopgate.cli import _added_keys
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            self._git(d, "init", "-q")
            self._git(d, "config", "user.email", "t@example.com")
            self._git(d, "config", "user.name", "t")
            (d / "requirements.txt").write_text("requests==2.31.0\nflask==3.0\n")
            self._git(d, "add", "-A")
            self._git(d, "commit", "-qm", "base")
            base = subprocess.run(["git", "-C", str(d), "rev-parse", "HEAD"],
                                  capture_output=True, text=True).stdout.strip()
            # add one new dep
            (d / "requirements.txt").write_text(
                "requests==2.31.0\nflask==3.0\nnumpy==1.26.0\n")
            added = _added_keys([d], base)
            self.assertEqual(added, {"pypi:numpy"})  # NOT all three

    def test_base_content_parses_regardless_of_filename(self):
        # the original bug: parsing keyed on a temp filename returned nothing
        from slopgate.manifests import parse_text, manifest_kind
        kind = manifest_kind("requirements.txt")
        deps = parse_text(kind, "requests==2.31.0\nflask==3.0\n",
                          "/anything/at/all", None)
        self.assertEqual({d.name for d in deps}, {"requests", "flask"})


class TestRequirementsExtras(unittest.TestCase):
    def test_hash_marks_hashed(self):
        from slopgate.manifests import parse_text, manifest_kind
        txt = ("requests==2.31.0 --hash=sha256:abc \\\n"
               "    --hash=sha256:def\n")
        deps = parse_text(manifest_kind("requirements.txt"), txt, "r.txt", None)
        self.assertEqual(len(deps), 1)
        self.assertTrue(deps[0].hashed)
        self.assertEqual(deps[0].name, "requests")

    def test_follows_includes(self):
        from slopgate.manifests import parse_file
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            (d / "base.txt").write_text("django==5.0.1\n")
            (d / "requirements.txt").write_text("-r base.txt\nrequests==2.31\n")
            names = {x.name for x in parse_file(d / "requirements.txt")}
            self.assertEqual(names, {"django", "requests"})

    def test_line_numbers(self):
        from slopgate.manifests import parse_file
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            (d / "requirements.txt").write_text("# c\nrequests==2.31.0\nflask==3.0\n")
            deps = {x.name: x.line for x in parse_file(d / "requirements.txt")}
            self.assertEqual(deps["requests"], 2)
            self.assertEqual(deps["flask"], 3)


class TestRegistryHygiene(unittest.TestCase):
    def test_go_module_grammar_rejects_injection(self):
        from slopgate.registry import go_meta
        bad = go_meta("github.com/x/y?evil=1")  # query char
        self.assertFalse(bad.exists)
        self.assertIsNotNone(bad.error)

    def test_npm_scope_encoding(self):
        from urllib.parse import quote
        self.assertEqual(quote("@types/node", safe="@"), "@types%2Fnode")


class TestSarifRegion(unittest.TestCase):
    def test_region_present_when_line_known(self):
        import json
        from slopgate.core.finding import Finding, Subject
        from slopgate.core.report import to_sarif
        f = Finding(subject=Subject("pypi", "reqeusts", "==1.0",
                                    "requirements.txt", line=4), level="BLOCK",
                    reasons=["nope"])
        sarif = json.loads(to_sarif([f]))
        loc = sarif["runs"][0]["results"][0]["locations"][0]["physicalLocation"]
        self.assertEqual(loc["region"]["startLine"], 4)


if __name__ == "__main__":
    unittest.main()
