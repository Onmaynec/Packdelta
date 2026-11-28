import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from zipfile import ZipFile

from packdelta.cli import main
from packdelta.policy import Policy, extension
from packdelta.model import PackError


class Release04Tests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def zip(self, name, files):
        path = self.root / name
        with ZipFile(path, "w") as archive:
            for member, content in files.items():
                archive.writestr(member, content)
        return path

    def npm(self, filename, **fields):
        manifest = {"name": "@example/app", "version": "1.0.0", **fields}
        return self.zip(filename, {"package/package.json": json.dumps(manifest)})

    def wheel(self, filename, version="1.0", requirements=(), tags=("py3-none-any",), python=">=3.10"):
        metadata = f"Metadata-Version: 2.4\nName: Example\nVersion: {version}\nRequires-Python: {python}\n"
        metadata += "".join(f"Requires-Dist: {item}\n" for item in requirements)
        wheel = "Wheel-Version: 1.0\nRoot-Is-Purelib: true\n" + "".join(f"Tag: {tag}\n" for tag in tags)
        root = f"example-{version}.dist-info/"
        return self.zip(filename, {root + "METADATA": metadata + "\n", root + "WHEEL": wheel + "\n"})

    def policy(self, data):
        path = self.root / "policy.json"
        path.write_text(json.dumps(data), encoding="utf-8")
        return path

    def invoke(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = main([str(arg) for arg in args])
        return code, out.getvalue(), err.getvalue()

    def report(self, *args, code=0):
        actual, out, err = self.invoke(*args, "--format", "json")
        self.assertEqual(actual, code, err)
        return json.loads(out)

    def test_npm_dependency_sections_and_fields(self):
        old = self.npm("old.zip", dependencies={"a": "1", "b": "^2"}, devDependencies={"a": "2"},
                       peerDependencies={"c": "3"}, engines={"node": ">=18"}, license="MIT")
        new = self.npm("new.zip", version="2.0.0", dependencies={"a": "2", "d": "4"},
                       devDependencies={"a": "2"}, optionalDependencies={"c": "3"},
                       engines={"node": ">=20"}, license="Apache-2.0")
        data = self.report("metadata-diff", old, new, "--fail-on-change", code=1)
        changes = {(row["section"], row["name"]): row for row in data["changes"]}
        self.assertEqual(changes["dependencies", "a"]["status"], "modified")
        self.assertEqual(changes["dependencies", "a"]["before"], "1")
        self.assertEqual(changes["dependencies", "b"]["status"], "removed")
        self.assertEqual(changes["dependencies", "d"]["status"], "added")
        self.assertEqual(changes["peerDependencies", "c"]["status"], "removed")
        self.assertEqual(changes["optionalDependencies", "c"]["status"], "added")
        self.assertEqual(changes["engines", "node"]["after"], ">=20")
        self.assertEqual(changes["fields", "version"]["after"], "2.0.0")
        self.assertNotIn(("devDependencies", "a"), changes)
        self.assertEqual(data["counts"], {"added": 2, "removed": 2, "modified": 4})
        self.assertEqual(data["before"]["artifact"]["file_count"], 1)

    def test_wheel_requirements_and_markers(self):
        old = self.wheel("old.whl", requirements=("Some_Pkg>=1; python_version < '3.12'",
                                                   "Some_Pkg>=2; python_version >= '3.12'", "old>=1"),
                         tags=("py3-none-any", "py310-none-any"))
        new = self.wheel("new.whl", version="2.0", requirements=("some-pkg>=3; python_version >= '3.12'",
                                                                 "Some_Pkg>=1; python_version < '3.12'", "new @ https://example.invalid/p.whl"),
                         tags=("py310-none-any", "py3-none-any"), python=">=3.11")
        report = self.report("metadata-diff", old, new)
        changes = {(row["section"], row["name"]): row for row in report["changes"]}
        self.assertEqual(changes["requires_dist", "some-pkg"]["status"], "modified")
        self.assertEqual(len(changes["requires_dist", "some-pkg"]["before"]), 2)
        self.assertEqual(changes["requires_dist", "old"]["status"], "removed")
        self.assertEqual(changes["requires_dist", "new"]["status"], "added")
        self.assertNotIn(("fields", "tags"), changes)
        self.assertEqual(changes["fields", "requires_python"]["after"], ">=3.11")
        self.assertEqual(changes["fields", "version"]["after"], "2.0")

    def test_metadata_order_is_not_change(self):
        old = self.wheel("old.whl", requirements=("a>=1", "b>=2", "a<5"), tags=("py3-none-any", "py310-none-any"))
        new = self.wheel("new.whl", requirements=("a<5", "b>=2", "a>=1"), tags=("py310-none-any", "py3-none-any"))
        report = self.report("metadata-diff", old, new, "--fail-on-change")
        self.assertEqual(report["changes"], [])
        self.assertEqual(report["counts"], {"added": 0, "removed": 0, "modified": 0})

    def test_metadata_errors_and_formats(self):
        npm = self.npm("old.zip", dependencies={"a": "<script>"})
        wheel = self.wheel("new.whl")
        bad = self.wheel("bad.whl", requirements=(">=3",))
        self.assertEqual(self.invoke("metadata-diff", npm, wheel)[0], 2)
        self.assertEqual(self.invoke("metadata-diff", wheel, bad)[0], 2)
        new = self.npm("new.zip", dependencies={"a": "<other>", "b": "2"})
        for fmt in ("text", "markdown", "html"):
            code, out, error = self.invoke("metadata-diff", npm, new, "--format", fmt, "--limit", 1)
            self.assertEqual(code, 0, error)
            self.assertIn("dependencies", out)
            if fmt in ("markdown", "html"):
                self.assertNotIn("<script>", out)
                self.assertIn("&lt;script&gt;", out)

    def test_path_budgets_and_numeric_diagnostics(self):
        old = self.zip("old.zip", {"assets/a.js": b"12345", "assets/keep.js": b"123", "README": b"x"})
        new = self.zip("new.zip", {"assets/a.js": b"123456789", "assets/keep.js": b"123", "README": b"x"})
        policy = self.policy({"max_expanded_bytes": 10, "max_growth_bytes": 2, "max_file_bytes": 8,
                              "path_budgets": [{"pattern": "assets/**", "max_expanded_bytes": 10, "max_growth_bytes": 2},
                                               {"pattern": "**/*.js", "max_expanded_bytes": 12},
                                               {"pattern": "absent/**", "max_expanded_bytes": 0, "max_growth_bytes": 0}]})
        report = self.report("check", new, "--baseline", old, "--policy", policy, code=1)
        findings = {finding["rule"]: finding for finding in report["findings"]}
        self.assertFalse(report["passed"])
        expected = {"max_expanded_bytes": (13, 10, 3), "max_growth_bytes": (4, 2, 2),
                    "max_file_bytes": (9, 8, 1), "path_max_expanded_bytes": (12, 10, 2),
                    "path_max_growth_bytes": (4, 2, 2)}
        self.assertEqual(set(findings), set(expected))
        for rule, (actual, limit, excess) in expected.items():
            finding = findings[rule]
            self.assertEqual((finding["actual"], finding["limit"], finding["excess"], finding["unit"]),
                             (actual, limit, excess, "bytes"))
        self.assertEqual(findings["path_max_growth_bytes"]["baseline"], 8)
        self.assertEqual(findings["path_max_growth_bytes"]["pattern"], "assets/**")
        self.assertEqual(findings["max_growth_bytes"]["baseline"], 9)
        self.assertEqual(findings["max_file_bytes"]["path"], "assets/a.js")
        self.assertEqual(report["finding_counts"], dict.fromkeys(expected, 1))

    def test_extensions_and_snapshot_baseline(self):
        old = self.zip("old.zip", {"old.TXT": b"1", "old.tar.gz": b"1"})
        new = self.zip("new.zip", {"new.txt": b"1", "new.GZ": b"1", "a.BIN": b"1", "z.bin": b"1",
                                   "README": b"1", ".hidden": b"1"})
        policy = self.policy({"deny_new_extensions": True})
        snapshot = self.root / "old.json"
        snapshot.write_text(json.dumps(self.report("inspect", old)), encoding="utf-8")
        for baseline in (old, snapshot):
            data = self.report("check", new, "--baseline", baseline, "--policy", policy, code=1)
            extensions = {f["extension"]: f for f in data["findings"]}
            self.assertEqual(set(extensions), {"", ".bin"})
            self.assertEqual(extensions[".bin"]["actual"], 2)
            self.assertEqual(extensions[".bin"]["path"], "a.BIN")
            self.assertEqual(extensions[".bin"]["unit"], "files")
            self.assertEqual(extensions[""]["actual"], 2)
        self.assertEqual(extension("/path/.hidden"), "")
        self.assertEqual(extension("/path/.hidden.TXT"), ".txt")
        self.assertEqual(extension("file."), "")

    def test_directory_and_baseline_required(self):
        old, new = self.root / "old", self.root / "new"
        old.mkdir()
        new.mkdir()
        (old / "file.txt").write_bytes(b"123")
        (new / "file.txt").write_bytes(b"1")
        for data in ({"deny_new_extensions": True}, {"path_budgets": [{"pattern": "**", "max_growth_bytes": 0}]}):
            policy = self.policy(data)
            self.assertEqual(self.invoke("check", new, "--policy", policy)[0], 2)
            self.assertTrue(self.report("check", new, "--policy", policy, "--baseline", old)["passed"])
        policy = self.policy({"path_budgets": [{"pattern": "**", "max_expanded_bytes": 1}]})
        self.assertTrue(self.report("check", new, "--policy", policy)["passed"])

    def test_path_budgets_with_snapshot_and_stripped_roots(self):
        old = self.zip("old.zip", {"v1/assets/a.js": b"123"})
        new = self.zip("new.zip", {"v2/assets/a.js": b"12345"})
        snapshot = self.root / "old.json"
        snapshot.write_text(json.dumps(self.report("inspect", old, "--strip-components", 1)), encoding="utf-8")
        policy = self.policy({"max_archive_bytes": 1,
                              "path_budgets": [{"pattern": "assets/**", "max_growth_bytes": 1}]})
        data = self.report("check", new, "--strip-components", 1, "--baseline", snapshot, "--policy", policy, code=1)
        findings = {f["rule"]: f for f in data["findings"]}
        self.assertEqual(findings["max_archive_bytes"]["actual"], new.stat().st_size)
        self.assertEqual(findings["path_max_growth_bytes"]["baseline"], 3)
        self.assertEqual(findings["path_max_growth_bytes"]["actual"], 2)
        self.assertEqual(findings["path_max_growth_bytes"]["excess"], 1)

    def test_new_policy_validation(self):
        invalid = [
            {"path_budgets": {}}, {"path_budgets": [1]}, {"path_budgets": [{"pattern": "**"}]},
            {"path_budgets": [{"max_growth_bytes": 10}]}, {"path_budgets": [{"pattern": "../bad", "max_growth_bytes": 0}]},
            {"path_budgets": [{"pattern": "**", "max_expanded_bytes": True}]},
            {"path_budgets": [{"pattern": "**", "max_expanded_bytes": -1}]},
            {"path_budgets": [{"pattern": "**", "max_growth_bytes": None}]},
            {"path_budgets": [{"pattern": "**", "max_growth_bytes": 1, "unknown": 1}]},
            {"path_budgets": [{"pattern": "**", "max_growth_bytes": 1}, {"pattern": "**", "max_expanded_bytes": 2}]},
            {"deny_new_extensions": 1}, {"path_budgets": [{"pattern": str(i), "max_growth_bytes": 1} for i in range(101)]},
        ]
        for data in invalid:
            with self.subTest(data=data), self.assertRaises(PackError):
                Policy.load(self.policy(data))

    def test_check_markdown_summary_when_truncated(self):
        artifact = self.zip("new.zip", {"a.txt": b"1234", "b.txt": b"1234", "private.key": b"k"})
        policy = self.policy({"max_file_bytes": 2, "require": ["LICENSE"]})
        code, out, err = self.invoke("check", artifact, "--policy", policy, "--format", "markdown", "--limit", 1)
        self.assertEqual(code, 1, err)
        self.assertIn("4 policy findings", out)
        self.assertIn("Finding", out)
        self.assertIn("max&#95;file&#95;bytes: 2", out)
        self.assertIn("sensitive&#95;path: 1", out)
        self.assertIn("Showing 1 of 4 entries", out)
        data = self.report("check", artifact, "--policy", policy, "--limit", 1, code=1)
        self.assertEqual(len(data["findings"]), 4)


if __name__ == "__main__":
    unittest.main()
