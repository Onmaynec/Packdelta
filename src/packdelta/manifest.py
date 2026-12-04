import hashlib
import json
import os
import re
import stat
import tempfile
import unicodedata
from collections import Counter
from pathlib import Path

from .inventory import CHUNK, same_file
from .model import Finding, PackError
from .paths import PathIndex, normalize
from .snapshot import MAX_JSON_BYTES, reject_constant, unique_pairs


OPEN_FLAGS = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
DEVICES = {"CON", "PRN", "AUX", "NUL", "CONIN$", "CONOUT$"} | {
    f"{prefix}{digit}" for prefix in ("COM", "LPT") for digit in "123456789¹²³"
}


def link(info):
    return stat.S_ISLNK(info.st_mode) or bool(
        getattr(info, "st_file_attributes", 0) & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)
    )


def directory_info(path):
    info = path.lstat()
    if link(info) or not stat.S_ISDIR(info.st_mode):
        raise PackError(f"manifest path must be a real directory: {str(path)!r}")
    return info


def safe_names(values, limits):
    if len(values) > limits.entries:
        raise PackError("manifest entry limit exceeded")
    index = PathIndex()
    names = []
    for name in values:
        if normalize(name) != name or len(name) > 4096 or len(name.split("/")) > 100:
            raise PackError(f"invalid manifest path: {name!r}")
        for part in name.split("/"):
            if (part.endswith((".", " ")) or any(c in part for c in '<>"|?*') or
                    part.split(".")[0].rstrip(" ").upper() in DEVICES):
                raise PackError(f"non-portable manifest path: {name!r}")
        index.add(name, False)
        names.append(name)
    return sorted(names)


def read_regular(path, maximum, consume):
    info = path.lstat()
    if link(info) or not stat.S_ISREG(info.st_mode):
        raise PackError(f"manifest input must be a regular file: {str(path)!r}")
    if info.st_size > maximum:
        raise PackError(f"manifest input byte limit exceeded: {str(path)!r}")
    with os.fdopen(os.open(path, OPEN_FLAGS), "rb") as stream:
        actual = os.fstat(stream.fileno())
        if not same_file(info, actual):
            raise PackError(f"manifest input changed during open: {str(path)!r}")
        result = consume(stream, actual.st_size)
        if not same_file(actual, os.fstat(stream.fileno())) or not same_file(info, path.lstat()):
            raise PackError(f"manifest input changed during read: {str(path)!r}")
    return result


def digest_stream(stream, expected):
    digest = hashlib.sha256()
    remaining = expected
    while remaining:
        chunk = stream.read(min(CHUNK, remaining))
        if not chunk:
            raise PackError("manifest file shortened during read")
        digest.update(chunk)
        remaining -= len(chunk)
    if stream.read(1):
        raise PackError("manifest file grew during read")
    return expected, digest.hexdigest()


def digest_at(root, name, maximum):
    parts = name.split("/")
    if os.open in os.supports_dir_fd and os.stat in os.supports_dir_fd and hasattr(os, "O_NOFOLLOW"):
        flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
        fd = os.open(root, flags)
        try:
            for part in parts[:-1]:
                child = os.open(part, flags, dir_fd=fd)
                os.close(fd)
                fd = child
            info = os.stat(parts[-1], dir_fd=fd, follow_symlinks=False)
            if link(info) or not stat.S_ISREG(info.st_mode):
                raise PackError(f"manifest input must be a regular file: {name!r}")
            if info.st_size > maximum:
                raise PackError(f"manifest input byte limit exceeded: {name!r}")
            with os.fdopen(os.open(parts[-1], OPEN_FLAGS, dir_fd=fd), "rb") as stream:
                actual = os.fstat(stream.fileno())
                if not same_file(info, actual):
                    raise PackError(f"manifest input changed during open: {name!r}")
                result = digest_stream(stream, actual.st_size)
                if (not same_file(actual, os.fstat(stream.fileno())) or
                        not same_file(info, os.stat(parts[-1], dir_fd=fd, follow_symlinks=False))):
                    raise PackError(f"manifest input changed during read: {name!r}")
            return result
        finally:
            os.close(fd)
    current = root
    parents = [(current, directory_info(current))]
    for part in parts[:-1]:
        current = current / part
        parents.append((current, directory_info(current)))
    result = read_regular(current / parts[-1], maximum, digest_stream)
    for directory, before in parents:
        after = directory_info(directory)
        if before.st_ino and after.st_ino and not os.path.samestat(before, after):
            raise PackError(f"manifest directory changed during read: {str(directory)!r}")
    return result


def measured_files(root, names, limits, progress=None, missing=False):
    root = Path(root)
    directory_info(root)
    total = 0
    for index, name in enumerate(names, 1):
        maximum = min(limits.file_bytes, limits.archive_bytes, limits.total_bytes - total)
        try:
            size, digest = digest_at(root, name, maximum)
        except FileNotFoundError:
            if not missing:
                raise PackError(f"manifest input is missing: {name!r}") from None
            yield name, None
        else:
            total += size
            yield name, {"path": name, "size": size, "sha256": digest}
        if progress:
            progress(index, total)
    if progress:
        progress(len(names), total, finished=True)


def create_manifest(root, names, *, limits, progress=None):
    names = safe_names(names, limits)
    if not names:
        raise PackError("manifest requires at least one file")
    files = [entry for _, entry in measured_files(root, names, limits, progress)]
    return {
        "schema_version": 1, "command": "manifest", "file_count": len(files),
        "total_bytes": sum(entry["size"] for entry in files), "files": files,
    }


def save_manifest(report, output, limits):
    path = Path(output)
    if path.suffix.lower() != ".json" or any(unicodedata.category(c).startswith("C") for c in str(path)):
        raise PackError("manifest output must be a .json path without control characters")
    if path.exists() or path.is_symlink():
        raise PackError("manifest output already exists; choose a new path")
    temp = None
    try:
        with tempfile.NamedTemporaryFile(prefix=".packdelta-", suffix=".tmp", dir=path.parent,
                                         mode="wb", delete=False) as stream:
            temp = Path(stream.name)
            written = 0
            for part in json.JSONEncoder(indent=2, ensure_ascii=True).iterencode(report):
                raw = part.encode("ascii")
                written += len(raw)
                if written + 1 > min(MAX_JSON_BYTES, limits.archive_bytes):
                    raise PackError("manifest JSON byte limit exceeded")
                stream.write(raw)
            stream.write(b"\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.link(temp, path)
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)


def load_manifest(path, limits):
    def read(stream, expected):
        raw = stream.read(expected + 1)
        if len(raw) != expected:
            raise PackError("manifest changed during read")
        return json.loads(raw.decode("utf-8-sig"), object_pairs_hook=unique_pairs,
                          parse_constant=reject_constant)
    data = read_regular(Path(path), min(MAX_JSON_BYTES, limits.archive_bytes), read)
    if (not isinstance(data, dict) or set(data) != {"schema_version", "command", "file_count", "total_bytes", "files"}
            or type(data["schema_version"]) is not int or data["schema_version"] != 1 or data["command"] != "manifest"):
        raise PackError("expected schema-version 1 manifest JSON")
    files = data["files"]
    if (not isinstance(files, list) or not files or type(data["file_count"]) is not int or
            data["file_count"] != len(files) or len(files) > limits.entries):
        raise PackError("invalid manifest file count")
    total = 0
    names = []
    for entry in files:
        if not isinstance(entry, dict) or set(entry) != {"path", "size", "sha256"}:
            raise PackError("invalid manifest entry fields")
        name, size, digest = entry["path"], entry["size"], entry["sha256"]
        if type(size) is not int or not 0 <= size <= min(limits.file_bytes, limits.archive_bytes):
            raise PackError("invalid manifest file size")
        if not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest):
            raise PackError("invalid manifest SHA-256")
        total += size
        names.append(name)
    if type(data["total_bytes"]) is not int or data["total_bytes"] != total or total > limits.total_bytes:
        raise PackError("invalid manifest total size")
    safe_names(names, limits)
    return data


def verify_manifest(root, manifest, names, *, limits, progress=None):
    data = load_manifest(manifest, limits)
    expected = {entry["path"]: entry for entry in data["files"]}
    selected = set(safe_names(names, limits)) if names else set(expected)
    findings = []
    for name in sorted(selected - expected.keys()):
        findings.append(Finding("manifest_unexpected", name, "file is outside the manifest").data())
    for name in sorted(expected.keys() - selected):
        findings.append(Finding("manifest_not_selected", name, "manifest file is absent from explicit scope").data())
    verified = 0
    for name, actual in measured_files(root, sorted(selected & expected.keys()), limits, progress, missing=True):
        previous = expected[name]
        if actual is None:
            findings.append(Finding("manifest_missing", name, "manifest file is missing").data())
            continue
        if actual["size"] != previous["size"]:
            findings.append(Finding("manifest_size", name, "file size differs from manifest", actual=actual["size"],
                                    limit=previous["size"], unit="bytes").data())
        if actual["sha256"] != previous["sha256"]:
            finding = Finding("manifest_hash", name, "file hash differs from manifest").data()
            finding.update(actual_sha256=actual["sha256"], expected_sha256=previous["sha256"])
            findings.append(finding)
        if actual == previous:
            verified += 1
    return {
        "schema_version": 1, "command": "verify-manifest", "file_count": len(expected),
        "scope_count": len(selected), "total_bytes": data["total_bytes"], "verified_files": verified,
        "passed": not findings, "finding_counts": dict(sorted(Counter(f["rule"] for f in findings).items())),
        "findings": findings,
    }


def diff_manifests(before_path, after_path, *, limits, summary_only=False):
    """Compare strictly validated manifests without opening any listed artifacts."""
    before = load_manifest(before_path, limits)
    after = load_manifest(after_path, limits)
    old = {entry["path"]: entry for entry in before["files"]}
    new = {entry["path"]: entry for entry in after["files"]}
    counts = dict.fromkeys(("added", "removed", "modified", "unchanged"), 0)
    entries = []
    for path in sorted(old.keys() | new.keys()):
        previous, current = old.get(path), new.get(path)
        status = ("added" if previous is None else "removed" if current is None else
                  "unchanged" if previous == current else "modified")
        counts[status] += 1
        if not summary_only:
            entries.append({
                "path": path, "status": status, "before": previous, "after": current,
                "delta_bytes": (current["size"] if current else 0) - (previous["size"] if previous else 0),
            })
    report = {
        "schema_version": 1, "command": "manifest-diff",
        "detail": "summary" if summary_only else "full",
        "before": {key: before[key] for key in ("file_count", "total_bytes")},
        "after": {key: after[key] for key in ("file_count", "total_bytes")},
        "delta_bytes": after["total_bytes"] - before["total_bytes"], "counts": counts,
    }
    if not summary_only:
        report["entries"] = entries
    return report


def execute_manifest(args, limits, progress):
    try:
        if args.command == "manifest":
            report = create_manifest(args.root, args.files, limits=limits, progress=progress)
            save_manifest(report, args.output, limits)
            return report, 0
        if args.command == "manifest-diff":
            report = diff_manifests(args.before, args.after, limits=limits, summary_only=args.summary_only)
            changed = any(report["counts"][key] for key in ("added", "removed", "modified"))
            return report, int(args.fail_on_change and changed)
        report = verify_manifest(args.root, args.manifest_file, args.files, limits=limits, progress=progress)
        return report, int(not report["passed"])
    except (OSError, ValueError, RecursionError, OverflowError) as exc:
        raise PackError(f"manifest error: {exc}") from exc
