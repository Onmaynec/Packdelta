import base64
import copy
import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from jsonschema import Draft202012Validator

from test_release_06 import ROOT, invoke, make_zip
from test_release_07 import packed_zip
from test_release_08 import metadata_zip
from zipfile import ZIP_DEFLATED

SCHEMA = ROOT / "schemas" / "report-v1.schema.json"
EXAMPLES = ROOT / "schemas" / "examples"


def make_wheel(path, version, broken=False):
    root = f"demo-{version}.dist-info"
    record = root + "/RECORD"
    files = {
        "demo/__init__.py": b"demo",
        root + "/METADATA": f"Metadata-Version: 2.4\nName: demo\nVersion: {version}\nRequires-Python: >=3.10\nRequires-Dist: sample>={version}\n\n".encode(),
        root + "/WHEEL": b"Wheel-Version: 1.0\nRoot-Is-Purelib: true\nTag: py3-none-any\n\n",
    }
    rows = []
    for name, data in sorted(files.items()):
        digest = base64.urlsafe_b64encode(hashlib.sha256(data).digest()).decode().rstrip("=")
        rows.append(f"{name},sha256={digest},{len(data)}\n")
    files[record] = ("".join(rows) + record + ",,\n").encode()
    if broken:
        files["demo/__init__.py"] = b"changed"
    return make_zip(path, files)


def reports(root):
    old = make_zip(root / "old.zip", {"a.txt": b"old", "src/logo": b"image", "keep": b"same"})
    new = make_zip(root / "new.zip", {"a.txt": b"new", "assets/logo": b"image", "keep": b"same", "extra": b"same"})
    def report(*args, code=0):
        actual, out, err = invoke(*args, "--format", "json")
        if actual != code:
            raise AssertionError(f"{args}: {actual} != {code}: {err}")
        return json.loads(out)

    yield "inspect", report("inspect", old)
    yield "inspect-filtered", report("inspect", new, "--include", "assets/**")
    saved = root / "old.json"
    saved.write_text(json.dumps(report("inspect", old)), encoding="utf-8")
    yield "diff", report("diff", saved, new)
    yield "diff-renames", report("diff", old, new, "--detect-renames", "--fail-on-change", code=1)
    yield "diff-groups", report("diff", old, new, "--group-by", 1, "--detect-renames")
    yield "diff-summary", report("diff", old, new, "--summary-only", "--include", "assets/**", "--detect-renames")
    yield "check-pass", report("check", old)
    policy = root / "policy.json"
    policy.write_text('{"max_expanded_bytes": 0, "max_duplicate_files": 0, "require":["LICENSE"]}', encoding="utf-8")
    yield "check-fail", report("check", new, "--policy", policy, code=1)
    yield "duplicates", report("duplicates", new, "--fail-on-duplicates", code=1)
    yield "duplicates-filtered", report("duplicates", new, "--exclude", "assets/**")
    yield "validate-inventory", report("validate-inventory", saved)
    npm_old = make_zip(root / "npm-old.zip", {"package.json": b'{"name":"demo","version":"1.0","dependencies":{"sample":"^1"}}'})
    npm_new = make_zip(root / "npm-new.zip", {"package.json": b'{"name":"demo","version":"2.0","dependencies":{"sample":"^2"}}'})
    yield "metadata-npm", report("metadata", npm_old)
    yield "metadata-diff-npm", report("metadata-diff", npm_old, npm_new, "--fail-on-change", code=1)
    wheel_old = make_wheel(root / "demo-1.0-py3-none-any.whl", "1.0")
    wheel_new = make_wheel(root / "demo-2.0-py3-none-any.whl", "2.0")
    invalid = make_wheel(root / "broken.whl", "1.0", broken=True)
    yield "metadata-wheel", report("metadata", wheel_old)
    yield "metadata-diff-wheel", report("metadata-diff", wheel_old, wheel_new)
    yield "verify-wheel", report("verify-wheel", wheel_old)
    yield "verify-wheel-fail", report("verify-wheel", invalid, code=1)
    packed_old = packed_zip(root / "stored.zip", {"empty": b"", "src/a": b"abc"})
    packed_new = packed_zip(root / "deflated.zip", {"empty": b"", "src/a": b"abcd"}, compression=ZIP_DEFLATED)
    yield "compression", report("compression", packed_old)
    yield "compression-summary", report("compression", packed_old, "--include", "src/**", "--summary-only")
    yield "diff-compressed", report("diff", packed_old, packed_new, "--compressed", "--fail-on-change", code=1)
    yield "diff-compressed-groups", report("diff", packed_old, packed_new, "--compressed", "--group-by", 1)
    yield "diff-compressed-summary", report("diff", packed_old, packed_new, "--compressed", "--summary-only", "--exclude", "empty")
    meta_old = metadata_zip(root / "meta-old.zip", [("src/a", b"a", {}), ("src/b", b"b", {})], comment=b"old")
    meta_new = metadata_zip(root / "meta-new.zip", [("src/b", b"b", {}), ("src/a", b"a", {"timestamp": (2026, 2, 1, 0, 0, 0)})], comment=b"new")
    yield "diff-zip-metadata", report("diff", meta_old, meta_new, "--zip-metadata", "--fail-on-change", code=1)
    yield "diff-zip-metadata-groups", report("diff", meta_old, meta_new, "--zip-metadata", "--compressed", "--group-by", 1)
    yield "diff-zip-metadata-summary", report("diff", meta_old, meta_new, "--zip-metadata", "--summary-only", "--include", "src/**")
    policy.write_text('{"max_compressed_bytes":1,"max_non_file_bytes":0,"path_budgets":[{"pattern":"src/**","max_compressed_bytes":0}]}', encoding="utf-8")
    output = root / "packed-check.json"
    checked = report("check", packed_old, "--policy", policy, "--save-report", output, code=1)
    assert checked == json.loads(output.read_text(encoding="utf-8"))
    yield "check-compressed-fail", checked
    yield "validate-policy", report("validate-policy", policy)
    artifacts = root / "release"
    artifacts.mkdir()
    (artifacts / "a.bin").write_bytes(b"first")
    (artifacts / "b.bin").write_bytes(b"second")
    manifest = root / "release.json"
    yield "manifest", report("manifest", artifacts, "b.bin", "a.bin", "--output", manifest)
    yield "verify-manifest", report("verify-manifest", artifacts, manifest)
    (artifacts / "a.bin").write_bytes(b"modified")
    yield "verify-manifest-fail", report("verify-manifest", artifacts, manifest, "a.bin", "extra", code=1)
    (artifacts / "c.bin").write_bytes(b"added")
    after = root / "release-after.json"
    report("manifest", artifacts, "a.bin", "c.bin", "--output", after)
    yield "manifest-diff", report("manifest-diff", manifest, after, "--fail-on-change", code=1)
    yield "manifest-diff-summary", report("manifest-diff", manifest, after, "--summary-only")


class JSONContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
        Draft202012Validator.check_schema(schema)
        cls.validator = Draft202012Validator(schema)

    def test_real_reports_and_published_examples(self):
        with tempfile.TemporaryDirectory() as directory:
            names = set()
            for name, report in reports(Path(directory)):
                with self.subTest(report=name):
                    self.validator.validate(report)
                    example = EXAMPLES / (name + ".json")
                    self.assertEqual(report, json.loads(example.read_text(encoding="utf-8")))
                    names.add(example.name)
            self.assertEqual(names, {file.name for file in EXAMPLES.glob("*.json")})

    def test_contract_rejects_wrong_shapes(self):
        def example(name):
            return json.loads((EXAMPLES / (name + ".json")).read_text(encoding="utf-8"))

        inspection = example("inspect")
        invalid = []
        bad = copy.deepcopy(inspection)
        bad["schema_version"] = 2
        invalid.append(bad)
        bad = copy.deepcopy(inspection)
        bad["artifact"]["files"][0]["sha256"] = "invalid"
        invalid.append(bad)
        bad = copy.deepcopy(inspection)
        bad["artifact"]["file_count"] = -1
        invalid.append(bad)
        bad = example("diff-summary")
        bad["changes"] = []
        invalid.append(bad)
        bad = example("diff-renames")
        next(c for c in bad["changes"] if c["status"] == "renamed")["before"] = None
        invalid.append(bad)
        bad = example("check-fail")
        del bad["findings"][0]["unit"]
        invalid.append(bad)
        bad = example("metadata-wheel")
        bad["package"]["tags"] = []
        invalid.append(bad)
        bad = example("diff-compressed-summary")
        bad["compression"]["changes"] = []
        invalid.append(bad)
        bad = example("compression-summary")
        bad["files"] = []
        invalid.append(bad)
        bad = example("compression")
        bad["files"][0]["compressed_bytes"] = -1
        invalid.append(bad)
        bad = example("manifest")
        bad["files"][0]["sha256"] = "bad"
        invalid.append(bad)
        bad = example("verify-manifest-fail")
        del next(f for f in bad["findings"] if f["rule"] == "manifest_hash")["actual_sha256"]
        invalid.append(bad)
        bad = example("diff-zip-metadata")
        bad["zip_metadata"]["changes"][0]["fields"] = []
        invalid.append(bad)
        bad = example("diff-zip-metadata-summary")
        bad["zip_metadata"]["changes"] = []
        invalid.append(bad)
        bad = example("diff-zip-metadata")
        del bad["zip_metadata"]["changes"][0]["before"]["timestamp"]
        invalid.append(bad)
        bad = example("manifest-diff-summary")
        bad["entries"] = []
        invalid.append(bad)
        bad = example("manifest-diff")
        del bad["entries"]
        invalid.append(bad)
        bad = example("manifest-diff")
        next(e for e in bad["entries"] if e["status"] == "added")["before"] = next(
            e["after"] for e in bad["entries"] if e["status"] == "added")
        invalid.append(bad)
        for i, bad in enumerate(invalid):
            with self.subTest(case=i):
                self.assertFalse(self.validator.is_valid(bad))

    def test_additive_fields(self):
        report = json.loads((EXAMPLES / "inspect.json").read_text(encoding="utf-8"))
        report["future"] = {"value": True}
        report["artifact"]["files"][0]["future"] = 1
        self.validator.validate(report)

    def test_legacy_inventory(self):
        path = ROOT / "tests" / "fixtures" / "inspect-v0.2.1.json"
        self.validator.validate(json.loads(path.read_text(encoding="utf-8")))
        code, out, err = invoke("validate-inventory", path, "--format", "json")
        self.assertEqual(code, 0, err)
        self.validator.validate(json.loads(out))
        with tempfile.TemporaryDirectory() as directory:
            artifact = make_zip(Path(directory) / "legacy.zip", {"README.md": b"hello\n", "src/main.py": b"x = 1\n"})
            code, out, err = invoke("diff", path, artifact, "--detect-renames", "--fail-on-change", "--format", "json")
            self.assertEqual(code, 0, err)
            report = json.loads(out)
            self.validator.validate(report)
            self.assertEqual(report["counts"], dict.fromkeys(("added", "removed", "modified", "mode", "renamed"), 0))


if __name__ == "__main__":
    unittest.main()
