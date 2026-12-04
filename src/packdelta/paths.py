import re
import unicodedata
from fnmatch import fnmatchcase
from functools import lru_cache

from .model import PackError


def normalize(raw: str, *, directory=False) -> str:
    if not isinstance(raw, str) or not raw:
        raise PackError("empty member path")
    if any(unicodedata.category(c).startswith("C") for c in raw):
        raise PackError(f"unsupported character in path: {raw!r}")
    if "\\" in raw or ":" in raw or raw.startswith("/"):
        raise PackError(f"unsafe member path: {raw!r}")
    while raw.startswith("./"):
        raw = raw[2:]
    if directory:
        raw = raw.rstrip("/")
        if raw in ("", "."):
            return ""
    parts = raw.split("/")
    if any(part in ("", ".", "..") for part in parts):
        raise PackError(f"unsafe member path: {raw!r}")
    return "/".join(parts)


def strip_path(path: str, count: int, *, directory=False):
    parts = path.split("/") if path else []
    if len(parts) <= count:
        if directory:
            return None
        raise PackError(f"cannot strip {count} components from {path!r}")
    return "/".join(parts[count:])


class PathIndex:
    def __init__(self):
        self.names = {}
        self.explicit = set()

    def add(self, path, directory):
        if not path:
            return
        parts = path.split("/")
        for i in range(1, len(parts) + 1):
            name = "/".join(parts[:i])
            key = unicodedata.normalize("NFC", name).casefold()
            is_dir = i != len(parts) or directory
            existing = self.names.get(key)
            if existing and existing != (name, is_dir):
                raise PackError(f"conflicting member paths: {existing[0]!r} and {name!r}")
            self.names[key] = (name, is_dir)
        if path in self.explicit:
            raise PackError(f"duplicate member path: {path!r}")
        self.explicit.add(path)


def matches(path: str, pattern: str) -> bool:
    parts = tuple(path.split("/"))
    patterns = tuple(pattern.split("/"))

    @lru_cache(maxsize=None)
    def visit(i, j):
        if j == len(patterns):
            return i == len(parts)
        if patterns[j] == "**":
            return visit(i, j + 1) or (i < len(parts) and visit(i + 1, j))
        return (
            i < len(parts)
            and fnmatchcase(parts[i], patterns[j])
            and visit(i + 1, j + 1)
        )

    return visit(0, 0)


def validate_pattern(pattern):
    if not isinstance(pattern, str) or not pattern or len(pattern) > 1024:
        raise PackError("patterns must be non-empty strings of at most 1024 characters")
    if any(unicodedata.category(c).startswith("C") or c in ("\\", ":") for c in pattern) or any(
        part in ("", ".", "..") for part in pattern.split("/")
    ):
        raise PackError(f"invalid pattern: {pattern!r}")
    if len(pattern.split("/")) > 100:
        raise PackError("pattern contains too many components")
