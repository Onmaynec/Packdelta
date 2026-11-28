from dataclasses import dataclass
from .model import Inventory, PackError
from .paths import matches, validate_pattern


@dataclass(frozen=True)
class Selection:
    include: tuple[str, ...]
    exclude: tuple[str, ...]

    @classmethod
    def from_args(cls, args):
        include = tuple(args.include or ())
        exclude = tuple(args.exclude or ())
        if len(include) > 100 or len(exclude) > 100:
            raise PackError("at most 100 include and 100 exclude patterns are supported")
        for pattern in (*include, *exclude):
            validate_pattern(pattern)
        return cls(include, exclude)

    @property
    def active(self):
        return bool(self.include or self.exclude)

    def accepts(self, path):
        return (not self.include or any(matches(path, rule) for rule in self.include)) and not any(
            matches(path, rule) for rule in self.exclude
        )

    def apply(self, inventory):
        if not self.active:
            return inventory
        return Inventory(inventory.name, inventory.format, None,
                         tuple(entry for entry in inventory.files if self.accepts(entry.path)))

    def data(self, **originals):
        return {
            "include": list(self.include),
            "exclude": list(self.exclude),
            "scope": "filtered",
            "full": {name: summary(inventory) for name, inventory in originals.items()},
        }


def summary(inventory):
    return {
        "name": inventory.name,
        "format": inventory.format,
        "archive_bytes": inventory.archive_bytes,
        "expanded_bytes": inventory.bytes,
        "file_count": len(inventory.files),
    }
