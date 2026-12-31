"""Dependency security floor for the third-party pins.

requests < 2.33.0 carries CVE-2024-35195, CVE-2024-47081 and
CVE-2026-25645 (weekly audit, 13 Dec 2026). The pin in the repo-root
requirements.txt must never regress below the first release that
clears all three.
"""
import os
import re
import unittest

REPO_ROOT = os.path.dirname(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def _pinned_requests_version():
    path = os.path.join(REPO_ROOT, "requirements.txt")
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if line.startswith("#") or not line:
                continue
            match = re.match(r"requests\s*==\s*([0-9][0-9A-Za-z.!+*-]*)", line)
            if match:
                return match.group(1)
    return None


class TestRequestsSecurityFloor(unittest.TestCase):
    def test_requests_pin_clears_known_cves(self):
        version = _pinned_requests_version()
        self.assertIsNotNone(version, "requests must stay exactly pinned")
        parts = tuple(int(p) for p in version.split(".")[:3])
        self.assertGreaterEqual(
            parts, (2, 33, 0),
            "requests %s is vulnerable to CVE-2024-35195, "
            "CVE-2024-47081 and CVE-2026-25645; pin >= 2.33.0" % version)


def _pinned_version(name):
    path = os.path.join(REPO_ROOT, "requirements.txt")
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if line.startswith("#") or not line:
                continue
            match = re.match(
                re.escape(name) + r"\s*==\s*([0-9][0-9A-Za-z.!+*-]*)",
                line)
            if match:
                return match.group(1)
    return None


class TestOracleNativeDependencyPins(unittest.TestCase):
    """Hosted CI parity, 30 Dec 2026 (PR 1235); scientific stack
    pins moved together 31 Dec 2026 (combined replacement for
    Dependabot PRs 1285, 1288 and 1289).

    The imported Oracle tree imports numpy and scipy unguarded at
    module level, so a clean hosted runner without exact pins can
    drift from the live VM. Removing or loosening any of the three
    scientific stack pins reopens the hosted parity failure.
    """

    def test_numpy_and_scipy_stay_exactly_pinned(self):
        expected = {"numpy": "2.6.0", "pandas": "3.1.2",
                    "scipy": "1.18.1"}
        for name, version in expected.items():
            self.assertEqual(
                _pinned_version(name), version,
                "%s must stay exactly pinned at %s in "
                "requirements.txt" % (name, version))


if __name__ == "__main__":
    unittest.main()
