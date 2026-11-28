import hashlib
import os
import re
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.request import Request, urlopen

RELEASES = "https://github.com/Onmaynec/packdelta/releases/download"


def download(url, maximum):
    request = Request(url, headers={"User-Agent": "packdelta-action"})
    with urlopen(request, timeout=30) as response:
        data = response.read(maximum + 1)
    if len(data) > maximum:
        raise ValueError("превышен допустимый размер файла релиза")
    return data


def fetch_app(version, fetch=download):
    if len(version) > 64 or not re.fullmatch(r"v[0-9]+\.[0-9]+\.[0-9]+", version):
        raise ValueError("ожидается версия вида v0.6.0")
    base = f"{RELEASES}/{version}"
    name = f"packdelta-{version[1:]}.pyz"
    sums = fetch(f"{base}/SHA256SUMS.txt", 64 * 1024).decode("ascii")
    digests = []
    for line in sums.splitlines():
        parts = line.split(maxsplit=1)
        if len(parts) == 2 and parts[1] == name:
            digests.append(parts[0])
    if len(digests) != 1 or not re.fullmatch(r"[0-9a-f]{64}", digests[0]):
        raise ValueError("отсутствует однозначная контрольная сумма zipapp")
    data = fetch(f"{base}/{name}", 5 * 1024**2)
    if hashlib.sha256(data).hexdigest() != digests[0]:
        raise ValueError("контрольная сумма zipapp не совпадает")
    return data


def run_check(env, fetch=download):
    artifact = env.get("PACKDELTA_ARTIFACT", "")
    if not artifact:
        raise ValueError("не указан путь к сборке")
    version = env.get("PACKDELTA_VERSION", "v0.6.0")
    inventory = env.get("PACKDELTA_INVENTORY_OUTPUT", "")
    if inventory and any(c in inventory for c in ("\r", "\n")):
        raise ValueError("недопустимый путь файла списка")
    with TemporaryDirectory(prefix="packdelta-") as temp:
        app = Path(temp) / "packdelta.pyz"
        app.write_bytes(fetch_app(version, fetch))
        command = [
            sys.executable, str(app), "check", "--format", "markdown",
            "--strip-components=" + env.get("PACKDELTA_STRIP", "0"),
            "--strip-baseline=" + env.get("PACKDELTA_STRIP_BASELINE", "0"),
        ]
        for option, key in (("policy", "PACKDELTA_POLICY"), ("baseline", "PACKDELTA_BASELINE")):
            if env.get(key):
                command.append(f"--{option}={env[key]}")
        if inventory:
            command.append("--save-inventory=" + inventory)
        command.extend(["--", artifact])
        return subprocess.run(command, capture_output=True, encoding="utf-8", errors="replace",
                              env={**os.environ, "PYTHONIOENCODING": "utf-8"})


def append(path, content):
    if path:
        with open(path, "a", encoding="utf-8") as stream:
            stream.write(content)


def main(env=None, fetch=download):
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="backslashreplace")
        except (AttributeError, ValueError):
            pass
    env = os.environ if env is None else env
    try:
        result = run_check(env, fetch)
        code = result.returncode
        if result.stdout:
            append(env.get("GITHUB_STEP_SUMMARY"), result.stdout.rstrip() + "\n")
        if result.stderr:
            for line in result.stderr.splitlines():
                print("packdelta: " + line, file=sys.stderr)
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        code = 2
        print(f"Packdelta: {str(exc)!r}", file=sys.stderr)
    if code < 0:
        code = 2
    append(env.get("GITHUB_OUTPUT"), f"passed={str(code == 0).lower()}\nexit-code={code}\n")
    inventory = env.get("PACKDELTA_INVENTORY_OUTPUT", "")
    if code == 0 and inventory:
        append(env.get("GITHUB_OUTPUT"), f"inventory={inventory}\n")
    print("Проверка пройдена." if code == 0 else f"Проверка завершилась с кодом {code}.")
    return code


if __name__ == "__main__":
    raise SystemExit(main())
