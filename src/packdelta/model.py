from dataclasses import dataclass


class PackError(Exception):
    pass


@dataclass(frozen=True)
class Limits:
    entries: int = 100_000
    file_bytes: int = 512 * 1024**2
    total_bytes: int = 2 * 1024**3
    archive_bytes: int = 2 * 1024**3


@dataclass(frozen=True, slots=True)
class Entry:
    path: str
    size: int
    sha256: str
    executable: bool | None

    def data(self):
        return {"path": self.path, "size": self.size, "sha256": self.sha256, "executable": self.executable}


@dataclass(frozen=True)
class Inventory:
    name: str
    format: str
    archive_bytes: int | None
    files: tuple[Entry, ...]

    @property
    def bytes(self):
        return sum(entry.size for entry in self.files)

    def data(self):
        return {
            "name": self.name,
            "format": self.format,
            "archive_bytes": self.archive_bytes,
            "expanded_bytes": self.bytes,
            "file_count": len(self.files),
            "files": [entry.data() for entry in self.files],
        }


@dataclass(frozen=True, slots=True)
class Change:
    path: str
    status: str
    before: Entry | None
    after: Entry | None

    @property
    def delta(self):
        return (self.after.size if self.after else 0) - (
            self.before.size if self.before else 0
        )

    def data(self):
        return {
            "path": self.path,
            "status": self.status,
            "before": self.before.data() if self.before else None,
            "after": self.after.data() if self.after else None,
            "delta_bytes": self.delta,
        }


@dataclass(frozen=True, slots=True)
class Finding:
    rule: str
    path: str | None
    message: str
    actual: int | None = None
    limit: int | None = None
    unit: str | None = None
    baseline: int | None = None
    pattern: str | None = None
    extension: str | None = None

    def data(self):
        result = {"rule": self.rule, "path": self.path, "message": self.message}
        for key in ("actual", "limit", "unit", "baseline", "pattern", "extension"):
            value = getattr(self, key)
            if value is not None:
                result[key] = value
        if self.actual is not None and self.limit is not None:
            result["excess"] = self.actual - self.limit
        return result
