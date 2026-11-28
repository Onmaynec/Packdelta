import json
from email.parser import Parser
from email.policy import compat32
from pathlib import Path

from .inventory import scan
from .model import Limits, PackError

MAX_DOCUMENT = 1024**2
MAX_CAPTURE = 4 * MAX_DOCUMENT
NPM_PATHS = ("package.json", "package/package.json")
NPM_MAPS = ("dependencies", "devDependencies", "peerDependencies", "optionalDependencies", "engines")


def wheel_path(path):
    parts = path.split("/")
    return (len(parts) == 2 and parts[0].endswith(".dist-info") and
            parts[1] in ("METADATA", "WHEEL"))


class Capture:
    def __init__(self, kind):
        self.kind = kind
        self.documents = {}
        self.total = 0

    def reserve(self, path, size):
        selected = ((self.kind != "wheel" and path in NPM_PATHS) or
                    (self.kind != "npm" and wheel_path(path)))
        if not selected:
            return None
        if size > MAX_DOCUMENT or self.total + size > MAX_CAPTURE:
            raise PackError(f"package metadata byte limit exceeded: {path!r}")
        self.total += size
        data = bytearray()
        self.documents[path] = data
        return data


def unique_pairs(items):
    result = {}
    for key, value in items:
        if key in result:
            raise PackError(f"duplicate package.json key: {key!r}")
        result[key] = value
    return result


def invalid_constant(value):
    raise PackError(f"invalid package.json constant: {value}")


def string(value, label, required=False):
    if value is None and not required:
        return None
    if not isinstance(value, str) or not value.strip():
        raise PackError(f"invalid package metadata field: {label}")
    return value


def parse_npm(path, data):
    try:
        manifest = json.loads(data.decode("utf-8-sig"), object_pairs_hook=unique_pairs,
                              parse_constant=invalid_constant)
    except (ValueError, RecursionError, OverflowError) as exc:
        raise PackError(f"invalid package.json: {exc}") from exc
    if not isinstance(manifest, dict):
        raise PackError("package.json must be an object")
    result = {
        "kind": "npm",
        "path": path,
        "name": string(manifest.get("name"), "name", required=True),
        "version": string(manifest.get("version"), "version", required=True),
        "license": string(manifest.get("license"), "license"),
    }
    private = manifest.get("private", False)
    if type(private) is not bool:
        raise PackError("invalid package metadata field: private")
    result["private"] = private
    for key in NPM_MAPS:
        values = manifest.get(key, {})
        if not isinstance(values, dict) or any(not k.strip() or not isinstance(v, str) for k, v in values.items()):
            raise PackError(f"invalid package metadata field: {key}")
        result[key] = dict(sorted(values.items()))
    return result


def read_headers(data, path):
    try:
        message = Parser(policy=compat32).parsestr(data.decode("utf-8"), headersonly=True)
    except (ValueError, UnicodeError, RecursionError) as exc:
        raise PackError(f"invalid wheel metadata {path!r}: {exc}") from exc
    if message.defects:
        raise PackError(f"invalid wheel metadata headers: {path!r}")
    return message


def values(message, key):
    return [str(value).strip() for value in message.get_all(key, [])]


def single(message, key, required=False):
    entries = values(message, key)
    if len(entries) > 1:
        raise PackError(f"duplicate wheel metadata field: {key}")
    return string(entries[0] if entries else None, key, required=required)


def parse_wheel(root, documents):
    metadata_path = root + "/METADATA"
    wheel_path = root + "/WHEEL"
    if metadata_path not in documents or wheel_path not in documents:
        raise PackError("wheel must contain METADATA and WHEEL in the same .dist-info directory")
    metadata = read_headers(documents[metadata_path], metadata_path)
    wheel = read_headers(documents[wheel_path], wheel_path)
    pure = single(wheel, "Root-Is-Purelib", required=True).lower()
    if pure not in ("true", "false"):
        raise PackError("invalid Root-Is-Purelib field")
    tags = values(wheel, "Tag")
    if not tags or any(not tag for tag in tags):
        raise PackError("wheel must contain at least one Tag")
    return {
        "kind": "wheel",
        "path": metadata_path,
        "name": single(metadata, "Name", required=True),
        "version": single(metadata, "Version", required=True),
        "metadata_version": single(metadata, "Metadata-Version", required=True),
        "wheel_version": single(wheel, "Wheel-Version", required=True),
        "requires_python": single(metadata, "Requires-Python"),
        "license_expression": single(metadata, "License-Expression"),
        "license": single(metadata, "License"),
        "requires_dist": values(metadata, "Requires-Dist"),
        "provides_extra": values(metadata, "Provides-Extra"),
        "tags": tags,
        "root_is_purelib": pure == "true",
    }


def inspect_metadata(source, *, kind="auto", limits=Limits(), progress=None):
    if kind == "auto" and Path(source).suffix.lower() == ".whl":
        kind = "wheel"
    capture = Capture(kind)
    inventory = scan(source, limits=limits, capture=capture, progress=progress)
    npm = [path for path in capture.documents if path in NPM_PATHS]
    wheel = sorted({path.split("/")[0] for path in capture.documents if wheel_path(path)})
    if not npm and not wheel:
        raise PackError("no supported package manifest found")
    if npm and wheel:
        raise PackError("ambiguous package format; use --kind npm or --kind wheel")
    if len(npm) > 1 or len(wheel) > 1:
        raise PackError("multiple package manifests of the same kind")
    if npm:
        package = parse_npm(npm[0], capture.documents[npm[0]])
    else:
        package = parse_wheel(wheel[0], capture.documents)
    return inventory, package
