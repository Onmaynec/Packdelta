from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

root = Path("demo")
root.mkdir(exist_ok=True)

before = {
    "app/LICENSE": b"MIT",
    "app/README.md": b"Release one\n",
    "app/bin/engine": b"a" * (240 * 1024),
    "app/assets/theme.css": b"body{color:black}",
    "app/assets/old-logo.svg": b"x" * 2048,
}
after = {
    "app/LICENSE": b"MIT",
    "app/README.md": b"Release two\n",
    "app/bin/engine": b"b" * (270 * 1024),
    "app/assets/theme.css": b"body{color:white}",
    "app/assets/background.png": b"c" * (3 * 1024**2),
    "app/.env": b"DEMO_PLACEHOLDER=not-a-secret\n",
}
for name, files in (("app-v1.zip", before), ("app-v2.zip", after)):
    with ZipFile(root / name, "w", compression=ZIP_DEFLATED) as archive:
        for path, content in files.items():
            archive.writestr(path, content)
