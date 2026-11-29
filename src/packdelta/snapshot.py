import json
import os
import re
import stat
from pathlib import Path

from .inventory import same_file, scan
from .model import Entry, Inventory, Limits, PackError
from .paths import PathIndex, normalize

MAX_JSON_BYTES = 64 * 1024**2


def unique_pairs(items):
    result = {}
    for key, value in items:
        if key in result:
            raise PackError(f"duplicate inventory key: {key!r}")
        result[key] = value
    return result


def reject_constant(value):
    raise PackError(f"invalid JSON constant: {value}")


def integer(value, maximum, label):
    if type(value) is not int or value < 0 or value > maximum:
        raise PackError(f"invalid inventory {label}")
    return value


def load_inventory(source, *, limits=Limits()):
    path = Path(source)
    try:
        info = path.lstat()
        if not stat.S_ISREG(info.st_mode) or (
            getattr(info, "st_file_attributes", 0) & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)
        ):
            raise PackError("inventory input must be a regular file")
        maximum = min(MAX_JSON_BYTES, limits.archive_bytes)
        if info.st_size > maximum:
            raise PackError("inventory JSON byte limit exceeded")
        flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
        with os.fdopen(os.open(path, flags), "rb") as stream:
            actual = os.fstat(stream.fileno())
            if not same_file(info, actual):
                raise PackError("inventory changed during read")
            raw = stream.read(maximum + 1)
            if not same_file(actual, os.fstat(stream.fileno())) or not same_file(info, path.lstat()):
                raise PackError("inventory changed during read")
        if len(raw) > maximum:
            raise PackError("inventory JSON byte limit exceeded")
        data = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=unique_pairs,
                          parse_constant=reject_constant)
    except (OSError, ValueError, RecursionError, OverflowError) as exc:
        raise PackError(f"invalid inventory: {exc}") from exc

    if not isinstance(data, dict) or type(data.get("schema_version")) is not int or data.get("schema_version") != 1 or data.get("command") != "inspect":
        raise PackError("expected schema-version 1 inspect JSON")
    if "selection" in data:
        raise PackError("filtered inventory cannot be used as a complete baseline")

    artifact = data.get("artifact")
    fields = {"name", "format", "archive_bytes", "expanded_bytes", "file_count", "files"}
    if not isinstance(artifact, dict) or fields != artifact.keys():
        raise PackError("invalid inventory artifact fields")
    name = artifact["name"]
    kind = artifact["format"]
    if not isinstance(name, str) or not name or len(name) > 4096:
        raise PackError("invalid inventory name")
    if kind not in ("directory", "zip", "tar"):
        raise PackError("unsupported inventory format")
    packed = artifact["archive_bytes"]
    if kind == "directory":
        if packed is not None:
            raise PackError("directory inventory cannot have an archive size")
    else:
        integer(packed, limits.archive_bytes, "archive_bytes")

    count = integer(artifact["file_count"], limits.entries, "file_count")
    total = integer(artifact["expanded_bytes"], limits.total_bytes, "expanded_bytes")
    values = artifact["files"]
    if not isinstance(values, list) or len(values) != count:
        raise PackError("inventory file_count does not match files")
    entries = []
    index = PathIndex()
    measured = 0
    for value in values:
        if not isinstance(value, dict) or value.keys() != {"path", "size", "sha256", "executable"}:
            raise PackError("invalid inventory file fields")
        member = value["path"]
        if normalize(member) != member or len(member) > 4096 or len(member.split("/")) > 100:
            raise PackError("invalid or non-canonical inventory path")
        index.add(member, False)
        size = integer(value["size"], limits.file_bytes, "file size")
        measured += size
        if measured > limits.total_bytes:
            raise PackError("inventory expanded byte limit exceeded")
        digest = value["sha256"]
        if not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest):
            raise PackError(f"invalid inventory SHA-256: {member!r}")
        executable = value["executable"]
        if executable is not None and type(executable) is not bool:
            raise PackError(f"invalid inventory executable flag: {member!r}")
        entries.append(Entry(member, size, digest, executable))
    if measured != total:
        raise PackError("inventory expanded_bytes does not match files")
    return Inventory(name, kind, packed, tuple(sorted(entries, key=lambda item: item.path)))


def read_input(source, *, limits=Limits(), strip=0, progress=None):
    path = Path(source)
    if path.suffix.lower() == ".json" and not path.is_dir():
        if strip:
            raise PackError("cannot strip components from a saved inventory; paths are already normalized")
        inventory = load_inventory(path, limits=limits)
        if progress:
            progress(len(inventory.files), inventory.bytes, finished=True)
        return inventory
    return scan(path, limits=limits, strip=strip, progress=progress)


def output_path(destination, *, sources=(), label="inventory"):
    import unicodedata

    target = Path(destination)
    if target.suffix.lower() != ".json" or any(unicodedata.category(c).startswith("C") for c in str(target)):
        raise PackError(f"{label} output must be a .json path without control characters")
    try:
        for source in map(Path, sources):
            if source.is_dir() and target.resolve().is_relative_to(source.resolve()):
                raise PackError(f"{label} output must be outside the scanned directory")
        if target.exists() or target.is_symlink():
            raise PackError(f"{label} output already exists; choose a new path")
        if not target.parent.is_dir():
            raise PackError(f"{label} output parent directory must exist")
        return target
    except (OSError, RuntimeError) as exc:
        raise PackError(f"invalid {label} output: {exc}") from exc


def save_json(report, destination, *, sources=(), limits=Limits(), label="inventory"):
    import tempfile

    target = output_path(destination, sources=sources, label=label)
    try:
        maximum = min(MAX_JSON_BYTES, limits.archive_bytes)
        temp = None
        try:
            with tempfile.NamedTemporaryFile(prefix=".packdelta-", suffix=".tmp", dir=target.parent,
                                             mode="wb", delete=False) as stream:
                temp = Path(stream.name)
                encoder = json.JSONEncoder(indent=2, ensure_ascii=True)
                written = 0
                for part in encoder.iterencode(report):
                    raw = part.encode("ascii")
                    written += len(raw)
                    if written + 1 > maximum:
                        raise PackError(f"{label} JSON byte limit exceeded")
                    stream.write(raw)
                stream.write(b"\n")
                stream.flush()
                os.fsync(stream.fileno())
            os.link(temp, target)
        finally:
            if temp is not None:
                temp.unlink(missing_ok=True)
    except (OSError, RuntimeError) as exc:
        raise PackError(f"unable to save {label}: {exc}") from exc


def save_inventory(inventory, destination, *, source, limits=Limits()):
    save_json({"schema_version": 1, "command": "inspect", "artifact": inventory.data()},
              destination, sources=(source,), limits=limits)
