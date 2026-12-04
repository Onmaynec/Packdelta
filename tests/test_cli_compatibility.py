import json
import tempfile
import unittest
from pathlib import Path

from test_release_06 import ROOT, invoke, make_zip

FIXTURES = ROOT / "tests" / "fixtures"


class CLICompatibilityTests(unittest.TestCase):
    def report(self, *args, code=0):
        status, out, err = invoke(*args, "--format", "json")
        self.assertEqual(status, code, err)
        return json.loads(out)

    def test_published_manifest_v07(self):
        manifest = FIXTURES / "manifest-v0.7.0.json"
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "a.bin").write_bytes(b"first")
            (root / "b.bin").write_bytes(b"second")
            report = self.report("verify-manifest", root, manifest)
            self.assertTrue(report["passed"])
            same = self.report("manifest-diff", manifest, manifest, "--fail-on-change")
            self.assertEqual(same["counts"]["unchanged"], 2)
            (root / "a.bin").write_bytes(b"FIRST")
            self.assertFalse(self.report("verify-manifest", root, manifest, code=1)["passed"])

    def test_published_policy_v021_and_inventory(self):
        policy = FIXTURES / "policy-v0.2.1.json"
        inventory = FIXTURES / "inspect-v0.2.1.json"
        report = self.report("validate-policy", policy)
        self.assertTrue(report["baseline_required"])
        self.assertEqual(report["artifact_format"], "any")
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            artifact = make_zip(root / "legacy.zip", {"README.md": b"hello\n", "LICENSE": b"MIT", "src/main.py": b"x = 1\n"})
            checked = self.report("check", artifact, "--baseline", inventory, "--policy", policy)
            self.assertTrue(checked["passed"])
            bad = make_zip(root / "bad.zip", {"README.md": b"hello\n", "test/output.map": b"x"})
            checked = self.report("check", bad, "--baseline", inventory, "--policy", policy, code=1)
            self.assertFalse(checked["passed"])

    def test_published_diff_v06(self):
        expected = json.loads((FIXTURES / "diff-v0.6.0.json").read_text(encoding="utf-8"))
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            old = make_zip(root / "old.zip", {"a.txt": b"old", "src/logo": b"image", "keep": b"same"})
            new = make_zip(root / "new.zip", {"a.txt": b"new", "assets/logo": b"image", "keep": b"same", "extra": b"same"})
            actual = self.report("diff", old, new, "--fail-on-change", code=1)
            self.assertEqual(actual, expected)
