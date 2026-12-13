"""Build release assets from a clean source snapshot and verify reproducibility."""
import argparse
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root / "src"))

from packdelta import __version__

EPOCH = "1767225600"


def sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def add(archive, name, data):
    info = ZipInfo(name, (2026, 1, 1, 0, 0, 0))
    info.compress_type = ZIP_DEFLATED
    info.create_system = 3
    info.external_attr = 0o100644 << 16
    archive.writestr(info, data)


def snapshot(source):
    source.mkdir()
    for name in ("README.md", "LICENSE", "pyproject.toml"):
        shutil.copyfile(root / name, source / name)
    package = source / "src" / "packdelta"
    package.mkdir(parents=True)
    for path in sorted((root / "src" / "packdelta").glob("*.py")):
        shutil.copyfile(path, package / path.name)


def build_once(work):
    work.mkdir()
    source = work / "source"
    snapshot(source)
    output = work / "assets"
    output.mkdir()
    app = output / f"packdelta-{__version__}.pyz"
    with ZipFile(app, "w") as archive:
        add(archive, "__main__.py", b"from packdelta.cli import main\nraise SystemExit(main())\n")
        for path in sorted((source / "src" / "packdelta").glob("*.py")):
            add(archive, "packdelta/" + path.name, path.read_bytes())
        add(archive, "LICENSE", (source / "LICENSE").read_bytes())
    env = {**os.environ, "SOURCE_DATE_EPOCH": EPOCH, "PYTHONHASHSEED": "0",
           "PYTHONUTF8": "1"}
    subprocess.run(
        [sys.executable, "-m", "pip", "wheel", "--no-index", "--no-deps",
         "--no-build-isolation", "--no-cache-dir", "--wheel-dir", str(output), str(source)],
        env=env, check=True,
    )
    wheel = output / f"packdelta-{__version__}-py3-none-any.whl"
    if list(output.glob("*.whl")) != [wheel]:
        raise SystemExit("expected exactly one pure Python wheel")
    sums = output / "SHA256SUMS.txt"
    sums.write_bytes("".join(f"{sha256(path)}  {path.name}\n"
                            for path in sorted((app, wheel))).encode("ascii"))
    manifest = output / "release-manifest.json"
    subprocess.run([sys.executable, str(app), "--version"], env=env, check=True)
    names = [app.name, wheel.name, sums.name]
    subprocess.run([sys.executable, str(app), "manifest", str(output), *names,
                    "--output", str(manifest)], env=env, check=True)
    subprocess.run([sys.executable, str(app), "verify-manifest", str(output),
                    str(manifest), *names], env=env, check=True)
    return [app, wheel, sums, manifest]


def build(output=None, verify=False):
    output = Path(output if output is not None else root / "dist").resolve()
    output.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".packdelta-build-", dir=output) as temp:
        first = build_once(Path(temp) / "first")
        if verify:
            second = build_once(Path(temp) / "second")
            a = {path.name: sha256(path) for path in first}
            b = {path.name: sha256(path) for path in second}
            if a != b:
                raise RuntimeError(f"release builds differ: {[name for name in a if a[name] != b.get(name)]}")
            print("Reproducibility: all four release assets match SHA-256")
        for path in first:
            os.replace(path, output / path.name)
    return [output / path.name for path in first]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=root / "dist")
    parser.add_argument("--verify-reproducible", action="store_true")
    args = parser.parse_args()
    build(args.output_dir, args.verify_reproducible)


if __name__ == "__main__":
    main()
