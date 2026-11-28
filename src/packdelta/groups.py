from collections import Counter


STATUSES = ("added", "removed", "modified", "mode")


def folder(path, depth):
    return "/".join(path.split("/")[:-1][:depth]) or "."


def summarize_changes(changes, before, after, *, depth=None, compact=False, renames=False):
    counts = Counter()
    detail = []
    groups = {}
    statuses = (*STATUSES, "renamed") if renames else STATUSES
    group_statuses = (*statuses, "renamed_out") if renames else statuses

    def group_for(key):
        if key not in groups:
            groups[key] = {
                "path": key, "before_bytes": 0, "after_bytes": 0,
                "before_files": 0, "after_files": 0,
                "counts": dict.fromkeys(group_statuses, 0),
            }
        return groups[key]

    for change in changes:
        counts[change.status] += 1
        if depth is not None:
            key = folder(change.path, depth)
            group_for(key)["counts"][change.status] += 1
            if renames and change.status == "renamed":
                source = folder(change.before.path, depth)
                if source != key:
                    group_for(source)["counts"]["renamed_out"] += 1
        elif not compact:
            detail.append(change.data())
    result = {"counts": {key: counts[key] for key in statuses}}
    if depth is not None:
        for side, inventory in (("before", before), ("after", after)):
            for entry in inventory.files:
                group = groups.get(folder(entry.path, depth))
                if group is not None:
                    group[side + "_bytes"] += entry.size
                    group[side + "_files"] += 1
        for group in groups.values():
            group["delta_bytes"] = group["after_bytes"] - group["before_bytes"]
        result.update(detail="groups", group_depth=depth, groups=[groups[key] for key in sorted(groups)])
    elif compact:
        result["detail"] = "summary"
    else:
        result["changes"] = detail
    return result
