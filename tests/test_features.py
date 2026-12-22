import hashlib
import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from zipfile import ZipFile

from packdelta.cli import main
from scripts.action_check import fetch_app, main as action_main


class ReleaseFeatures(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.before = self.archive("before.zip", {"src/main.py": "old", "docs/readme.md": "a"})
        self.after = self.archive("after.zip", {"src/main.py": "new", "docs/readme.md": "abc", "src/cache.bin": "xx"})

    def archive(self, name, files):
        path = self.root / name
        with ZipFile(path, "w") as archive:
            for member, content in files.items():
                archive.writestr(member, content)
        return path

    def invoke(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = main([str(arg) for arg in args])
        return code, out.getvalue(), err.getvalue()

    def snapshot(self, artifact, name="inventory.json"):
        code, output, error = self.invoke("inspect", artifact, "--format", "json")
        self.assertEqual(code, 0, error)
        path = self.root / name
        path.write_text(output, encoding="utf-8")
        return path

    def test_snapshot_comparison(self):
        saved = self.snapshot(self.before)
        second = self.snapshot(self.after, "second.JSON")
        expected = json.loads(self.invoke("diff", self.before, self.after, "--format", "json")[1])
        for left, right in ((saved, self.after), (self.before, second), (saved, second)):
            code, output, error = self.invoke("diff", left, right, "--format", "json")
            self.assertEqual(code, 0, error)
            self.assertEqual(json.loads(output), expected)
        self.assertEqual(expected["counts"]["modified"], 2)

    def test_snapshot_policy_baseline(self):
        saved = self.snapshot(self.before)
        policy = self.root / "policy.json"
        policy.write_text('{"max_growth_bytes": 3}', encoding="utf-8")
        code, output, error = self.invoke("check", self.after, "--baseline", saved, "--policy", policy, "--format", "json")
        self.assertEqual(code, 1, error)
        self.assertFalse(json.loads(output)["passed"])

    def test_invalid_snapshot(self):
        saved = self.snapshot(self.before)
        original = saved.read_text(encoding="utf-8")
        for field, value in (("sha256", "bad"), ("size", True), ("path", "../escape"), ("executable", 1)):
            data = json.loads(original)
            data["artifact"]["files"][0][field] = value
            saved.write_text(json.dumps(data), encoding="utf-8")
            with self.subTest(field=field):
                self.assertEqual(self.invoke("diff", saved, self.after)[0], 2)
        for replacement in ('"schema_version": true', '"schema_version": 1, "schema_version": 1'):
            saved.write_text(original.replace('"schema_version": 1', replacement), encoding="utf-8")
            self.assertEqual(self.invoke("diff", saved, self.after)[0], 2)
        data = json.loads(original)
        data["artifact"]["files"][1]["path"] = data["artifact"]["files"][0]["path"].upper()
        saved.write_text(json.dumps(data), encoding="utf-8")
        self.assertEqual(self.invoke("diff", saved, self.after)[0], 2)

    def test_snapshot_limits_and_strip(self):
        saved = self.snapshot(self.before)
        self.assertEqual(self.invoke("diff", saved, self.after, "--strip-before", 1)[0], 2)
        self.assertEqual(self.invoke("diff", saved, self.after, "--max-entries", 1)[0], 2)
        self.assertEqual(self.invoke("diff", saved, self.after, "--max-input-bytes", 16)[0], 2)

    def test_bom_and_json_directory(self):
        saved = self.snapshot(self.before)
        saved.write_bytes(b"\xef\xbb\xbf" + saved.read_bytes())
        self.assertEqual(self.invoke("diff", saved, self.before, "--fail-on-change")[0], 0)
        directory = self.root / "directory.json"
        directory.mkdir()
        (directory / "a").write_text("a")
        self.assertEqual(self.invoke("diff", directory, directory, "--fail-on-change")[0], 0)

    def test_filters_and_scope(self):
        code, output, error = self.invoke("diff", self.before, self.after, "--include", "src/**", "--include", "docs/**",
                                          "--exclude", "**/*.bin", "--exclude", "docs/**", "--format", "json")
        self.assertEqual(code, 0, error)
        data = json.loads(output)
        self.assertEqual([change["path"] for change in data["changes"]], ["src/main.py"])
        self.assertEqual(data["delta_bytes"], 0)
        self.assertIsNone(data["archive_delta_bytes"])
        self.assertEqual(data["after"]["file_count"], 1)
        self.assertEqual(data["selection"]["full"]["after"]["file_count"], 3)
        self.assertEqual(data["selection"]["scope"], "filtered")

    def test_filtered_inspect_cannot_be_baseline(self):
        code, output, error = self.invoke("inspect", self.after, "--include", "src/**", "--format", "json")
        self.assertEqual(code, 0, error)
        data = json.loads(output)
        self.assertEqual(data["artifact"]["file_count"], 2)
        self.assertIsNone(data["artifact"]["archive_bytes"])
        saved = self.root / "filtered.json"
        saved.write_text(output, encoding="utf-8")
        self.assertEqual(self.invoke("diff", saved, self.after)[0], 2)
        self.assertEqual(self.invoke("check", self.after, "--baseline", saved)[0], 2)

    def test_filter_does_not_hide_unsafe_paths(self):
        unsafe = self.archive("unsafe.zip", {"src/main.py": "x", "../evil": "y"})
        self.assertEqual(self.invoke("inspect", unsafe, "--include", "src/**")[0], 2)
        self.assertEqual(self.invoke("inspect", self.after, "--include", "../*")[0], 2)

    def test_no_matching_changes_and_format(self):
        self.assertEqual(self.invoke("diff", self.before, self.after, "--include", "absent/**", "--fail-on-change")[0], 0)
        self.assertEqual(self.invoke("diff", self.before, self.after, "--include", "src/**", "--fail-on-change")[0], 1)
        for fmt in ("text", "markdown", "html"):
            code, output, error = self.invoke("inspect", self.after, "--include", "src/**", "--format", fmt)
            self.assertEqual(code, 0, error)
            self.assertIn("Filtered report", output)


class ActionTests(unittest.TestCase):
    def test_action_reports_errors_with_legacy_console_encoding(self):
        out, err = io.BytesIO(), io.BytesIO()
        with io.TextIOWrapper(out, encoding="cp1252") as stdout, io.TextIOWrapper(err, encoding="cp1252") as stderr:
            with redirect_stdout(stdout), redirect_stderr(stderr):
                self.assertEqual(action_main({}), 2)
            stdout.flush()
            stderr.flush()
            self.assertIn("exit code 2", out.getvalue().decode("utf-8"))
            self.assertIn("artifact path is required", err.getvalue().decode("utf-8"))

    def test_checksum_and_version(self):
        data = b"app"
        digest = hashlib.sha256(data).hexdigest()
        def fetch(url, maximum):
            return f"{digest}  packdelta-0.8.0.pyz\n".encode() if url.endswith(".txt") else data
        self.assertEqual(fetch_app("v0.8.0", fetch), data)
        with self.assertRaises(ValueError):
            fetch_app("../v0.8.0", lambda *args: self.fail("unexpected request"))
        with self.assertRaises(ValueError):
            fetch_app("v0.8.0", lambda url, limit: b"0" * 64 + b"  packdelta-0.8.0.pyz\n")

    def test_action_runs_real_zipapp(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            app = root / "app.pyz"
            source = Path(__file__).resolve().parents[1] / "src" / "packdelta"
            with ZipFile(app, "w") as archive:
                archive.writestr("__main__.py", "from packdelta.cli import main\nraise SystemExit(main())\n")
                for path in source.glob("*.py"):
                    archive.write(path, f"packdelta/{path.name}")
            data = app.read_bytes()
            digest = hashlib.sha256(data).hexdigest()
            def fetch(url, maximum):
                return f"{digest}  packdelta-0.9.0.pyz\n".encode() if url.endswith(".txt") else data
            artifact = root / "artifact.zip"
            with ZipFile(artifact, "w") as archive:
                archive.writestr("README.md", "hello")
            output, summary = root / "output", root / "summary"
            env = {"PACKDELTA_ARTIFACT": str(artifact), "GITHUB_OUTPUT": str(output), "GITHUB_STEP_SUMMARY": str(summary)}
            with redirect_stdout(io.StringIO()):
                self.assertEqual(action_main(env, fetch), 0)
            self.assertEqual(output.read_text(), "passed=true\nexit-code=0\n")
            self.assertIn("Packdelta / check", summary.read_text(encoding="utf-8"))
            policy = root / "policy with spaces.json"
            policy.write_text('{"require": ["LICENSE"], "path_budgets": [{"pattern": "**", "max_expanded_bytes": 1}]}', encoding="utf-8")
            env["PACKDELTA_POLICY"] = str(policy)
            with redirect_stdout(io.StringIO()):
                self.assertEqual(action_main(env, fetch), 1)
            self.assertTrue(output.read_text().endswith("passed=false\nexit-code=1\n"))
            self.assertIn("over by 4 bytes", summary.read_text(encoding="utf-8"))
            self.assertIn("2 policy findings", summary.read_text(encoding="utf-8"))
            saved = root / "saved inventory.json"
            env["PACKDELTA_INVENTORY_OUTPUT"] = str(saved)
            with redirect_stdout(io.StringIO()):
                self.assertEqual(action_main(env, fetch), 1)
            self.assertFalse(saved.exists())
            env.pop("PACKDELTA_POLICY")
            with redirect_stdout(io.StringIO()):
                self.assertEqual(action_main(env, fetch), 0)
            self.assertTrue(saved.is_file())
            self.assertEqual(json.loads(saved.read_text(encoding="utf-8"))["artifact"]["file_count"], 1)
            self.assertTrue(output.read_text(encoding="utf-8").endswith(f"inventory={saved}\n"))


if __name__ == "__main__":
    unittest.main()
