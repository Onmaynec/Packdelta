import base64
import contextlib
import csv
import hashlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

from packdelta.cli import main
from packdelta.model import Limits
from packdelta.snapshot import load_inventory

ROOT = "sample-1.0.dist-info"
RECORD = ROOT + "/RECORD"


def encoded(content, algorithm="sha256"):
    digest = hashlib.new(algorithm, content).digest()
    return algorithm + "=" + base64.urlsafe_b64encode(digest).decode("ascii").rstrip("=")


def csv_data(rows):
    output = io.StringIO(newline="")
    csv.writer(output, lineterminator="\n").writerows(rows)
    return output.getvalue().encode("utf-8")


class Release05Tests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def zip(self, filename, files):
        path = self.root / filename
        with ZipFile(path, "w") as archive:
            for name, value in files.items():
                archive.writestr(name, value)
        return path

    def wheel_files(self):
        return {
            "sample/__init__.py": b"hello",
            "sample/a,b.txt": b"world",
            ROOT + "/METADATA": b"Metadata-Version: 2.4\nName: sample\nVersion: 1.0\n\n",
            ROOT + "/WHEEL": b"Wheel-Version: 1.0\nRoot-Is-Purelib: true\nTag: py3-none-any\n\n",
        }

    def wheel(self, name="sample.whl", *, change=None, modify_rows=None, algorithm="sha256", signatures=False):
        files = self.wheel_files()
        rows = [(path, encoded(content, algorithm), str(len(content))) for path, content in files.items()]
        rows.append((RECORD, "", ""))
        if modify_rows is not None:
            rows = modify_rows(rows)
        files[RECORD] = csv_data(rows)
        if signatures:
            files[RECORD + ".jws"] = b"legacy"
            files[RECORD + ".p7s"] = b"legacy"
        if change:
            change(files)
        return self.zip(name, files)

    def invoke(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = main([str(arg) for arg in args])
        return code, out.getvalue(), err.getvalue()

    def report(self, *args, code=0):
        actual, out, err = self.invoke(*args, "--format", "json")
        self.assertEqual(actual, code, err)
        return json.loads(out)

    def test_valid_wheel_and_legacy_signatures(self):
        artifact = self.wheel(signatures=True)
        report = self.report("verify-wheel", artifact)
        self.assertTrue(report["passed"])
        self.assertEqual(report["record_rows"], 5)
        self.assertEqual(report["verified_files"], 4)
        self.assertEqual(report["artifact"]["file_count"], 7)
        self.assertEqual(report["findings"], [])

    def test_strong_algorithms(self):
        for algorithm in ("sha384", "sha512", "sha3_256", "sha3_384", "sha3_512", "blake2b", "blake2s"):
            with self.subTest(algorithm=algorithm):
                artifact = self.wheel(algorithm=algorithm)
                self.assertEqual(self.report("verify-wheel", artifact)["verified_files"], 4)

    def test_changed_removed_and_unlisted_files(self):
        def change(files):
            files["sample/__init__.py"] = b"tampered"
            del files["sample/a,b.txt"]
            files["sample/extra"] = b"added"

        report = self.report("verify-wheel", self.wheel(change=change), code=1)
        found = {(f["rule"], f["path"]) for f in report["findings"]}
        self.assertEqual(found, {("record_hash", "sample/__init__.py"), ("record_size", "sample/__init__.py"),
                                 ("record_extra", "sample/a,b.txt"), ("record_unlisted", "sample/extra")})

    def test_bad_hash_and_self_reference(self):
        def modify(rows):
            a, b, c, d, self_row = rows
            return [(a[0], "sha1=bad", a[2]), (b[0], "sha256=" + "a" * 43, b[2]),
                    (c[0], c[1], ""), d, (RECORD, "sha256=bad", "")]

        report = self.report("verify-wheel", self.wheel(modify_rows=modify), code=1)
        rules = set(report["finding_counts"])
        self.assertEqual(rules, {"record_hash_algorithm", "record_hash_format", "record_size", "record_self_hash"})

    def test_missing_record_layout_and_signature_listed(self):
        absent = self.wheel(change=lambda files: files.pop(RECORD))
        self.assertEqual(self.report("verify-wheel", absent, code=1)["findings"][0]["path"], RECORD)
        artifact = self.wheel(modify_rows=lambda rows: rows[:-1])
        self.assertIn("record_unlisted", self.report("verify-wheel", artifact, code=1)["finding_counts"])
        artifact = self.wheel(signatures=True, modify_rows=lambda rows: rows + [(RECORD + ".jws", "", "")])
        self.assertIn("record_signature_listed", self.report("verify-wheel", artifact, code=1)["finding_counts"])
        artifact = self.wheel(change=lambda files: files.update({"other.dist-info/METADATA": b"other"}))
        self.assertEqual(self.invoke("verify-wheel", artifact)[0], 2)

    def test_record_parse_and_limits(self):
        for modify in (
            lambda rows: rows + [rows[0]],
            lambda rows: rows + [("../escape", "", "")],
            lambda rows: rows + [("bad", "")],
        ):
            artifact = self.wheel(modify_rows=modify)
            self.assertEqual(self.invoke("verify-wheel", artifact)[0], 2)
        artifact = self.wheel()
        with patch("packdelta.wheel_record.MAX_RECORD_BYTES", 10):
            self.assertEqual(self.invoke("verify-wheel", artifact)[0], 2)
        self.assertEqual(self.invoke("verify-wheel", artifact, "--max-entries", 1)[0], 2)
        self.assertEqual(self.invoke("verify-wheel", self.zip("sample.zip", {}))[0], 2)

    def test_verify_report_formats(self):
        artifact = self.wheel(change=lambda files: files.update({"sample/__init__.py": b"changed"}))
        for fmt in ("text", "html", "markdown"):
            code, out, err = self.invoke("verify-wheel", artifact, "--format", fmt)
            self.assertEqual(code, 1, err)
            self.assertIn("FAIL", out)
            self.assertIn("verified files", out)

    def test_duplicate_inventory_and_filters(self):
        artifact = self.zip("sample.zip", {"a/x": b"abc", "b/x": b"abc", "c/x": b"abc",
                                           "a/zero": b"", "b/zero": b"", "other": b"unique"})
        report = self.report("duplicates", artifact, "--fail-on-duplicates", code=1)
        self.assertEqual(report["group_count"], 2)
        self.assertEqual(report["duplicate_files"], 3)
        self.assertEqual(report["redundant_bytes"], 6)
        self.assertEqual(report["groups"][0]["paths"], ["a/x", "b/x", "c/x"])
        self.assertEqual(report["groups"][1]["size"], 0)
        saved = self.root / "snapshot.json"
        saved.write_text(json.dumps(self.report("inspect", artifact)), encoding="utf-8")
        self.assertEqual(self.report("duplicates", saved), report)
        filtered = self.report("duplicates", saved, "--include", "a/**", "--include", "b/**", "--exclude", "**/zero")
        self.assertEqual(filtered["redundant_bytes"], 3)
        self.assertEqual(filtered["groups"][0]["paths"], ["a/x", "b/x"])
        self.assertIn("selection", filtered)
        self.assertEqual(self.invoke("duplicates", artifact, "--include", "other", "--fail-on-duplicates")[0], 0)

    def test_duplicate_reports_and_limit(self):
        artifact = self.zip("many.zip", {f"file-{i}": b"x" for i in range(8)})
        for fmt in ("text", "html", "markdown"):
            code, out, err = self.invoke("duplicates", artifact, "--format", fmt, "--limit", 1)
            self.assertEqual(code, 0, err)
            self.assertIn("+3 more", out)
        self.assertEqual(len(self.report("duplicates", artifact, "--limit", 1)["groups"][0]["paths"]), 8)

    def test_save_inventory_and_validate(self):
        artifact = self.zip("sample.zip", {"src/a": b"hello", "README": b"readme"})
        saved = self.root / "snapshot.json"
        report = self.report("check", artifact, "--save-inventory", saved)
        self.assertTrue(report["passed"])
        self.assertEqual(json.loads(saved.read_text(encoding="utf-8")), self.report("inspect", artifact))
        verified = self.report("validate-inventory", saved)
        self.assertTrue(verified["valid"])
        self.assertEqual(verified["artifact"]["file_count"], 2)
        self.assertEqual(load_inventory(saved, limits=Limits()).bytes, 11)
        self.assertEqual(self.invoke("diff", saved, artifact, "--fail-on-change")[0], 0)
        saved.write_text("invalid", encoding="utf-8")
        self.assertEqual(self.invoke("validate-inventory", saved)[0], 2)

    def test_save_refuses_existing_and_input_paths(self):
        artifact = self.zip("sample.zip", {"README": b"one"})
        saved = self.root / "existing.json"
        saved.write_bytes(b"untouched")
        self.assertEqual(self.invoke("check", artifact, "--save-inventory", saved)[0], 2)
        self.assertEqual(saved.read_bytes(), b"untouched")
        directory = self.root / "package"
        directory.mkdir()
        (directory / "a").write_bytes(b"data")
        self.assertEqual(self.invoke("check", directory, "--save-inventory", directory / "snapshot.json")[0], 2)
        self.assertFalse((directory / "snapshot.json").exists())
        self.assertEqual(self.invoke("check", artifact, "--save-inventory", artifact)[0], 2)

    def test_save_failure_leaves_no_partial_data(self):
        directory = self.root / "package"
        directory.mkdir()
        (directory / "a").write_bytes(b"data")
        saved = self.root / "limited.json"
        self.assertEqual(self.invoke("check", directory, "--save-inventory", saved, "--max-input-bytes", 20)[0], 2)
        self.assertFalse(saved.exists())
        self.assertEqual(list(self.root.glob(".packdelta-*.tmp")), [])
        policy = self.root / "policy.json"
        policy.write_text('{"max_expanded_bytes": 0}', encoding="utf-8")
        self.assertEqual(self.invoke("check", directory, "--policy", policy, "--save-inventory", saved)[0], 1)
        self.assertFalse(saved.exists())

    def test_snapshot_atomic_race(self):
        artifact = self.zip("sample.zip", {"README": b"x"})
        saved = self.root / "race.json"

        def racing_link(src, dst):
            Path(dst).write_bytes(b"concurrent")
            raise FileExistsError("target appeared")

        with patch("packdelta.snapshot.os.link", racing_link):
            self.assertEqual(self.invoke("check", artifact, "--save-inventory", saved)[0], 2)
        self.assertEqual(saved.read_bytes(), b"concurrent")
        self.assertEqual(list(self.root.glob(".packdelta-*.tmp")), [])

    def test_validate_rejects_filtered_inventory(self):
        artifact = self.zip("sample.zip", {"a": b"1"})
        saved = self.root / "filtered.json"
        saved.write_text(json.dumps(self.report("inspect", artifact, "--include", "a")), encoding="utf-8")
        self.assertEqual(self.invoke("validate-inventory", saved)[0], 2)


if __name__ == "__main__":
    unittest.main()
