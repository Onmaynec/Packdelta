import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from zipfile import ZipFile, ZipInfo

from packdelta.cli import main

ROOT = Path(__file__).resolve().parents[1]


def make_zip(path, files):
    with ZipFile(path, "w") as archive:
        for name, content in sorted(files.items()):
            info = ZipInfo(name, (2026, 1, 1, 0, 0, 0))
            info.create_system = 3
            mode = 0o100644
            if isinstance(content, tuple):
                content, mode = content
            info.external_attr = mode << 16
            archive.writestr(info, content)
    return path


def invoke(*args):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = main([str(arg) for arg in args])
    return code, out.getvalue(), err.getvalue()


class Release06Tests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)

    def zip(self, name, files):
        return make_zip(self.root / name, files)

    def report(self, *args, code=0):
        actual, out, err = invoke(*args, "--format", "json")
        self.assertEqual(actual, code, err)
        return json.loads(out)

    def policy(self, **data):
        path = self.root / "policy.json"
        path.write_text(json.dumps(data), encoding="utf-8")
        return path

    def test_renames_are_opt_in_and_sorted(self):
        before = self.zip("before.zip", {"z": b"x", "src/a": b"y", "changed": b"before", "same": b"z"})
        after = self.zip("after.zip", {"b": b"x", "src/c": b"y", "changed": b"after", "same": b"z"})
        old = self.report("diff", before, after)
        self.assertEqual(old["counts"], {"added": 2, "removed": 2, "modified": 1, "mode": 0})
        result = self.report("diff", before, after, "--detect-renames", "--fail-on-change", code=1)
        self.assertEqual(result["counts"], {"added": 0, "removed": 0, "modified": 1, "mode": 0, "renamed": 2})
        self.assertEqual([c["path"] for c in result["changes"]], ["b", "changed", "src/c"])
        moved = result["changes"][0]
        self.assertEqual((moved["before"]["path"], moved["after"]["path"], moved["delta_bytes"]), ("z", "b", 0))
        self.assertEqual(result["delta_bytes"], old["delta_bytes"])
        for fmt in ("text", "markdown", "html"):
            code, out, err = invoke("diff", before, after, "--detect-renames", "--format", fmt)
            self.assertEqual(code, 0, err)
            self.assertIn("z → b", out)
            self.assertIn("2 renamed", out)

    def test_ambiguous_content_and_no_size_only_matches(self):
        before = self.zip("before.zip", {"a": b"x", "b": b"x", "c": b"y", "d": b"z", "e": b"w", "f": b""})
        after = self.zip("after.zip", {"g": b"x", "h": b"y", "i": b"y", "j": b"z", "k": b"q", "l": b""})
        result = self.report("diff", before, after, "--detect-renames")
        self.assertEqual(result["counts"]["renamed"], 2)
        self.assertEqual(result["counts"]["removed"], 4)
        self.assertEqual(result["counts"]["added"], 4)
        self.assertEqual([(c["before"]["path"], c["path"]) for c in result["changes"] if c["status"] == "renamed"],
                         [("d", "j"), ("f", "l")])

    def test_filters_and_saved_inventories(self):
        before = self.zip("before.zip", {"src/a": b"data", "outside": b"data"})
        after = self.zip("after.zip", {"src/b": b"data", "other": b"data"})
        saved = self.root / "before.json"
        saved.write_text(json.dumps(self.report("inspect", before)), encoding="utf-8")
        result = self.report("diff", saved, after, "--detect-renames", "--include", "src/**")
        self.assertEqual(result["counts"]["renamed"], 1)
        self.assertEqual(result["selection"]["full"]["before"]["file_count"], 2)
        result = self.report("diff", saved, after, "--detect-renames", "--include", "src/a")
        self.assertEqual(result["counts"]["removed"], 1)
        self.assertEqual(result["counts"]["renamed"], 0)

    def test_mode_changes_and_summary(self):
        before = self.zip("before.zip", {"a": b"same", "b": b"b"})
        after = self.zip("after.zip", {"c": (b"same", 0o100755), "b": (b"b", 0o100755)})
        result = self.report("diff", before, after, "--detect-renames")
        self.assertEqual(result["counts"]["mode"], 1)
        self.assertEqual(result["counts"]["renamed"], 1)
        self.assertFalse(result["changes"][1]["before"]["executable"])
        self.assertTrue(result["changes"][1]["after"]["executable"])
        brief = self.report("diff", before, after, "--detect-renames", "--summary-only", "--fail-on-change", code=1)
        self.assertEqual(brief["counts"], result["counts"])
        self.assertNotIn("changes", brief)
        no_change = self.report("diff", before, before, "--detect-renames", "--fail-on-change")
        self.assertEqual(no_change["counts"]["renamed"], 0)

    def test_cross_group_and_same_group_renames(self):
        before = self.zip("old.zip", {"a/x": b"123", "a/keep": b"k", "b/z": b"12", "root": b"root"})
        after = self.zip("new.zip", {"b/x": b"123", "a/keep": b"k", "b/y": b"12", "c/root": b"root"})
        grouped = self.report("diff", before, after, "--detect-renames", "--group-by", "1")
        groups = {group["path"]: group for group in grouped["groups"]}
        self.assertEqual(grouped["counts"]["renamed"], 3)
        self.assertEqual(groups["a"]["counts"]["renamed_out"], 1)
        self.assertEqual(groups["a"]["before_bytes"], 4)
        self.assertEqual(groups["a"]["after_bytes"], 1)
        self.assertEqual(groups["b"]["counts"]["renamed"], 2)
        self.assertEqual(groups["b"]["counts"]["renamed_out"], 0)
        self.assertEqual(groups["."]["delta_bytes"], -4)
        self.assertEqual(sum(g["delta_bytes"] for g in groups.values()), 0)
        self.assertEqual(sum(g["counts"]["renamed"] for g in groups.values()), 3)

    def test_duplicate_budgets_and_diagnostics(self):
        archive = self.zip("app.zip", {"a": b"abc", "b": b"abc", "c": b"abc", "d": b"", "e": b""})
        duplicate = self.report("duplicates", archive)
        self.assertEqual(duplicate["duplicate_files"], 3)
        self.assertEqual(duplicate["redundant_bytes"], 6)
        equal = self.policy(max_duplicate_files=3, max_redundant_bytes=6)
        self.assertTrue(self.report("check", archive, "--policy", equal)["passed"])
        strict = self.policy(max_duplicate_files=2, max_redundant_bytes=1)
        failed = self.report("check", archive, "--policy", strict, code=1)
        self.assertEqual(failed["finding_counts"], {"max_duplicate_files": 1, "max_redundant_bytes": 1})
        found = {f["rule"]: (f["actual"], f["limit"], f["excess"], f["unit"]) for f in failed["findings"]}
        self.assertEqual(found, {"max_duplicate_files": (3, 2, 1, "files"), "max_redundant_bytes": (6, 1, 5, "bytes")})
        empty = self.zip("empty-files.zip", {"a": b"", "b": b""})
        self.assertTrue(self.report("check", empty, "--policy", self.policy(max_redundant_bytes=0))["passed"])
        self.assertFalse(self.report("check", empty, "--policy", self.policy(max_duplicate_files=0), code=1)["passed"])
        self.assertTrue(self.report("check", self.zip("empty.zip", {}), "--policy", strict)["passed"])

    def test_bad_duplicate_limits(self):
        archive = self.zip("app.zip", {"a": b"abc"})
        for field in ("max_duplicate_files", "max_redundant_bytes"):
            for value in (-1, True, 1.5, "1", None):
                with self.subTest(field=field, value=value):
                    code, out, err = invoke("check", archive, "--policy", self.policy(**{field: value}))
                    self.assertEqual(code, 2)
                    self.assertIn(field, err)


if __name__ == "__main__":
    unittest.main()
