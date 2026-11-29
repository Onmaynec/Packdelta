import hashlib
from collections import Counter

from .groups import folder
from .paths import normalize, strip_path


FIELDS = ("timestamp", "method", "flags", "create_system", "create_version", "extract_version",
          "external_attr", "internal_attr", "comment", "extra")
COUNTS = ("added", "removed", "metadata_changed", "order_changed")


def fingerprint(value):
    return len(value), hashlib.sha256(value).digest()


class ZipMetadata:
    def __init__(self):
        self.entries = {}
        self.comment = None

    def set_comment(self, value):
        self.comment = fingerprint(value)

    def record(self, item, strip):
        directory = item.is_dir()
        path = strip_path(normalize(item.orig_filename, directory=directory), strip, directory=directory)
        if not path:
            return
        self.entries[path] = {
            "directory": directory, "timestamp": list(item.date_time), "method": item.compress_type,
            "flags": item.flag_bits, "create_system": item.create_system, "create_version": item.create_version,
            "extract_version": item.extract_version, "external_attr": item.external_attr,
            "internal_attr": item.internal_attr, "comment": fingerprint(item.comment), "extra": fingerprint(item.extra),
        }


def public_entry(entry, common_order):
    if entry is None:
        return None
    return {
        **{key: value for key, value in entry.items() if key not in ("comment", "extra")},
        "comment_bytes": entry["comment"][0], "extra_bytes": entry["extra"][0],
        "common_order": common_order,
    }


def selected_entries(metadata, selection):
    return {path: entry for path, entry in metadata.entries.items() if selection.accepts(path)}


def compare_zip_metadata(before, after, old, new, selection, *, depth=None, compact=False):
    left, right = selected_entries(old, selection), selected_entries(new, selection)
    common = {path for path in left.keys() & right.keys() if left[path]["directory"] == right[path]["directory"]}
    old_order = {path: i for i, path in enumerate(p for p in left if p in common)}
    new_order = {path: i for i, path in enumerate(p for p in right if p in common)}
    old_files = {entry.path: (entry.size, entry.sha256) for entry in before.files}
    new_files = {entry.path: (entry.size, entry.sha256) for entry in after.files}
    counts = Counter()
    groups, changes = {}, []

    def add(path, status, a, b, fields=()):
        counters = [status] if status != "changed" else (
            (["metadata_changed"] if any(field != "order" for field in fields) else []) +
            (["order_changed"] if "order" in fields else [])
        )
        counts.update(counters)
        if depth is not None:
            key = folder(path, depth)
            group = groups.setdefault(key, dict.fromkeys(COUNTS, 0))
            for counter in counters:
                group[counter] += 1
        elif not compact:
            changes.append({
                "path": path, "status": status, "fields": list(fields),
                "before": public_entry(a, old_order.get(path) if status == "changed" else None),
                "after": public_entry(b, new_order.get(path) if status == "changed" else None),
                "content_changed": old_files.get(path) != new_files.get(path) if status == "changed" else None,
            })

    for path in sorted(left.keys() | right.keys()):
        a, b = left.get(path), right.get(path)
        if path not in common:
            if a is not None:
                add(path, "removed", a, None)
            if b is not None:
                add(path, "added", None, b)
            continue
        fields = [key for key in FIELDS if a[key] != b[key]]
        if old_order[path] != new_order[path]:
            fields.append("order")
        if fields:
            add(path, "changed", a, b, fields)
    result = {
        "counts": {key: counts[key] for key in COUNTS},
        "common_entries": len(common),
        "archive_comment": None if selection.active else {
            "before_bytes": old.comment[0], "after_bytes": new.comment[0], "changed": old.comment != new.comment,
        },
    }
    if depth is not None:
        result["groups"] = [{"path": key, "counts": groups[key]} for key in sorted(groups)]
    elif not compact:
        result["changes"] = changes
    return result
