import copy
import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from test_release_06 import invoke


def manifest(entries):
    files = [{"path": path, "size": len(data), "sha256": hashlib.sha256(data).hexdigest()}
             for path, data in entries]
    return {"schema_version": 1, "command": "manifest", "file_count": len(files),
            "total_bytes": sum(entry["size"] for entry in files), "files": files}


class ManifestDiffTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.old = manifest([("z/unchanged", b"same"), ("removed", b"gone"), ("modified", b"x")])
        self.new = manifest([("modified", b"y"), ("added", b"larger"), ("z/unchanged", b"same")])
        self.before = self.write("before.json", self.old)
        self.after = self.write("after.json", self.new)

    def write(self, name, data):
        path = self.root / name
        path.write_text(json.dumps(data), encoding="utf-8")
        return path

    def report(self, *args, code=0):
        actual, out, err = invoke("manifest-diff", self.before, self.after, *args, "--format", "json")
        self.assertEqual(actual, code, err)
        return json.loads(out)

    def test_compare_without_artifacts_and_deterministic_order(self):
        report = self.report("--fail-on-change", code=1)
        self.assertEqual(report["counts"], dict.fromkeys(("added", "removed", "modified", "unchanged"), 1))
        self.assertEqual(report["delta_bytes"], 2)
        self.assertEqual([e["path"] for e in report["entries"]], ["added", "modified", "removed", "z/unchanged"])
        changed = report["entries"][1]
        self.assertEqual(changed["delta_bytes"], 0)
        self.assertNotEqual(changed["before"]["sha256"], changed["after"]["sha256"])
        self.assertIsNone(report["entries"][0]["before"])
        self.assertIsNone(report["entries"][2]["after"])
        self.assertEqual(report["entries"][3]["before"], report["entries"][3]["after"])
        self.old["files"].reverse()
        self.new["files"].reverse()
        self.write("before.json", self.old)
        self.write("after.json", self.new)
        self.assertEqual(report, self.report())

    def test_formats_summary_and_exit_codes(self):
        for fmt in ("text", "markdown", "html"):
            with self.subTest(format=fmt):
                code, out, err = invoke("manifest-diff", self.before, self.after, "--format", fmt)
                self.assertEqual(code, 0, err)
                self.assertIn("1 unchanged", out)
                self.assertIn(self.new["files"][0]["sha256"], out)
                code, out, err = invoke("manifest-diff", self.before, self.after, "--summary-only",
                                        "--fail-on-change", "--format", fmt)
                self.assertEqual(code, 1, err)
                self.assertNotIn(self.new["files"][0]["sha256"], out)
        full = self.report()
        compact = self.report("--summary-only", "--fail-on-change", code=1)
        self.assertEqual(compact["counts"], full["counts"])
        self.assertNotIn("entries", compact)
        self.write("after.json", self.old)
        self.assertEqual(self.report("--fail-on-change")["counts"]["unchanged"], 3)
        self.assertEqual(self.report()["delta_bytes"], 0)

    def test_rejects_malformed_manifest_on_either_side(self):
        cases = []
        for field, value in (("schema_version", 2), ("file_count", True), ("total_bytes", 99),
                             ("files", []), ("unknown", 1)):
            data = copy.deepcopy(self.old)
            data[field] = value
            cases.append(data)
        for field, value in (("path", "../escape"), ("path", "Z/UNCHANGED"), ("path", None),
                             ("size", -1), ("size", True), ("sha256", "bad"), ("extra", 1)):
            data = copy.deepcopy(self.old)
            data["files"][1][field] = value
            cases.append(data)
        for data in cases:
            invalid = self.write("invalid.json", data)
            for before, after in ((invalid, self.after), (self.before, invalid)):
                code, out, err = invoke("manifest-diff", before, after, "--format", "json")
                self.assertEqual(code, 2, (data, err))
                self.assertEqual(out, "")
        for raw in ('{"schema_version":1,"schema_version":1}', '{"x":NaN}', '{'):
            invalid.write_text(raw, encoding="utf-8")
            code, out, err = invoke("manifest-diff", self.before, invalid)
            self.assertEqual(code, 2, err)
        for flag, limit in (("--max-entries", 2), ("--max-total-bytes", 1), ("--max-input-bytes", 1)):
            code, out, err = invoke("manifest-diff", self.before, self.after, flag, str(limit))
            self.assertEqual(code, 2, err)


if __name__ == "__main__":
    unittest.main()
