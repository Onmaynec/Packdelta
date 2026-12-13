import argparse
import json
import os
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from zipfile import ZIP_STORED, ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]


def make_archive(path, files, length, changed=False):
    payload = b"a" * length
    replacement = b"b" * length
    with ZipFile(path, "w", compression=ZIP_STORED) as archive:
        for index in range(files):
            member = ZipInfo(f"group-{index % 20:02}/file-{index:06}.bin", (2026, 1, 1, 0, 0, 0))
            archive.writestr(member, replacement if changed and index % 10 == 0 else payload)


def measure(arguments, runs, source, memory=False):
    durations = []
    env = {**os.environ, "PYTHONPATH": str(source), "PYTHONIOENCODING": "utf-8"}
    command = [sys.executable, "-m", "packdelta", *map(str, arguments)]
    for _ in range(runs):
        with tempfile.TemporaryFile() as output:
            start = time.perf_counter()
            subprocess.run(command, env=env, stdout=output, stderr=subprocess.PIPE, check=True)
            durations.append(time.perf_counter() - start)
            output_bytes = output.tell()
    report = {"median_seconds": round(statistics.median(durations), 4), "output_bytes": output_bytes}
    if memory:
        # Measure Python allocations separately; tracing overhead is not timed.
        wrapper = ("import sys,tracemalloc; tracemalloc.start(); "
                   "from packdelta.cli import main; code=main(sys.argv[1:]); "
                   "print('peak_python_bytes='+str(tracemalloc.get_traced_memory()[1]),file=sys.stderr); "
                   "raise SystemExit(code)")
        with tempfile.TemporaryFile() as output:
            measured = subprocess.run([sys.executable, "-c", wrapper, *map(str, arguments)],
                                      env=env, stdout=output, stderr=subprocess.PIPE, check=True)
        peaks = [line for line in measured.stderr.decode("utf-8").splitlines()
                 if line.startswith("peak_python_bytes=")]
        report["peak_python_bytes"] = int(peaks[-1].split("=", 1)[1])
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description="Измерение времени обработки воспроизводимых ZIP-сборок.")
    parser.add_argument("--files", type=int, default=10000)
    parser.add_argument("--bytes-per-file", type=int, default=1024)
    parser.add_argument("--runs", type=int, default=3)
    parser.add_argument("--baseline-src", type=Path)
    parser.add_argument("--measure-memory", action="store_true", help="пик Python-аллокаций; отдельный запуск")
    args = parser.parse_args(argv)
    if not (1 <= args.files <= 100000 and 1 <= args.bytes_per_file <= 1024**2 and
            args.files * args.bytes_per_file <= 512 * 1024**2 and 1 <= args.runs <= 10):
        parser.error("параметры вне допустимых пределов")
    with tempfile.TemporaryDirectory(prefix="packdelta-benchmark-") as temp:
        before, after = Path(temp) / "before.zip", Path(temp) / "after.zip"
        make_archive(before, args.files, args.bytes_per_file)
        make_archive(after, args.files, args.bytes_per_file, changed=True)
        scan = ["inspect", before, "--format", "json"]
        diff = ["diff", before, after, "--format", "json"]
        cases = {"inspect": scan, "diff": diff,
                 "summary": [*diff, "--summary-only"], "groups": [*diff, "--group-by", "1"]}
        report = {"files_per_archive": args.files, "bytes_per_file": args.bytes_per_file,
                  "changed_files": (args.files + 9) // 10, "runs": args.runs,
                  "current": {name: measure(command, args.runs, ROOT / "src", args.measure_memory) for name, command in cases.items()}}
        if args.baseline_src:
            report["baseline"] = {name: measure(cases[name], args.runs, args.baseline_src.resolve(), args.measure_memory)
                                  for name in cases}
        print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
