import contextlib
import hashlib
import io
import json
import struct
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from zipfile import ZIP_STORED, ZIP_DEFLATED, ZipFile, ZipInfo

from test_release_06 import ROOT, invoke
from test_release_07 import packed_zip


def metadata_zip(path, items, comment=b""):
    with ZipFile(path, "w") as archive:
        archive.comment = comment
        for name, value, options in items:
            info = ZipInfo(name, options.get("timestamp", (2026, 1, 1, 0, 0, 0)))
            info.create_system = 3
            info.external_attr = (0o40755 if name.endswith("/") else 0o100644) << 16
            for key, data in options.items():
                if key != "timestamp":
                    setattr(info, key, data)
            archive.writestr(info, value)
    return path


class Release08Tests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)

    def report(self, *args, code=0):
        actual, out, err = invoke(*args, "--format", "json")
        self.assertEqual(actual, code, err)
        return json.loads(out)

    def policy(self, values):
        path = self.root / "policy.json"
        path.write_text(json.dumps(values), encoding="utf-8")
        return path

    def test_zip_metadata_only_and_combined_report(self):
        old = metadata_zip(self.root / "old.zip", [
            ("src/a", b"data", {"comment": b"old", "extra": struct.pack("<HH", 0xCAFE, 1) + b"x"}),
            ("src/b", b"b", {}),
            ("src/c", b"c", {}),
        ], comment=b"one")
        new = metadata_zip(self.root / "new.zip", [
            ("src/b", b"b", {}),
            ("src/a", b"data", {"timestamp": (2026, 2, 1, 0, 0, 0), "external_attr": 0o100600 << 16,
                                 "comment": b"new", "extra": struct.pack("<HH", 0xCAFE, 1) + b"y",
                                 "compress_type": ZIP_DEFLATED}),
            ("src/c", b"c", {}),
        ], comment=b"two")
        default = self.report("diff", old, new, "--fail-on-change")
        self.assertEqual(sum(default["counts"].values()), 0)
        self.assertNotIn("zip_metadata", default)
        result = self.report("diff", old, new, "--zip-metadata", "--compressed", "--fail-on-change", code=1)
        metadata = result["zip_metadata"]
        self.assertEqual(metadata["counts"], {"added": 0, "removed": 0, "metadata_changed": 1, "order_changed": 2})
        self.assertEqual(metadata["archive_comment"], {"before_bytes": 3, "after_bytes": 3, "changed": True})
        changes = {row["path"]: row for row in metadata["changes"]}
        self.assertEqual(changes["src/a"]["fields"], ["timestamp", "method", "external_attr", "comment", "extra", "order"])
        self.assertFalse(changes["src/a"]["content_changed"])
        self.assertEqual(changes["src/a"]["before"]["comment_bytes"], 3)
        self.assertNotIn("comment", changes["src/a"]["before"])
        self.assertNotIn("extra", changes["src/a"]["after"])
        self.assertEqual(changes["src/b"]["fields"], ["order"])
        self.assertEqual(result["compression"]["counts"]["repacked"], 1)
        for fmt in ("text", "markdown", "html"):
            code, out, err = invoke("diff", old, new, "--zip-metadata", "--compressed", "--format", fmt)
            self.assertEqual(code, 0, err)
            self.assertIn("ZIP metadata changes", out)
            self.assertIn("ZIP packing changes", out)

    def test_zip_metadata_order_relative_to_common_entries(self):
        old = metadata_zip(self.root / "old.zip", [("a", b"a", {}), ("b", b"b", {}), ("c", b"c", {})])
        new = metadata_zip(self.root / "new.zip", [("x", b"x", {}), ("a", b"a", {}), ("b", b"b", {}), ("c", b"c", {})])
        metadata = self.report("diff", old, new, "--zip-metadata")["zip_metadata"]
        self.assertEqual(metadata["counts"]["added"], 1)
        self.assertEqual(metadata["counts"]["order_changed"], 0)
        self.assertEqual(metadata["common_entries"], 3)
        self.assertIsNone(metadata["changes"][0]["content_changed"])
        self.report("diff", old, old, "--zip-metadata", "--fail-on-change")

    def test_zip_metadata_groups_filters_and_directory_entries(self):
        old = metadata_zip(self.root / "old.zip", [("root/", b"", {}), ("root/src/", b"", {}),
                             ("root/src/a", b"a", {}), ("root/other", b"x", {})], comment=b"one")
        new = metadata_zip(self.root / "new.zip", [("root/", b"", {}), ("root/src/", b"", {"internal_attr": 1}),
                             ("root/src/a", b"b", {"timestamp": (2026, 2, 1, 0, 0, 0)}),
                             ("root/other", b"x", {"internal_attr": 1})], comment=b"two")
        args = (old, new, "--zip-metadata", "--strip-before", 1, "--strip-after", 1, "--include", "src/**")
        metadata = self.report("diff", *args)["zip_metadata"]
        self.assertEqual(metadata["counts"]["metadata_changed"], 2)
        self.assertIsNone(metadata["archive_comment"])
        self.assertEqual(metadata["common_entries"], 2)
        self.assertTrue(metadata["changes"][0]["before"]["directory"])
        self.assertFalse(metadata["changes"][0]["content_changed"])
        self.assertTrue(metadata["changes"][1]["content_changed"])
        grouped = self.report("diff", *args, "--group-by", 1)["zip_metadata"]
        self.assertEqual(grouped["counts"], metadata["counts"])
        self.assertEqual([g["path"] for g in grouped["groups"]], [".", "src"])
        brief = self.report("diff", *args, "--summary-only")["zip_metadata"]
        self.assertEqual(brief["counts"], metadata["counts"])
        self.assertNotIn("changes", brief)
        self.assertNotIn("groups", brief)

    def test_zip_comment_only_and_invalid_sources(self):
        old = metadata_zip(self.root / "old.zip", [("a", b"a", {})], comment=b"old")
        new = metadata_zip(self.root / "new.zip", [("a", b"a", {})], comment=b"new")
        self.report("diff", old, new, "--zip-metadata", "--fail-on-change", code=1)
        self.report("diff", old, new, "--zip-metadata", "--exclude", "absent", "--fail-on-change")
        self.assertEqual(invoke("diff", old, self.root, "--zip-metadata")[0], 2)
        bad = metadata_zip(self.root / "bad.zip", [("../unsafe", b"x", {})])
        self.assertEqual(invoke("diff", old, bad, "--zip-metadata", "--include", "a")[0], 2)
        self.assertEqual(invoke("diff", old, new, "--zip-metadata", "--max-entries", 1, "--strip-after", 1)[0], 2)

    def test_compressed_policy_limits_and_growth(self):
        old = packed_zip(self.root / "old.zip", {"src/a": b"a" * 3, "src/b": b"b", "x": b"x"}, compression=ZIP_STORED)
        new = packed_zip(self.root / "new.zip", {"src/a": b"a" * 10, "src/b": b"b", "x": b"xx"}, compression=ZIP_STORED)
        policy = self.policy({"max_compressed_bytes": 12, "max_non_file_bytes": 0, "max_compressed_growth_bytes": 7,
                              "path_budgets": [{"pattern": "src/**", "max_compressed_bytes": 10, "max_compressed_growth_bytes": 6}]})
        result = self.report("check", new, "--baseline", old, "--policy", policy, code=1)
        findings = {f["rule"]: f for f in result["findings"]}
        self.assertEqual(set(findings), {"max_compressed_bytes", "max_non_file_bytes", "max_compressed_growth_bytes",
                                         "path_max_compressed_bytes", "path_max_compressed_growth_bytes"})
        self.assertEqual((findings["max_compressed_bytes"]["actual"], findings["max_compressed_bytes"]["excess"]), (13, 1))
        self.assertEqual(findings["max_non_file_bytes"]["actual"], new.stat().st_size - 13)
        self.assertEqual((findings["max_compressed_growth_bytes"]["actual"], findings["max_compressed_growth_bytes"]["baseline"]), (8, 5))
        self.assertEqual((findings["path_max_compressed_growth_bytes"]["actual"], findings["path_max_compressed_growth_bytes"]["baseline"]), (7, 4))
        equal = self.policy({"max_compressed_bytes": 13, "max_non_file_bytes": new.stat().st_size - 13,
                             "max_compressed_growth_bytes": 8,
                             "path_budgets": [{"pattern": "src/**", "max_compressed_bytes": 11, "max_compressed_growth_bytes": 7}]})
        self.assertTrue(self.report("check", new, "--baseline", old, "--policy", equal)["passed"])
        self.assertTrue(self.report("check", old, "--baseline", new, "--policy", equal)["passed"])

    def test_packed_policy_uses_packed_not_logical_size(self):
        new = packed_zip(self.root / "new.zip", {"src/a": b"a" * 4096}, compression=ZIP_DEFLATED)
        policy = self.policy({"max_compressed_bytes": 100, "path_budgets": [{"pattern": "src/**", "max_compressed_bytes": 100}]})
        self.assertTrue(self.report("check", new, "--policy", policy)["passed"])
        saved = self.root / "old.json"
        saved.write_text(json.dumps(self.report("inspect", new)), encoding="utf-8")
        policy = self.policy({"max_compressed_bytes": 100, "max_growth_bytes": 0})
        self.assertTrue(self.report("check", new, "--baseline", saved, "--policy", policy)["passed"])
        policy = self.policy({"max_compressed_growth_bytes": 0})
        self.assertEqual(invoke("check", new, "--policy", policy)[0], 2)
        self.assertEqual(invoke("check", new, "--policy", policy, "--baseline", saved)[0], 2)
        self.assertEqual(invoke("check", self.root, "--policy", policy, "--baseline", new)[0], 2)
        for invalid in (-1, "1", False, None):
            policy = self.policy({"path_budgets": [{"pattern": "**", "max_compressed_bytes": invalid}]})
            self.assertEqual(invoke("check", new, "--policy", policy)[0], 2)

    def test_zip_features_share_single_scan(self):
        from packdelta.inventory import collect_zip

        old = packed_zip(self.root / "old.zip", {"src/a": b"a"})
        new = packed_zip(self.root / "new.zip", {"src/a": b"aa"})
        with patch("packdelta.inventory.collect_zip", wraps=collect_zip) as collected:
            self.report("diff", old, new, "--compressed", "--zip-metadata")
            self.assertEqual(collected.call_count, 2)
        policy = self.policy({"max_compressed_bytes": 10, "max_expanded_bytes": 10,
                              "path_budgets": [{"pattern": "src/**", "max_compressed_growth_bytes": 10}]})
        with patch("packdelta.inventory.collect_zip", wraps=collect_zip) as collected:
            self.report("check", new, "--baseline", old, "--policy", policy)
            self.assertEqual(collected.call_count, 2)

    def test_save_report_on_pass_and_fail_and_output_collision(self):
        archive = packed_zip(self.root / "new.zip", {"src/a": b"a"})
        report = self.root / "report.json"
        saved = self.root / "inventory.json"
        policy = self.policy({"max_compressed_bytes": 0})
        result = self.report("check", archive, "--policy", policy, "--save-report", report, "--save-inventory", saved, code=1)
        self.assertEqual(result, json.loads(report.read_text(encoding="utf-8")))
        self.assertFalse(saved.exists())
        original = report.read_bytes()
        self.assertEqual(invoke("check", archive, "--save-report", report)[0], 2)
        self.assertEqual(report.read_bytes(), original)
        success = self.root / "success.json"
        code, output, err = invoke("check", archive, "--save-report", success, "--save-inventory", saved, "--format", "markdown")
        self.assertEqual(code, 0, err)
        self.assertIn("PASS", output)
        self.assertTrue(json.loads(success.read_text(encoding="utf-8"))["passed"])
        self.assertTrue(saved.exists())
        both = self.root / "both.json"
        self.assertEqual(invoke("check", archive, "--save-report", both, "--save-inventory", both)[0], 2)
        self.assertFalse(both.exists())
        directory = self.root / "dir"
        directory.mkdir()
        self.assertEqual(invoke("check", directory, "--save-report", directory / "report.json")[0], 2)

    def test_save_report_atomic_race_and_invalid_input(self):
        archive = packed_zip(self.root / "new.zip", {"src/a": b"a"})
        target = self.root / "race.json"

        def racing_link(src, dst):
            Path(dst).write_bytes(b"concurrent")
            raise FileExistsError("target appeared")

        with patch("packdelta.snapshot.os.link", racing_link):
            self.assertEqual(invoke("check", archive, "--save-report", target)[0], 2)
        self.assertEqual(target.read_bytes(), b"concurrent")
        self.assertEqual(list(self.root.glob(".packdelta-*.tmp")), [])
        invalid = self.root / "invalid.json"
        self.assertEqual(invoke("check", self.root / "absent.zip", "--save-report", invalid)[0], 2)
        self.assertFalse(invalid.exists())


class Release08ActionTests(unittest.TestCase):
    def test_annotations_and_actual_report_output(self):
        import sys
        sys.path.insert(0, str(ROOT / "scripts"))
        from action_check import main as action_main

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = ROOT / "src" / "packdelta"
            app = root / "app.pyz"
            with ZipFile(app, "w") as archive:
                archive.writestr("__main__.py", "from packdelta.cli import main\nraise SystemExit(main())\n")
                for path in source.glob("*.py"):
                    archive.write(path, f"packdelta/{path.name}")
            data = app.read_bytes()
            digest = hashlib.sha256(data).hexdigest()

            def fetch(url, maximum):
                return f"{digest}  packdelta-0.8.0.pyz\n".encode() if url.endswith(".txt") else data

            artifact = packed_zip(root / "artifact.zip", {f"file%25-{i}": b"x" for i in range(12)})
            policy = root / "policy.json"
            policy.write_text('{"max_file_bytes":0}', encoding="utf-8")
            output, summary, report = root / "outputs", root / "summary", root / "report.json"
            env = {"PACKDELTA_VERSION": "v0.8.0", "PACKDELTA_ARTIFACT": str(artifact), "PACKDELTA_POLICY": str(policy),
                   "GITHUB_OUTPUT": str(output), "GITHUB_STEP_SUMMARY": str(summary),
                   "PACKDELTA_REPORT_OUTPUT": str(report), "PACKDELTA_ANNOTATIONS": "true"}
            with contextlib.redirect_stdout(io.StringIO()) as out:
                self.assertEqual(action_main(env, fetch), 1)
            lines = out.getvalue().splitlines()
            self.assertEqual(sum(line.startswith("::error title=Packdelta::") for line in lines), 10)
            self.assertEqual(sum(line.startswith("::warning title=Packdelta::") for line in lines), 1)
            self.assertIn("%2525", out.getvalue())
            self.assertIn("превышение 1", out.getvalue())
            self.assertEqual(len(json.loads(report.read_text(encoding="utf-8"))["findings"]), 12)
            self.assertIn("12 policy findings", summary.read_text(encoding="utf-8"))
            self.assertIn(f"report={report}\n", output.read_text(encoding="utf-8"))
            original = report.read_bytes()
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(action_main(env, fetch), 2)
            self.assertEqual(report.read_bytes(), original)
            self.assertTrue(output.read_text(encoding="utf-8").endswith("passed=false\nexit-code=2\n"))
            env.pop("PACKDELTA_REPORT_OUTPUT")
            with contextlib.redirect_stdout(io.StringIO()) as out:
                self.assertEqual(action_main(env, fetch), 1)
            self.assertIn("::error title=Packdelta::", out.getvalue())
            env["PACKDELTA_REPORT_OUTPUT"] = str(root / "pass.json")
            env.pop("PACKDELTA_POLICY")
            with contextlib.redirect_stdout(io.StringIO()) as out:
                self.assertEqual(action_main(env, fetch), 0)
            self.assertNotIn("::error", out.getvalue())
            self.assertTrue(json.loads((root / "pass.json").read_text(encoding="utf-8"))["passed"])

    def test_annotation_escaping(self):
        import sys
        sys.path.insert(0, str(ROOT / "scripts"))
        from action_check import annotation_value, emit_annotations
        self.assertIn("%25", annotation_value("%"))
        self.assertNotIn("\n", annotation_value("a\n::warning::injected"))
        self.assertNotIn("\r", annotation_value("a\r::warning::injected"))
        with contextlib.redirect_stdout(io.StringIO()) as out:
            emit_annotations({"findings": [{"rule": "bad", "path": "a\n::notice::injected", "message": "issue\rmore"}]})
        self.assertEqual(len(out.getvalue().splitlines()), 1)


if __name__ == "__main__":
    unittest.main()
