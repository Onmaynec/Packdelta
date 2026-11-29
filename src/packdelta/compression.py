from collections import Counter

from .groups import folder
from .inventory import scan
from .model import PackError
from .selection import summary


STATUSES = ("added", "removed", "changed", "repacked")


def read_zip(source, *, limits, strip=0, progress=None, zip_metadata=None):
    packed = {}
    inventory = scan(source, limits=limits, strip=strip, progress=progress, packed=packed, zip_metadata=zip_metadata)
    if any(size < 0 for size, _ in packed.values()) or sum(size for size, _ in packed.values()) > inventory.archive_bytes:
        raise PackError("invalid compressed sizes in ZIP directory")
    return inventory, packed


def ratio(packed, expanded):
    return round(packed / expanded, 6) if expanded else None


def packing_summary(inventory, packed):
    compressed = sum(packed[entry.path][0] for entry in inventory.files)
    return {
        "compressed_bytes": compressed,
        "non_file_bytes": inventory.archive_bytes - compressed if inventory.archive_bytes is not None else None,
        "ratio": ratio(compressed, inventory.bytes),
    }


def entry_data(entry, packed):
    compressed, method = packed[entry.path]
    return {
        "path": entry.path, "expanded_bytes": entry.size, "compressed_bytes": compressed,
        "method": method, "ratio": ratio(compressed, entry.size),
    }


def compression_report(inventory, packed, compact=False):
    result = {"artifact": summary(inventory), **packing_summary(inventory, packed)}
    if compact:
        result["detail"] = "summary"
    else:
        result["files"] = sorted((entry_data(entry, packed) for entry in inventory.files),
                                 key=lambda row: (-row["compressed_bytes"], row["path"]))
    return result


def packing_changes(before, after, old, new):
    a = {entry.path: entry for entry in before.files}
    b = {entry.path: entry for entry in after.files}
    for path in sorted(a.keys() | b.keys()):
        left, right = a.get(path), b.get(path)
        if left is None:
            status = "added"
        elif right is None:
            status = "removed"
        elif old[path] == new[path]:
            continue
        elif left.size == right.size and left.sha256 == right.sha256:
            status = "repacked"
        else:
            status = "changed"
        yield {
            "path": path, "status": status,
            "before": entry_data(left, old) if left else None,
            "after": entry_data(right, new) if right else None,
            "delta_bytes": (new[path][0] if right else 0) - (old[path][0] if left else 0),
        }


def compare_packing(before, after, old, new, *, depth=None, compact=False):
    a, b = packing_summary(before, old), packing_summary(after, new)
    counts = Counter()
    groups, changes = {}, []
    for change in packing_changes(before, after, old, new):
        counts[change["status"]] += 1
        if depth is not None:
            key = folder(change["path"], depth)
            group = groups.setdefault(key, {"path": key, "before_bytes": 0, "after_bytes": 0,
                                            "counts": dict.fromkeys(STATUSES, 0)})
            group["counts"][change["status"]] += 1
        elif not compact:
            changes.append(change)
    result = {
        "before": a, "after": b, "delta_bytes": b["compressed_bytes"] - a["compressed_bytes"],
        "non_file_delta_bytes": (
            b["non_file_bytes"] - a["non_file_bytes"] if a["non_file_bytes"] is not None and b["non_file_bytes"] is not None else None
        ),
        "counts": {key: counts[key] for key in STATUSES},
    }
    if depth is not None:
        for side, inventory, packed in (("before", before, old), ("after", after, new)):
            for entry in inventory.files:
                group = groups.get(folder(entry.path, depth))
                if group is not None:
                    group[side + "_bytes"] += packed[entry.path][0]
        for group in groups.values():
            group["delta_bytes"] = group["after_bytes"] - group["before_bytes"]
        result["groups"] = [groups[key] for key in sorted(groups)]
    elif not compact:
        result["changes"] = changes
    return result
