import base64
import csv
import hashlib
import io
import os
import re
import stat
import zipfile
import zlib
from pathlib import Path

from .inventory import Collector, collect_zip, same_file
from .model import Finding, Limits, PackError
from .paths import normalize

MAX_RECORD_BYTES = 32 * 1024**2
ALGORITHMS = frozenset(("sha256", "sha384", "sha512", "sha3_256", "sha3_384", "sha3_512", "blake2b", "blake2s"))


def read_record(archive, item, limits):
    maximum = min(MAX_RECORD_BYTES, limits.file_bytes, limits.total_bytes)
    if item.file_size > maximum:
        raise PackError("RECORD byte limit exceeded")
    with archive.open(item) as stream:
        raw = stream.read(maximum + 1)
    if len(raw) > maximum or len(raw) != item.file_size:
        raise PackError("invalid RECORD length")
    return raw


def parse_record(raw, limits):
    rows = {}
    try:
        reader = csv.reader(io.StringIO(raw.decode("utf-8"), newline=""), strict=True)
        for line, row in enumerate(reader, 1):
            if line > limits.entries:
                raise PackError("RECORD entry limit exceeded")
            if len(row) != 3:
                raise PackError(f"invalid RECORD row {line}: expected three CSV fields")
            path, digest, size = row
            if normalize(path) != path or len(path) > 4096 or len(path.split("/")) > 100:
                raise PackError(f"invalid RECORD path: {path!r}")
            if path in rows:
                raise PackError(f"duplicate RECORD path: {path!r}")
            rows[path] = (digest, size)
    except (UnicodeError, csv.Error, ValueError) as exc:
        raise PackError(f"invalid RECORD CSV: {exc}") from exc
    return rows


def decode_hash(value):
    algorithm, separator, encoded = value.partition("=")
    if not separator or algorithm not in ALGORITHMS:
        return None, None
    if not re.fullmatch(r"[A-Za-z0-9_-]+", encoded):
        return algorithm, None
    digest_size = hashlib.new(algorithm).digest_size
    if len(encoded) != (digest_size * 8 + 5) // 6:
        return algorithm, None
    try:
        digest = base64.b64decode(encoded + "=" * (-len(encoded) % 4), altchars=b"-_", validate=True)
    except ValueError:
        return algorithm, None
    if len(digest) != digest_size or base64.urlsafe_b64encode(digest).decode("ascii").rstrip("=") != encoded:
        return algorithm, None
    return algorithm, digest


def verify_rows(inventory, root, rows, decoded, extra_digests):
    files = {entry.path: entry for entry in inventory.files}
    record = root + "/RECORD"
    signatures = {record + ".jws", record + ".p7s"}
    findings = []
    for required in ("METADATA", "WHEEL", "RECORD"):
        name = root + "/" + required
        if name not in files:
            findings.append(Finding("wheel_required_file", name, "required wheel metadata file is missing"))
    if record not in files:
        return findings, 0
    verified = 0
    for path, (hash_value, size_value) in rows.items():
        entry = files.get(path)
        if path in signatures:
            findings.append(Finding("record_signature_listed", path, "legacy signature must not be listed in RECORD"))
            continue
        if entry is None:
            findings.append(Finding("record_extra", path, "RECORD lists an absent file"))
            continue
        if path == record:
            if hash_value:
                findings.append(Finding("record_self_hash", path, "RECORD must not hash itself"))
            if size_value and (not re.fullmatch(r"[0-9]{1,20}", size_value) or int(size_value) != entry.size):
                findings.append(Finding("record_size", path, "incorrect RECORD self size"))
            continue
        algorithm, expected = decoded[path]
        valid = True
        if algorithm is None:
            findings.append(Finding("record_hash_algorithm", path, "missing or unsupported secure hash"))
            valid = False
        elif expected is None:
            findings.append(Finding("record_hash_format", path, "invalid unpadded URL-safe base64 hash"))
            valid = False
        else:
            actual = bytes.fromhex(entry.sha256) if algorithm == "sha256" else extra_digests.get(path)
            if actual != expected:
                findings.append(Finding("record_hash", path, "file hash differs from RECORD"))
                valid = False
        if not re.fullmatch(r"[0-9]{1,20}", size_value):
            findings.append(Finding("record_size", path, "missing or invalid decimal file size"))
            valid = False
        elif int(size_value) != entry.size:
            findings.append(Finding("record_size", path, f"size is {entry.size} bytes; RECORD declares {size_value} bytes"))
            valid = False
        if valid:
            verified += 1
    for path in sorted(files.keys() - rows.keys() - signatures):
        findings.append(Finding("record_unlisted", path, "file is absent from RECORD"))
    return findings, verified


def verify_wheel(source, *, limits=Limits(), progress=None):
    path = Path(source)
    if path.suffix.lower() != ".whl":
        raise PackError("verify-wheel requires a .whl archive")
    try:
        info = path.lstat()
        if not stat.S_ISREG(info.st_mode) or getattr(info, "st_file_attributes", 0) & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0):
            raise PackError("wheel must be a regular file")
        if info.st_size > limits.archive_bytes:
            raise PackError("archive byte limit exceeded")
        flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
        with os.fdopen(os.open(path, flags), "rb") as stream:
            actual = os.fstat(stream.fileno())
            if not same_file(info, actual):
                raise PackError("wheel changed during open")
            with zipfile.ZipFile(stream) as archive:
                if len(archive.infolist()) > limits.entries:
                    raise PackError("entry limit exceeded")
                roots = set()
                record_items = []
                for item in archive.infolist():
                    name = normalize(item.orig_filename, directory=item.is_dir())
                    parts = name.split("/")
                    if parts[0].endswith(".dist-info"):
                        roots.add(parts[0])
                        if len(parts) == 2 and parts[1] == "RECORD" and not item.is_dir():
                            record_items.append(item)
                if len(roots) != 1:
                    raise PackError("expected exactly one top-level .dist-info directory")
                root = next(iter(roots))
                if len(record_items) > 1:
                    raise PackError("duplicate RECORD member")
                raw = read_record(archive, record_items[0], limits) if record_items else None
                rows = parse_record(raw, limits) if raw is not None else {}
                decoded = {name: decode_hash(value[0]) for name, value in rows.items()}
                extra = {name: algo for name, (algo, digest) in decoded.items() if algo and algo != "sha256" and digest is not None}
                collector = Collector(limits, 0, progress=progress, extra_algorithms=extra)
                collect_zip(archive, collector)
                inventory = collector.inventory(path.name, "zip", info.st_size)
            if not same_file(actual, os.fstat(stream.fileno())) or not same_file(info, path.lstat()):
                raise PackError("wheel changed during scan")
        if raw is not None:
            record = next(entry for entry in inventory.files if entry.path == root + "/RECORD")
            if hashlib.sha256(raw).hexdigest() != record.sha256:
                raise PackError("RECORD changed during scan")
        findings, verified = verify_rows(inventory, root, rows, decoded, collector.extra_digests)
        return inventory, findings, len(rows), verified
    except PackError:
        raise
    except (OSError, ValueError, RuntimeError, EOFError, OverflowError, zipfile.BadZipFile, zlib.error) as exc:
        raise PackError(f"unable to verify wheel {path.name!r}: {exc}") from exc
