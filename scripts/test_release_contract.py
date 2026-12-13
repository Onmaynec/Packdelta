"""Verify clean release packages and the compatibility contract without network."""
import email
import hashlib
import json
import re
import subprocess
import sys
import tempfile
import tomllib
import venv
from pathlib import Path
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from packdelta import __version__


def run(*args, expected=0, **kwargs):
    result = subprocess.run([str(a) for a in args], capture_output=True, text=True, encoding="utf-8", **kwargs)
    if result.returncode != expected:
        raise RuntimeError(f"exit {result.returncode} != {expected}: {args}\n{result.stderr}")
    return result.stdout.strip()


def check_versions():
    data = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    project = data["project"]
    assert project["version"] == __version__
    assert project["dependencies"] == []
    action = (ROOT / "action.yml").read_text(encoding="utf-8")
    released = re.search(r"(?m)^    default: (v\d+\.\d+\.\d+)$", action).group(1)
    fallback = re.search(r'PACKDELTA_VERSION", "(v\d+\.\d+\.\d+)"', (ROOT / "scripts/action_check.py").read_text(encoding="utf-8")).group(1)
    assert fallback == released
    # Stable versions must have all references updated; a dev package intentionally uses the previous released Action.
    if re.fullmatch(r"\d+\.\d+\.\d+", __version__):
        assert released == "v" + __version__
    else:
        assert re.fullmatch(r"\d+\.\d+\.\d+\.dev\d+", __version__)
        assert tuple(map(int, released[1:].split("."))) < tuple(map(int, __version__.split(".")[:3]))
    assert (ROOT / "docs" / "releases" / (released + ".md")).is_file()
    for path in [ROOT / "README.md", ROOT / "docs/github-action.md", *ROOT.glob("examples/*.yml")]:
        text = path.read_text(encoding="utf-8")
        for version in re.findall(r"Onmaynec/packdelta@(v\d+\.\d+\.\d+)", text, flags=re.I):
            assert version == released, path
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert f"packdelta-{released[1:]}.pyz" in readme
    assert f"packdelta-{released[1:]}-py3-none-any.whl" in readme
    return released


def check_package():
    released = check_versions()
    dist = ROOT / "dist"
    app = dist / f"packdelta-{__version__}.pyz"
    wheel = dist / f"packdelta-{__version__}-py3-none-any.whl"
    source = {"packdelta/" + p.name for p in (ROOT / "src/packdelta").glob("*.py")}
    with ZipFile(app) as archive:
        assert len(archive.namelist()) == len(set(archive.namelist()))
        assert set(archive.namelist()) == source | {"LICENSE", "__main__.py"}
        for path in source:
            assert archive.read(path) == (ROOT / "src" / path).read_bytes()
    prefix = f"packdelta-{__version__}.dist-info/"
    with ZipFile(wheel) as archive:
        names = archive.namelist()
        assert len(names) == len(set(names))
        assert source <= set(names)
        assert all(name in source or name.startswith(prefix) for name in names), names
        for path in source:
            assert archive.read(path) == (ROOT / "src" / path).read_bytes()
        meta = email.message_from_bytes(archive.read(prefix + "METADATA"))
        assert meta["Version"] == __version__
        assert meta.get_all("Requires-Dist", []) == []
        assert "packdelta = packdelta.cli:main" in archive.read(prefix + "entry_points.txt").decode()
        assert "RECORD" in {name.removeprefix(prefix) for name in names}
    sums = {}
    for line in (dist / "SHA256SUMS.txt").read_text(encoding="utf-8").splitlines():
        digest, name = line.split(maxsplit=1)
        assert name not in sums
        sums[name] = digest
    assert sums == {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in (app, wheel)}
    manifest = dist / "release-manifest.json"
    expected_names = {app.name, wheel.name, "SHA256SUMS.txt"}
    manifest_data = json.loads(manifest.read_text(encoding="utf-8"))
    assert {entry["path"] for entry in manifest_data["files"]} == expected_names
    manifest_report = json.loads(run(sys.executable, app, "verify-manifest", dist,
                                     manifest, *sorted(expected_names), "--format", "json"))
    assert manifest_report["passed"]
    with tempfile.TemporaryDirectory() as tmp:
        temp = Path(tmp)
        env = temp / "venv"
        venv.EnvBuilder(with_pip=True).create(env)
        python = env / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")
        run(python, "-m", "pip", "install", "--no-index", "--no-deps", wheel, cwd=temp)
        module = (python, "-m", "packdelta")
        zipapp = (sys.executable, app)
        invalid_policy = temp / "invalid-policy.json"
        invalid_policy.write_text('{"max_file_bytes":true}', encoding="utf-8")
        original_manifest = ROOT / "tests/fixtures/manifest-v0.7.0.json"
        changed = json.loads(original_manifest.read_text(encoding="utf-8"))
        entry = changed["files"][0]
        entry["sha256"] = hashlib.sha256(b"changed content").hexdigest()
        changed_manifest = temp / "changed-manifest.json"
        changed_manifest.write_text(json.dumps(changed), encoding="utf-8")
        invalid_manifest = temp / "invalid-manifest.json"
        changed["file_count"] += 1
        invalid_manifest.write_text(json.dumps(changed), encoding="utf-8")
        sample = temp / "sample"
        sample.mkdir()
        (sample / "README.md").write_bytes(b"Packdelta\n")
        (sample / "LICENSE").write_bytes(b"MIT\n")
        bad_zip = temp / "directory-data.zip"
        with ZipFile(bad_zip, "w") as archive:
            archive.writestr("folder/", b"hidden data")
        results = []
        for command in (module, zipapp):
            assert run(*command, "--version", cwd=temp) == f"packdelta {__version__}"
            policy = ROOT / "tests/fixtures/policy-v0.2.1.json"
            report = json.loads(run(*command, "validate-policy", policy, "--format", "json", cwd=temp))
            assert report["valid"] and report["baseline_required"]
            manifest = ROOT / "tests/fixtures/manifest-v0.7.0.json"
            diff = json.loads(run(*command, "manifest-diff", manifest, manifest, "--fail-on-change",
                                  "--format", "json", cwd=temp))
            assert diff["counts"]["unchanged"] == 2
            assert run(*command, "validate-policy", invalid_policy, "--format", "json",
                       expected=2, cwd=temp) == ""
            assert run(*command, "manifest-diff", manifest, invalid_manifest, "--format", "json",
                       expected=2, cwd=temp) == ""
            changed_diff = json.loads(run(*command, "manifest-diff", manifest, changed_manifest,
                                          "--fail-on-change", "--format", "json", expected=1, cwd=temp))
            assert changed_diff["counts"]["modified"] == 1
            assert changed_diff["counts"]["unchanged"] == 1
            assert changed_diff["delta_bytes"] == 0
            compact = json.loads(run(*command, "manifest-diff", manifest, changed_manifest,
                                     "--summary-only", "--fail-on-change", "--format", "json",
                                     expected=1, cwd=temp))
            assert compact["counts"] == changed_diff["counts"] and "entries" not in compact
            assert json.loads(run(*command, "verify-wheel", wheel, "--format", "json", cwd=temp))["passed"]
            inventory = json.loads(run(*command, "inspect", sample, "--format", "json", cwd=temp))
            checked = json.loads(run(*command, "check", sample, "--format", "json", cwd=temp))
            assert checked["passed"]
            assert inventory["schema_version"] == 1
            assert inventory["artifact"]["file_count"] == 2
            assert run(*command, "inspect", bad_zip, "--format", "json", expected=2, cwd=temp) == ""
            results.append((inventory, checked))
        assert results[0] == results[1], "wheel and zipapp reports differ"
    print(f"Пакеты {__version__}, опубликованные примеры {released}: OK")


if __name__ == "__main__":
    check_package()
