import re
from collections import Counter

from .metadata import NPM_MAPS
from .model import PackError


def wheel_requirements(requirements):
    grouped = {}
    for item in requirements:
        match = re.match(r"^\s*([a-zA-Z0-9](?:[a-zA-Z0-9._-]*[a-zA-Z0-9])?)(?=\s|[\[(<>=!~@;]|$)", item)
        if match is None:
            raise PackError(f"cannot identify distribution name in Requires-Dist: {item!r}")
        name = re.sub(r"[-_.]+", "-", match.group(1)).lower()
        grouped.setdefault(name, []).append(item)
    return {name: sorted(items) for name, items in grouped.items()}


def mappings(before, after, section):
    for name in sorted(before.keys() | after.keys()):
        a, b = before.get(name), after.get(name)
        if a == b:
            continue
        yield {
            "section": section,
            "name": name,
            "status": "added" if a is None else "removed" if b is None else "modified",
            "before": a,
            "after": b,
        }


def compare_metadata(before, after):
    if before["kind"] != after["kind"]:
        raise PackError("metadata comparison requires packages of the same kind")
    kind = before["kind"]
    ignored = {"kind", "path"}
    sections = NPM_MAPS if kind == "npm" else ("requires_dist",)
    ignored.update(sections)

    def fields(package):
        result = {}
        for key, value in package.items():
            if key in ignored:
                continue
            result[key] = sorted(value) if isinstance(value, list) else value
        return result

    changes = list(mappings(fields(before), fields(after), "fields"))
    for section in sections:
        a, b = before[section], after[section]
        if kind == "wheel":
            a, b = wheel_requirements(a), wheel_requirements(b)
        changes.extend(mappings(a, b, section))
    counts = Counter(change["status"] for change in changes)
    return {
        "counts": {status: counts[status] for status in ("added", "removed", "modified")},
        "changes": changes,
    }
