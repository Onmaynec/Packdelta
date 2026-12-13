"""Compare a published Packdelta zipapp with the candidate; verify rollback."""
import argparse
import hashlib
import io
import json
import os
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path
from zipfile import ZipFile

from action_check import fetch_app

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from packdelta import __version__


def invoke(app, *args, expected=0):
    result = subprocess.run(
        [sys.executable, str(app), *map(str, args), "--format", "json"],
        capture_output=True, encoding="utf-8", timeout=120,
        env={**os.environ, "PYTHONIOENCODING": "utf-8"},
    )
    if result.returncode != expected:
        raise RuntimeError(f"{app.name} {args}: {result.returncode} != {expected}: {result.stderr}")
    if expected == 2:
        if result.stdout or not result.stderr:
            raise RuntimeError("invalid-input contract changed")
        return None
    return json.loads(result.stdout)


def run(previous, candidate, wheel, root):
    old = root / "previous"
    new = root / "current"
    old.mkdir()
    new.mkdir()
    (old / "README.md").write_bytes(b"old")
    (new / "README.md").write_bytes(b"new")
    (new / "extra.bin").write_bytes(b"new file")
    archive = root / "sample.zip"
    with ZipFile(archive, "w") as output:
        output.writestr("README.md", b"new")
        output.writestr("extra.bin", b"new file")
    npm = root / "sample.tgz"
    package = b'{"name":"sample","version":"1.0.0","dependencies":{"demo":"^1.0.0"}}'
    with tarfile.open(npm, "w:gz") as output:
        info = tarfile.TarInfo("package/package.json")
        info.size = len(package)
        output.addfile(info, io.BytesIO(package))
    policy = root / "policy.json"
    policy.write_text('{"require":["README.md"],"max_file_bytes":3}', encoding="utf-8")
    invalid = root / "invalid.zip"
    invalid.write_bytes(b"not a zip")
    saved = root / "baseline.json"
    saved.write_text(json.dumps(invoke(previous, "inspect", old)), encoding="utf-8")
    manifest = root / "release.json"
    invoke(previous, "manifest", root, archive.name, npm.name, "--output", manifest)
    cases = [
        (0, ("inspect", old)), (0, ("inspect", new)),
        (0, ("inspect", archive)), (0, ("inspect", npm)),
        (0, ("inspect", previous)), (0, ("inspect", wheel)),
        (0, ("metadata", npm)), (0, ("metadata", wheel)),
        (0, ("verify-wheel", wheel)), (0, ("compression", archive)),
        (0, ("duplicates", archive)), (0, ("validate-inventory", saved)),
        (0, ("verify-manifest", root, manifest)),
        (1, ("diff", saved, new, "--fail-on-change")),
        (1, ("check", archive, "--baseline", saved, "--policy", policy)),
        (0, ("check", old, "--policy", policy)),
        (2, ("inspect", invalid)),
        (2, ("inspect", archive, "--max-member-bytes", 1)),
    ]
    for code, args in cases:
        before = invoke(previous, *args, expected=code)
        after = invoke(candidate, *args, expected=code)
        if before != after:
            raise RuntimeError(f"upgrade changed report: {args}")
        if invoke(previous, *args, expected=code) != before:
            raise RuntimeError(f"rollback changed report: {args}")
    print(f"Upgrade and rollback: {len(cases)} scenarios passed")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--previous", help="published tag, e.g. v0.8.0")
    source.add_argument("--previous-app", type=Path, help="local trusted zipapp")
    parser.add_argument("--previous-sha256")
    args = parser.parse_args()
    if bool(args.previous_app) != bool(args.previous_sha256):
        parser.error("--previous-app requires --previous-sha256; use both or neither")
    dist = ROOT / "dist"
    candidate = dist / f"packdelta-{__version__}.pyz"
    wheel = dist / f"packdelta-{__version__}-py3-none-any.whl"
    if not candidate.is_file() or not wheel.is_file():
        parser.error("build candidate packages first")
    if args.previous_app:
        data = args.previous_app.read_bytes()
        if hashlib.sha256(data).hexdigest() != args.previous_sha256.lower():
            raise ValueError("local previous zipapp SHA-256 mismatch")
    else:
        data = fetch_app(args.previous)
    with tempfile.TemporaryDirectory(prefix="packdelta-upgrade-") as directory:
        root = Path(directory)
        previous = root / "published.pyz"
        previous.write_bytes(data)
        run(previous, candidate, wheel, root)


if __name__ == "__main__":
    main()
