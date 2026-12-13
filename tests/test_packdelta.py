import contextlib
import gzip
import os
import io
import json
import stat
import tarfile
import tempfile
import unittest
import warnings
import zipfile
from pathlib import Path
from unittest.mock import patch

from packdelta.cli import main
from packdelta.compare import compare
from packdelta.inventory import Collector, scan
from packdelta.model import Limits, PackError
from packdelta.paths import matches
from packdelta.policy import Policy, check


class ArtifactTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def zip(self, name, entries):
        path = self.root / name
        with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore", UserWarning)
                for entry, content in entries:
                    archive.writestr(entry, content)
        return path

    def tar(self, name, entries, mode="w:gz"):
        path = self.root / name
        with tarfile.open(path, mode) as archive:
            for entry, content in entries:
                info = tarfile.TarInfo(entry)
                info.size = len(content)
                archive.addfile(info, io.BytesIO(content))
        return path

    def directory(self, name, entries):
        root = self.root / name
        root.mkdir()
        for entry, content in entries:
            path = root / entry
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(content)
        return root

    def invoke(self, *args):
        stdout, stderr = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            code = main(list(map(str, args)))
        return code, stdout.getvalue(), stderr.getvalue()

    def test_inventory_sorted_and_lengths(self):
        path = self.zip("app.zip", [("z.txt", b"123"), ("a.txt", b"")])
        inv = scan(path)
        self.assertEqual([entry.path for entry in inv.files], ["a.txt", "z.txt"])
        self.assertEqual(inv.bytes, 3)
        self.assertEqual(inv.archive_bytes, path.stat().st_size)
        self.assertEqual(inv.files[0].sha256, "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855")

    def test_zip_tar_directory_equivalence(self):
        entries = [("a.txt", b"one"), ("nested/b.txt", b"two")]
        one = scan(self.zip("app.whl", entries))
        two = scan(self.tar("app.tgz", entries))
        three = scan(self.directory("app", entries))
        self.assertEqual(compare(one, two), [])
        self.assertEqual(compare(two, three), [])

    def test_tar_formats(self):
        for ext, mode in [(".tar", "w"), (".tbz2", "w:bz2"), (".txz", "w:xz")]:
            with self.subTest(ext=ext):
                result = scan(self.tar("app" + ext, [("hello", b"hello")], mode))
                self.assertEqual(result.bytes, 5)

    def test_diff_same_size_content_and_added_removed(self):
        before = scan(self.zip("a.zip", [("old", b"abc"), ("same", b"one"), ("keep", b"x")]))
        after = scan(self.zip("b.zip", [("same", b"two"), ("new", b"xyz"), ("keep", b"x")]))
        self.assertEqual([(c.path, c.status, c.delta) for c in compare(before, after)],
                         [("new", "added", 3), ("old", "removed", -3), ("same", "modified", 0)])

    def test_executable_change(self):
        one = zipfile.ZipInfo("run")
        one.create_system = 3
        one.external_attr = (stat.S_IFREG | 0o644) << 16
        two = zipfile.ZipInfo("run")
        two.create_system = 3
        two.external_attr = (stat.S_IFREG | 0o755) << 16
        before = scan(self.zip("a.zip", [(one, b"run")]))
        after = scan(self.zip("b.zip", [(two, b"run")]))
        self.assertEqual(compare(before, after)[0].status, "mode")

    def test_strip_components(self):
        before = scan(self.zip("a.zip", [("old/", b""), ("old/file", b"x")]), strip=1)
        after = scan(self.tar("b.tgz", [("package/file", b"x")]), strip=1)
        self.assertEqual(compare(before, after), [])
        with self.assertRaises(PackError):
            scan(self.zip("b.zip", [("one", b"x")]), strip=1)

    def test_strip_collision(self):
        with self.assertRaises(PackError):
            scan(self.zip("a.zip", [("first/file", b"a"), ("second/file", b"b")]), strip=1)

    def test_invalid_paths(self):
        for name in ("../oops", "/absolute", "C:/drive", "a/../../oops", "a//b", "a/./b", "a\x1bname"):
            with self.subTest(name=name), self.assertRaises(PackError):
                scan(self.zip("bad.zip", [(name, b"x")]))

    def test_raw_zip_backslash(self):
        path = self.zip("bad.zip", [("a/oops", b"x")])
        path.write_bytes(path.read_bytes().replace(b"a/oops", b"a\\oops"))
        with self.assertRaises(PackError):
            scan(path)

    def test_duplicate_and_case_conflict(self):
        for paths in [("same", "same"), ("A", "a"), ("a", "a/b"), ("A/x", "a/y"), ("e\u0301", "é")]:
            with self.subTest(paths=paths), self.assertRaises(PackError):
                scan(self.zip("bad.zip", [(p, b"x") for p in paths]))

    def test_links_in_zip_and_tar(self):
        link = zipfile.ZipInfo("link")
        link.create_system = 3
        link.external_attr = (stat.S_IFLNK | 0o777) << 16
        with self.assertRaises(PackError):
            scan(self.zip("link.zip", [(link, b"other")]))
        path = self.root / "link.tar"
        for kind in (tarfile.SYMTYPE, tarfile.LNKTYPE, tarfile.FIFOTYPE):
            with tarfile.open(path, "w") as archive:
                member = tarfile.TarInfo("link")
                member.type = kind
                member.linkname = "target"
                archive.addfile(member)
            with self.assertRaises(PackError):
                scan(path)

    def test_directory_link(self):
        directory = self.directory("input", [("file", b"x")])
        try:
            (directory / "link").symlink_to(directory / "file")
        except OSError:
            self.skipTest("symbolic links unavailable")
        with self.assertRaises(PackError):
            scan(directory)

    def test_directory_replacement_during_walk(self):
        root = self.directory("input-race", [("nested/original", b"old")])
        replacement = self.directory("replacement-dir", [("other", b"new")])
        displaced = self.root / "displaced"
        original_member = Collector.member

        def swap(collector, raw, directory, *args, **kwargs):
            result = original_member(collector, raw, directory, *args, **kwargs)
            if raw == "nested" and directory:
                (root / "nested").rename(displaced)
                replacement.rename(root / "nested")
            return result

        with patch.object(Collector, "member", swap):
            with self.assertRaisesRegex(PackError, "directory changed"):
                scan(root)

    def test_directory_symlink_swap_during_walk(self):
        from packdelta.inventory import DIR_FD_SCAN
        if not DIR_FD_SCAN:
            self.skipTest("descriptor-relative traversal unavailable")
        root = self.directory("input-link-race", [("nested/original", b"old")])
        outside = self.directory("outside", [("unrelated", b"outside")])
        displaced = self.root / "displaced-link"
        original_member = Collector.member
        seen = []

        def swap(collector, raw, directory, *args, **kwargs):
            seen.append(raw)
            result = original_member(collector, raw, directory, *args, **kwargs)
            if raw == "nested" and directory:
                (root / "nested").rename(displaced)
                (root / "nested").symlink_to(outside, target_is_directory=True)
            return result

        with patch.object(Collector, "member", swap):
            with self.assertRaises(PackError):
                scan(root)
        self.assertEqual(seen, ["nested"])

    def test_limits(self):
        path = self.zip("a.zip", [("a", b"123"), ("b", b"456")])
        for limits in (Limits(entries=1), Limits(file_bytes=2), Limits(total_bytes=5), Limits(archive_bytes=1)):
            with self.subTest(limits=limits), self.assertRaises(PackError):
                scan(path, limits=limits)

    def test_truncated_and_corrupt_inputs(self):
        path = self.root / "bad.zip"
        path.write_bytes(b"not a zip")
        with self.assertRaises(PackError):
            scan(path)
        path = self.root / "bad.tar"
        path.write_bytes(b"not a tar")
        with self.assertRaises(PackError):
            scan(path)

    def test_tar_invalid_header_after_file(self):
        path = self.tar("bad.tar", [("a", b"x"), ("b", b"y")], "w")
        data = bytearray(path.read_bytes())
        data[1024] = ord("x")
        path.write_bytes(data)
        with self.assertRaises(PackError):
            scan(path)

    def test_tar_extended_header_limit(self):
        path = self.root / "bad.tar"
        with tarfile.open(path, "w") as archive:
            info = tarfile.TarInfo("x")
            info.pax_headers = {"note": "x" * 70_000}
            archive.addfile(info, io.BytesIO())
        with self.assertRaises(PackError):
            scan(path)

    def test_zip_crc(self):
        path = self.root / "crc.zip"
        with zipfile.ZipFile(path, "w") as archive:
            archive.writestr("a", b"original content")
        path.write_bytes(path.read_bytes().replace(b"original content", b"tampered content"))
        with self.assertRaises(PackError):
            scan(path)

    def test_zip_directory_with_payload_rejected(self):
        path = self.zip("directory-data.zip", [("folder/", b"unexpected"), ("folder/a", b"x")])
        code, out, err = self.invoke("inspect", path, "--format", "json")
        self.assertEqual(code, 2)
        self.assertEqual(out, "")
        self.assertIn("invalid directory metadata", err)
        good = self.zip("empty-directory.zip", [("folder/", b""), ("folder/a", b"x")])
        self.assertEqual(scan(good).bytes, 1)

    def test_tar_truncated_compression_trailer(self):
        # The TAR end marker occurs well before the compressed stream ends.
        # A large padding region forces the reader to reach EOF explicitly.
        raw = self.tar("raw.tar", [("a", b"x")], "w").read_bytes() + b"\0" * (128 * 1024)
        compressed = gzip.compress(raw)
        valid = self.root / "valid.tgz"
        valid.write_bytes(compressed)
        self.assertEqual(scan(valid).bytes, 1)
        for suffix in (compressed[:-4], compressed[:-8] + bytes([compressed[-8] ^ 1]) + compressed[-7:]):
            with self.subTest(length=len(suffix)):
                bad = self.root / "broken.tgz"
                bad.write_bytes(suffix)
                code, out, err = self.invoke("inspect", bad, "--format", "json")
                self.assertEqual(code, 2, err)
                self.assertEqual(out, "")

    def test_tar_archive_replacement_during_open(self):
        path = self.tar("old.tar", [("a", b"x")], "w")
        replacement = self.tar("replacement.tar", [("b", b"longer")], "w")
        real_open = os.open
        def replaced(name, flags, *args, **kwargs):
            if Path(name) == path:
                os.replace(replacement, path)
            return real_open(name, flags, *args, **kwargs)
        # Ensure the replacement differs even on filesystems with coarse timestamps.
        with replacement.open("ab") as stream:
            stream.write(b"\0" * 512)
        with patch("packdelta.inventory.os.open", side_effect=replaced):
            with self.assertRaisesRegex(PackError, "archive changed during open"):
                scan(path)

    def test_sensitive_paths(self):
        artifact = scan(self.zip("app.zip", [(".env", b"x"), ("folder/.ENV.PROD", b"x"),
                                             (".env.example", b"x"), ("id_rsa", b"x"), ("app.txt", b"x")]))
        findings = check(artifact, Policy())
        self.assertEqual({f.path for f in findings}, {".env", "folder/.ENV.PROD", "id_rsa"})
        self.assertEqual(check(artifact, Policy(deny_sensitive_paths=False)), [])
        permitted = check(artifact, Policy(allow_sensitive=("**/id_rsa",)))
        self.assertNotIn("id_rsa", {f.path for f in permitted})

    def test_nested_globs(self):
        self.assertTrue(matches("LICENSE", "**/LICENSE*"))
        self.assertTrue(matches("app/config/prod.json", "app/**/prod.json"))
        self.assertFalse(matches("app/config/prod.json", "app/*.json"))
        self.assertFalse(matches("app/x", "app/**/*.json"))

    def test_policy_budgets_and_patterns(self):
        old = scan(self.zip("old.zip", [("README.md", b"x")]))
        new = scan(self.zip("new.zip", [("README.md", b"x"), ("test/a", b"12345")]))
        policy = Policy(max_expanded_bytes=4, max_file_bytes=3, max_archive_bytes=1,
                        max_growth_bytes=2, require=("LICENSE*", "README.md"), forbid=("test/**",))
        self.assertEqual({f.rule for f in check(new, policy, old)},
                         {"max_expanded_bytes", "max_file_bytes", "max_archive_bytes",
                          "max_growth_bytes", "require", "forbid"})

    def test_missing_baseline_and_archive_budget(self):
        directory = scan(self.directory("input", [("a", b"x")]))
        for policy in (Policy(max_growth_bytes=0), Policy(max_archive_bytes=1)):
            with self.assertRaises(PackError):
                check(directory, policy)

    def test_policy_json_validation(self):
        path = self.root / "policy.json"
        for data in ('{"max_file_bytes": true}', '{"typo": 1}', '{"require": "/x"}',
                     '{"forbid": ["../x"]}', '{"max_growth_bytes": -1}', '{"require": [], "require": []}',
                     '{"deny_sensitive_paths": 0}', '[]', 'bad'):
            with self.subTest(data=data), self.assertRaises(PackError):
                path.write_text(data)
                Policy.load(path)

    def test_policy_json_success(self):
        path = self.root / "policy.json"
        path.write_text('{"require": ["LICENSE*"], "max_file_bytes": 4096}')
        policy = Policy.load(path)
        self.assertEqual(policy.require, ("LICENSE*",))
        self.assertEqual(policy.max_file_bytes, 4096)

    def test_cli_json_full_and_exit_code(self):
        old = self.zip("a.zip", [("a", b"x")])
        new = self.zip("b.zip", [("b", b"x"), (".env", b"secret-value")])
        code, output, _ = self.invoke("inspect", new, "--format", "json", "--limit", 1)
        self.assertEqual(code, 0)
        self.assertEqual(len(json.loads(output)["artifact"]["files"]), 2)
        code, output, _ = self.invoke("diff", old, new, "--fail-on-change", "--format", "json")
        self.assertEqual(code, 1)
        self.assertEqual(json.loads(output)["counts"]["added"], 2)
        self.assertEqual(json.loads(output)["archive_delta_bytes"], new.stat().st_size - old.stat().st_size)
        code, output, _ = self.invoke("check", new, "--format", "json")
        self.assertEqual(code, 1)
        self.assertFalse(json.loads(output)["passed"])
        self.assertNotIn("secret-value", output)
        code, _, error = self.invoke("inspect", self.root / "missing.zip")
        self.assertEqual(code, 2)
        self.assertIn("packdelta:", error)

    def test_streamed_json_matches_existing_render(self):
        from packdelta.render import render, write_report

        class Output:
            def __init__(self):
                self.chunks = []

            def write(self, text):
                self.chunks.append(text)

        data = {"entries": [{"path": f"файл/{i}", "sha256": "a" * 64}
                            for i in range(5000)]}
        out = Output()
        write_report(data, "json", 1, out)
        self.assertEqual("".join(out.chunks), render(data, "json", 1) + "\n")
        self.assertGreater(len(out.chunks), 2)
        self.assertLess(max(map(len, out.chunks)), 70000)
        archive = self.zip("stream.zip", [("a", b"x")])
        code, stdout, stderr = self.invoke("inspect", archive, "--format", "json")
        self.assertEqual(code, 0, stderr)
        self.assertEqual(stdout, render(json.loads(stdout), "json", 50) + "\n")

    def test_cli_html_escaped(self):
        path = self.zip("a.zip", [("<img src=x onerror=alert(1)>", b"data")])
        code, output, _ = self.invoke("inspect", path, "--format", "html")
        self.assertEqual(code, 0)
        self.assertNotIn("<img src", output)
        self.assertIn("&lt;img", output)

    def test_cli_markdown_escaped(self):
        path = self.zip("a.zip", [("a|b[link]", b"data")])
        code, output, _ = self.invoke("inspect", path, "--format", "markdown")
        self.assertEqual(code, 0)
        self.assertIn("a&#124;b&#91;link&#93;", output)

    def test_no_changes_default_exit(self):
        path = self.zip("a.zip", [("a", b"x")])
        self.assertEqual(self.invoke("diff", path, path, "--fail-on-change")[0], 0)

    def test_empty_directory(self):
        path = self.directory("empty", [])
        self.assertEqual(scan(path).bytes, 0)
        self.assertEqual(self.invoke("inspect", path)[0], 0)


if __name__ == "__main__":
    unittest.main()
