import hashlib
import json
import struct
import tarfile
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from zipfile import ZIP_DEFLATED, ZIP_STORED, ZipFile, ZipInfo

from test_release_06 import invoke


def packed_zip(path, files, *, compression=ZIP_STORED, comment=b""):
    with ZipFile(path, "w", compression=compression) as archive:
        archive.comment = comment
        for name, content in sorted(files.items()):
            info = ZipInfo(name, (2026, 1, 1, 0, 0, 0))
            info.create_system = 3
            info.external_attr = (0o40755 if name.endswith("/") else 0o100644) << 16
            info.compress_type = compression
            archive.writestr(info, content)
    return path


class Release07Tests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.files = self.root / "artifacts"
        self.files.mkdir()

    def report(self, *args, code=0):
        actual, out, err = invoke(*args, "--format", "json")
        self.assertEqual(actual, code, err)
        return json.loads(out)

    def archive(self, name, files, **kwargs):
        return packed_zip(self.root / name, files, **kwargs)

    def test_compression_sizes_order_and_ratio(self):
        path = self.archive("demo.whl", {"dist/a": b"a" * 4096, "dist/b": b"abc", "dist/zero": b"", "dir/": b""}, compression=ZIP_DEFLATED)
        report = self.report("compression", path)
        with ZipFile(path) as archive:
            actual = {item.filename: item.compress_size for item in archive.infolist() if not item.is_dir()}
        self.assertEqual(report["compressed_bytes"], sum(actual.values()))
        self.assertEqual(report["non_file_bytes"], path.stat().st_size - sum(actual.values()))
        self.assertEqual(report["artifact"]["expanded_bytes"], 4099)
        self.assertEqual(report["ratio"], round(sum(actual.values()) / 4099, 6))
        self.assertEqual([e["path"] for e in report["files"]], sorted(actual, key=lambda p: (-actual[p], p)))
        self.assertIsNone(next(e for e in report["files"] if e["path"] == "dist/zero")["ratio"])
        for fmt in ("text", "markdown", "html"):
            code, out, err = invoke("compression", path, "--format", fmt, "--limit", 1)
            self.assertEqual(code, 0, err)
            self.assertIn("Compressed", out)
        self.assertEqual(len(self.report("compression", path, "--limit", 1)["files"]), 3)

    def test_filtered_compact_and_empty_reports(self):
        path = self.archive("demo.zip", {"root/a": b"abcd", "root/b": b"b"})
        report = self.report("compression", path, "--strip-components", 1, "--include", "a", "--summary-only")
        self.assertEqual(report["compressed_bytes"], 4)
        self.assertIsNone(report["non_file_bytes"])
        self.assertIsNone(report["artifact"]["archive_bytes"])
        self.assertEqual(report["selection"]["full"]["artifact"]["file_count"], 2)
        self.assertNotIn("files", report)
        self.assertEqual(report["ratio"], 1.0)
        empty = self.report("compression", self.archive("empty.zip", {}))
        self.assertEqual(empty["compressed_bytes"], 0)
        self.assertIsNone(empty["ratio"])
        self.assertEqual(empty["non_file_bytes"], 22)

    def test_diff_repacked_only_and_old_contract(self):
        files = {"src/x": b"a" * 4096, "src/y": b"b" * 100}
        old = self.archive("old.zip", files)
        new = self.archive("new.zip", files, compression=ZIP_DEFLATED)
        plain = self.report("diff", old, new, "--fail-on-change")
        self.assertNotIn("compression", plain)
        self.assertEqual(sum(plain["counts"].values()), 0)
        result = self.report("diff", old, new, "--compressed", "--fail-on-change", code=1)
        packed = result["compression"]
        self.assertEqual(sum(result["counts"].values()), 0)
        self.assertEqual(packed["counts"], {"added": 0, "removed": 0, "changed": 0, "repacked": 2})
        self.assertLess(packed["delta_bytes"], 0)
        self.assertEqual(packed["delta_bytes"] + packed["non_file_delta_bytes"], result["archive_delta_bytes"])
        self.assertTrue(all(c["before"]["method"] == ZIP_STORED and c["after"]["method"] == ZIP_DEFLATED for c in packed["changes"]))
        for fmt in ("text", "markdown", "html"):
            code, out, err = invoke("diff", old, new, "--compressed", "--format", fmt, "--fail-on-change")
            self.assertEqual(code, 1, err)
            self.assertIn("ZIP packing changes", out)
            self.assertIn("repacked", out)
        self.report("diff", old, old, "--compressed", "--fail-on-change")

    def test_diff_groups_filters_renames_and_summary(self):
        old = self.archive("old.zip", {"src/a": b"aaa", "src/keep": b"1", "gone": b"abc", "old": b"move"})
        new = self.archive("new.zip", {"src/a": b"aaaa", "src/keep": b"1", "new": b"move", "extra": b"z"})
        detailed = self.report("diff", old, new, "--compressed", "--detect-renames")
        packed = detailed["compression"]
        self.assertEqual(detailed["counts"]["renamed"], 1)
        self.assertEqual(packed["counts"], {"added": 2, "removed": 2, "changed": 1, "repacked": 0})
        self.assertEqual(sum(c["delta_bytes"] for c in packed["changes"]), packed["delta_bytes"])
        group = self.report("diff", old, new, "--compressed", "--group-by", 1, "--include", "src/**")["compression"]
        self.assertEqual(group["counts"]["changed"], 1)
        self.assertEqual(group["groups"][0]["before_bytes"], 4)
        self.assertEqual(group["groups"][0]["after_bytes"], 5)
        self.assertIsNone(group["non_file_delta_bytes"])
        brief = self.report("diff", old, new, "--compressed", "--summary-only")["compression"]
        self.assertEqual(brief["counts"], packed["counts"])
        self.assertNotIn("changes", brief)
        self.assertNotIn("groups", brief)

    def test_archive_comment_only_and_filtered_scope(self):
        old = self.archive("old.zip", {"a": b"a"})
        new = self.archive("new.zip", {"a": b"a"}, comment=b"metadata")
        result = self.report("diff", old, new, "--compressed", "--fail-on-change", code=1)
        self.assertEqual(result["compression"]["non_file_delta_bytes"], 8)
        self.assertEqual(sum(result["compression"]["counts"].values()), 0)
        self.report("diff", old, new, "--compressed", "--include", "a", "--fail-on-change")

    def test_wrong_formats_and_validation_before_filter(self):
        tar = self.root / "archive.tar"
        with tarfile.open(tar, "w"):
            pass
        bad = self.archive("bad.zip", {"a": b"a", "../unsafe": b"x"})
        good = self.archive("good.zip", {"a": b"a"})
        for source in (tar, self.files, bad):
            self.assertEqual(invoke("compression", source, "--include", "a")[0], 2)
            self.assertEqual(invoke("diff", good, source, "--compressed")[0], 2)
        saved = self.root / "snapshot.json"
        saved.write_text(json.dumps(self.report("inspect", good)), encoding="utf-8")
        self.assertEqual(invoke("diff", saved, good, "--compressed")[0], 2)
        self.assertEqual(invoke("compression", good, "--max-member-bytes", 1, "--strip-components", 1)[0], 2)
        corrupted = bytearray(good.read_bytes())
        corrupted[31] ^= 1
        (self.root / "broken.zip").write_bytes(corrupted)
        self.assertEqual(invoke("compression", self.root / "broken.zip")[0], 2)

    def test_inconsistent_stored_size_rejected(self):
        archive = self.archive("inconsistent.zip", {"a": b"data"})
        raw = bytearray(archive.read_bytes())
        central = raw.index(b"PK\x01\x02")
        struct.pack_into("<I", raw, central + 20, 5)
        archive.write_bytes(raw)
        for command in ("compression", "inspect", "check"):
            with self.subTest(command=command):
                code, _, err = invoke(command, archive)
                self.assertEqual(code, 2)
                self.assertIn("inconsistent stored member size", err)

    def manifest(self):
        (self.files / "a.txt").write_bytes(b"hello")
        (self.files / "nested").mkdir(exist_ok=True)
        (self.files / "nested/b.bin").write_bytes(b"world")
        output = self.root / "release.json"
        report = self.report("manifest", self.files, "nested/b.bin", "a.txt", "--output", output)
        return output, report

    def test_manifest_deterministic_and_verify(self):
        output, report = self.manifest()
        self.assertEqual(json.loads(output.read_text(encoding="utf-8")), report)
        self.assertEqual(report["file_count"], 2)
        self.assertEqual(report["total_bytes"], 10)
        self.assertEqual([f["path"] for f in report["files"]], ["a.txt", "nested/b.bin"])
        self.assertEqual(report["files"][0]["sha256"], hashlib.sha256(b"hello").hexdigest())
        other = self.root / "other.json"
        self.assertEqual(self.report("manifest", self.files, "a.txt", "nested/b.bin", "--output", other), report)
        self.assertEqual(output.read_bytes(), other.read_bytes())
        verification = self.report("verify-manifest", self.files, output, "nested/b.bin", "a.txt")
        self.assertTrue(verification["passed"])
        self.assertEqual(verification["verified_files"], 2)
        self.assertEqual(self.report("verify-manifest", self.files, output)["verified_files"], 2)
        for fmt in ("text", "markdown", "html"):
            code, out, err = invoke("verify-manifest", self.files, output, "--format", fmt)
            self.assertEqual(code, 0, err)
            self.assertIn("PASS", out)

    def test_manifest_mismatch_and_exact_scope(self):
        output, _ = self.manifest()
        (self.files / "a.txt").write_bytes(b"HELLO")
        (self.files / "nested/b.bin").unlink()
        (self.files / "extra").write_bytes(b"x")
        report = self.report("verify-manifest", self.files, output, "a.txt", "nested/b.bin", "extra", code=1)
        self.assertEqual(report["finding_counts"], {"manifest_hash": 1, "manifest_missing": 1, "manifest_unexpected": 1})
        finding = next(f for f in report["findings"] if f["rule"] == "manifest_hash")
        self.assertEqual(finding["actual_sha256"], hashlib.sha256(b"HELLO").hexdigest())
        (self.files / "a.txt").write_bytes(b"longer!")
        scope = self.report("verify-manifest", self.files, output, "a.txt", code=1)
        self.assertEqual(scope["finding_counts"], {"manifest_hash": 1, "manifest_not_selected": 1, "manifest_size": 1})
        finding = next(f for f in scope["findings"] if f["rule"] == "manifest_size")
        self.assertEqual((finding["actual"], finding["limit"], finding["unit"]), (7, 5, "bytes"))

    def test_manifest_path_validation_and_limits(self):
        output, _ = self.manifest()
        invalid = self.root / "invalid.json"
        for name in ("../outside", "/outside", "C:/foo", "./a.txt", "nested\\b.bin", "CON.txt", "a.txt.", "nested//b.bin"):
            with self.subTest(name=name):
                self.assertEqual(invoke("manifest", self.files, name, "--output", invalid)[0], 2)
                self.assertEqual(invoke("verify-manifest", self.files, output, name)[0], 2)
        self.assertEqual(invoke("manifest", self.files, "a.txt", "A.TXT", "--output", invalid)[0], 2)
        self.assertEqual(invoke("manifest", self.files, "a.txt", "--output", invalid, "--max-member-bytes", 4)[0], 2)
        self.assertEqual(invoke("manifest", self.files, "missing", "--output", invalid)[0], 2)
        self.assertFalse(invalid.exists())

    def test_manifest_rejects_tampered_structure(self):
        output, report = self.manifest()
        cases = [
            {**report, "file_count": 1},
            {**report, "total_bytes": 1},
            {**report, "files": [{**report["files"][0], "path": "../a"}, report["files"][1]]},
            {**report, "files": [{**report["files"][0], "sha256": "bad"}, report["files"][1]]},
            {**report, "files": [report["files"][0], report["files"][0]]},
            {**report, "files": [], "file_count": 0, "total_bytes": 0},
        ]
        for data in cases:
            output.write_text(json.dumps(data), encoding="utf-8")
            self.assertEqual(invoke("verify-manifest", self.files, output)[0], 2)
        output.write_text('{"schema_version":1,"schema_version":1}', encoding="utf-8")
        self.assertEqual(invoke("verify-manifest", self.files, output)[0], 2)

    def test_manifest_output_no_overwrite_and_race(self):
        output, _ = self.manifest()
        original = output.read_bytes()
        self.assertEqual(invoke("manifest", self.files, "a.txt", "--output", output)[0], 2)
        self.assertEqual(output.read_bytes(), original)
        race = self.root / "race.json"

        def racing_link(src, dst):
            Path(dst).write_bytes(b"concurrent")
            raise FileExistsError("target appeared")

        with patch("packdelta.manifest.os.link", racing_link):
            self.assertEqual(invoke("manifest", self.files, "a.txt", "--output", race)[0], 2)
        self.assertEqual(race.read_bytes(), b"concurrent")
        self.assertEqual(list(self.root.glob(".packdelta-*.tmp")), [])
        limited = self.root / "limited.json"
        self.assertEqual(invoke("manifest", self.files, "a.txt", "--output", limited, "--max-input-bytes", 20)[0], 2)
        self.assertFalse(limited.exists())

    def test_manifest_rejects_symlinks_and_directory(self):
        output, _ = self.manifest()
        (self.files / "a.txt").unlink()
        target = self.root / "outside.txt"
        target.write_bytes(b"hello")
        try:
            (self.files / "a.txt").symlink_to(target)
        except (OSError, NotImplementedError):
            self.skipTest("symlinks unavailable")
        self.assertEqual(invoke("verify-manifest", self.files, output)[0], 2)
        (self.files / "linked").symlink_to(self.root, target_is_directory=True)
        path = self.root / "link.json"
        self.assertEqual(invoke("manifest", self.files, "linked/outside.txt", "--output", path)[0], 2)
        self.assertEqual(invoke("manifest", self.files, "nested", "--output", path)[0], 2)
        self.assertFalse(path.exists())


if __name__ == "__main__":
    unittest.main()
