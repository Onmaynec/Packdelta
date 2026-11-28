import contextlib
import io
import json
import tarfile
import tempfile
import unittest
from pathlib import Path
from zipfile import ZipFile

from packdelta.cli import main
from packdelta.metadata import MAX_DOCUMENT
from packdelta.inventory import scan
from packdelta.model import PackError

METADATA = b"Metadata-Version: 2.4\nName: example\nVersion: 1.2.3\nRequires-Python: >=3.10\nRequires-Dist: tiny>=1\nRequires-Dist: extra; extra == 'test'\nProvides-Extra: test\nLicense-Expression: MIT\n\nDescription.\n"
WHEEL = b"Wheel-Version: 1.0\nRoot-Is-Purelib: true\nTag: py3-none-any\n\n"


class MetadataTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def zip(self, name, entries):
        path = self.root / name
        with ZipFile(path, "w") as archive:
            for member, content in entries.items():
                archive.writestr(member, content)
        return path

    def tar(self, name, entries):
        path = self.root / name
        with tarfile.open(path, "w:gz") as archive:
            for member, content in entries.items():
                info = tarfile.TarInfo(member)
                info.size = len(content)
                archive.addfile(info, io.BytesIO(content))
        return path

    def invoke(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = main([str(arg) for arg in args])
        return code, out.getvalue(), err.getvalue()

    def report(self, *args):
        code, output, error = self.invoke(*args, "--format", "json")
        self.assertEqual(code, 0, error)
        return json.loads(output)

    def test_npm_tarball(self):
        manifest = {"name": "@sample/app", "version": "2.1.0", "license": "MIT", "private": False,
                    "dependencies": {"z": "^1.0", "a": "~2"}, "devDependencies": {"test": "3"},
                    "optionalDependencies": {"native": "1"}, "engines": {"node": ">=20"},
                    "scripts": {"install": "must not run"}}
        artifact = self.tar("app.tgz", {"package/package.json": json.dumps(manifest).encode(),
                                         "package/index.js": b"hello"})
        data = self.report("metadata", artifact)
        self.assertEqual(data["artifact"]["file_count"], 2)
        package = data["package"]
        self.assertEqual(package["kind"], "npm")
        self.assertEqual(package["name"], "@sample/app")
        self.assertEqual(package["version"], "2.1.0")
        self.assertEqual(package["dependencies"], {"a": "~2", "z": "^1.0"})
        self.assertEqual(package["engines"], {"node": ">=20"})
        self.assertNotIn("scripts", package)

    def test_wheel(self):
        artifact = self.zip("example-1.2.3-py3-none-any.whl",
                            {"example-1.2.3.dist-info/METADATA": METADATA,
                             "example-1.2.3.dist-info/WHEEL": WHEEL,
                             "example/__init__.py": b"raise RuntimeError('not executed')"})
        package = self.report("metadata", artifact)["package"]
        self.assertEqual(package["kind"], "wheel")
        self.assertEqual(package["requires_dist"], ["tiny>=1", "extra; extra == 'test'"])
        self.assertEqual(package["requires_python"], ">=3.10")
        self.assertEqual(package["tags"], ["py3-none-any"])
        self.assertEqual(package["license_expression"], "MIT")
        self.assertTrue(package["root_is_purelib"])

    def test_metadata_directory_and_formats(self):
        directory = self.root / "package"
        directory.mkdir()
        (directory / "package.json").write_text('{"name":"<x>","version":"1","dependencies":{"test":"<script>"}}', encoding="utf-8")
        for fmt in ("text", "html", "markdown", "json"):
            code, output, error = self.invoke("metadata", directory, "--format", fmt)
            self.assertEqual(code, 0, error)
            if fmt in ("html", "markdown"):
                self.assertIn("&lt;script&gt;", output)
                self.assertNotIn("<script>", output)

    def test_malformed_npm(self):
        for value in (b'[]', b'{"name":"x","name":"y","version":"1"}',
                      b'{"name":3,"version":"1"}', b'{"name":"x","version":"1","private":1}',
                      b'{"name":"x","version":"1","dependencies":{"a":2}}',
                      b'{"name":"x","version":NaN}', b'\xff'):
            with self.subTest(value=value):
                artifact = self.zip("bad.zip", {"package.json": value})
                self.assertEqual(self.invoke("metadata", artifact)[0], 2)

    def test_wheel_incomplete_and_malformed(self):
        root = "example.dist-info/"
        for entries in (
            {root + "METADATA": METADATA},
            {root + "WHEEL": WHEEL},
            {root + "METADATA": METADATA.replace(b"Name: example", b"Name: example\nName: other"), root + "WHEEL": WHEEL},
            {root + "METADATA": METADATA, root + "WHEEL": WHEEL.replace(b"true", b"maybe")},
            {root + "METADATA": METADATA, root + "WHEEL": WHEEL, "other.dist-info/METADATA": METADATA},
        ):
            with self.subTest(entries=entries):
                artifact = self.zip("bad.whl", entries)
                self.assertEqual(self.invoke("metadata", artifact)[0], 2)

    def test_ambiguity(self):
        npm = b'{"name":"x","version":"1"}'
        artifact = self.zip("mixed.zip", {"package.json": npm, "x.dist-info/METADATA": METADATA,
                                          "x.dist-info/WHEEL": WHEEL})
        self.assertEqual(self.invoke("metadata", artifact)[0], 2)
        self.assertEqual(self.report("metadata", artifact, "--kind", "npm")["package"]["kind"], "npm")
        self.assertEqual(self.report("metadata", artifact, "--kind", "wheel")["package"]["kind"], "wheel")
        empty = self.zip("empty.zip", {"nested/package.json": npm})
        self.assertEqual(self.invoke("metadata", empty)[0], 2)

    def test_capture_limit_and_unsafe_paths(self):
        artifact = self.zip("large.zip", {"package.json": b"x" * (MAX_DOCUMENT + 1)})
        self.assertEqual(self.invoke("metadata", artifact)[0], 2)
        self.assertEqual(self.invoke("inspect", artifact)[0], 0)
        artifact = self.zip("unsafe.zip", {"package.json": b'{"name":"x","version":"1"}', "../evil": b"abc"})
        self.assertEqual(self.invoke("metadata", artifact)[0], 2)

    def test_progress_json(self):
        artifact = self.zip("package.zip", {"package.json": b'{"name":"x","version":"1"}'})
        code, output, error = self.invoke("metadata", artifact, "--progress", "--format", "json")
        self.assertEqual(code, 0, error)
        self.assertEqual(json.loads(output)["package"]["name"], "x")
        self.assertIn("done; 1 entries", error)

    def test_groups_full_size_and_filters(self):
        left = self.zip("left.zip", {"src/a": b"old", "src/keep": b"12345", "src/deep/z": b"x", "root": b"x", "other/a": b"old"})
        right = self.zip("right.zip", {"src/a": b"new", "src/keep": b"12345", "src/deep/z": b"xx", "root": b"xy", "other/a": b"old"})
        group = self.report("diff", left, right, "--group-by", "1")
        self.assertEqual(group["detail"], "groups")
        self.assertNotIn("changes", group)
        groups = {item["path"]: item for item in group["groups"]}
        self.assertEqual(set(groups), {".", "src"})
        self.assertEqual(groups["src"]["before_bytes"], 9)
        self.assertEqual(groups["src"]["after_bytes"], 10)
        self.assertEqual(groups["src"]["counts"]["modified"], 2)
        self.assertEqual(sum(item["delta_bytes"] for item in group["groups"]), group["delta_bytes"])
        selected = self.report("diff", left, right, "--group-by", 2, "--include", "src/**")
        self.assertEqual([item["path"] for item in selected["groups"]], ["src", "src/deep"])
        self.assertEqual(selected["delta_bytes"], 1)
        self.assertEqual(selected["groups"][0]["before_bytes"], 8)
        self.assertIn("selection", selected)

    def test_summary_and_exit_codes(self):
        left = self.zip("before.zip", {"file": b"abc"})
        right = self.zip("after.zip", {"file": b"xyz", "more": b"! "})
        full = self.report("diff", left, right)
        summary = self.report("diff", left, right, "--summary-only")
        self.assertEqual(summary["counts"], full["counts"])
        self.assertEqual(summary["delta_bytes"], full["delta_bytes"])
        self.assertEqual(summary["detail"], "summary")
        self.assertNotIn("changes", summary)
        for option in (("--summary-only",), ("--group-by", "1")):
            self.assertEqual(self.invoke("diff", left, right, *option, "--fail-on-change")[0], 1)
            self.assertEqual(self.invoke("diff", left, left, *option, "--fail-on-change")[0], 0)
        for fmt in ("text", "html", "markdown"):
            code, output, error = self.invoke("diff", left, right, "--summary-only", "--format", fmt)
            self.assertEqual(code, 0, error)
            self.assertIn("Summary only", output)
            self.assertNotIn("No changes.", output)

    def test_progress_large_inventory_and_snapshot(self):
        artifact = self.zip("many.zip", {f"folder/{i:04}.txt": b"a" for i in range(1001)})
        code, output, error = self.invoke("inspect", artifact, "--progress", "--format", "json")
        self.assertEqual(code, 0, error)
        self.assertIn("scanning; 1,000 entries", error)
        self.assertIn("done; 1,001 entries", error)
        snapshot = self.root / "inventory.json"
        snapshot.write_text(output, encoding="utf-8")
        code, output, error = self.invoke("diff", snapshot, artifact, "--progress", "--summary-only", "--format", "json")
        self.assertEqual(code, 0, error)
        self.assertEqual(json.loads(output)["counts"]["modified"], 0)
        self.assertIn("before: done", error)

    def test_strip_still_rejects_collisions(self):
        artifact = self.zip("collision.zip", {"a/file": b"1", "b/file": b"2"})
        with self.assertRaises(PackError):
            scan(artifact, strip=1)


if __name__ == "__main__":
    unittest.main()
