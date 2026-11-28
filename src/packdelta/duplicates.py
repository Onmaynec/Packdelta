from collections import Counter


def duplicate_totals(inventory):
    copies = Counter((entry.size, entry.sha256) for entry in inventory.files)
    extra = sum(count - 1 for count in copies.values())
    redundant = sum(size * (count - 1) for (size, _), count in copies.items())
    return extra, redundant


def find_duplicates(inventory):
    candidates = {}
    for entry in inventory.files:
        key = (entry.size, entry.sha256)
        candidates.setdefault(key, []).append(entry.path)
    groups = []
    for (size, digest), paths in candidates.items():
        if len(paths) < 2:
            continue
        groups.append({
            "size": size,
            "sha256": digest,
            "paths": sorted(paths),
            "file_count": len(paths),
            "redundant_bytes": size * (len(paths) - 1),
        })
    groups.sort(key=lambda group: (-group["redundant_bytes"], group["sha256"], group["paths"][0]))
    return {
        "group_count": len(groups),
        "duplicate_files": sum(group["file_count"] - 1 for group in groups),
        "redundant_bytes": sum(group["redundant_bytes"] for group in groups),
        "groups": groups,
    }
