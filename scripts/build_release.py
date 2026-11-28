import hashlib
import subprocess
import sys
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root / "src"))

from packdelta import __version__


def add(archive, name, data):
    info = ZipInfo(name, (2026, 1, 1, 0, 0, 0))
    info.compress_type = ZIP_DEFLATED
    info.create_system = 3
    info.external_attr = 0o100644 << 16
    archive.writestr(info, data)


def build():
    output = root / "dist"
    output.mkdir(exist_ok=True)
    app = output / f"packdelta-{__version__}.pyz"
    with ZipFile(app, "w") as archive:
        add(archive, "__main__.py", b"from packdelta.cli import main\nraise SystemExit(main())\n")
        for path in sorted((root / "src" / "packdelta").glob("*.py")):
            add(archive, "packdelta/" + path.name, path.read_bytes())
        add(archive, "LICENSE", (root / "LICENSE").read_bytes())
    subprocess.run(
        [sys.executable, "-m", "pip", "wheel", "--no-deps", "--no-build-isolation", "--wheel-dir", str(output), str(root)],
        check=True,
    )
    wheels = list(output.glob(f"packdelta-{__version__}-*.whl"))
    if len(wheels) != 1:
        raise SystemExit("expected exactly one wheel for this version")
    files = [app, wheels[0]]
    (output / "SHA256SUMS.txt").write_text(
        "".join(f"{hashlib.sha256(path.read_bytes()).hexdigest()}  {path.name}\n" for path in sorted(files)),
        encoding="utf-8",
    )
    subprocess.run([sys.executable, str(app), "--version"], check=True)
    return files


if __name__ == "__main__":
    build()
