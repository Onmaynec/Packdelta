from collections import defaultdict

from .model import Change


def iter_changes(before, after):
    old = iter(before.files)
    new = iter(after.files)
    a, b = next(old, None), next(new, None)
    while a is not None or b is not None:
        if b is None or (a is not None and a.path < b.path):
            yield Change(a.path, "removed", a, None)
            a = next(old, None)
        elif a is None or b.path < a.path:
            yield Change(b.path, "added", None, b)
            b = next(new, None)
        else:
            if a.sha256 != b.sha256 or a.size != b.size:
                yield Change(a.path, "modified", a, b)
            elif a.executable is not None and b.executable is not None and a.executable != b.executable:
                yield Change(a.path, "mode", a, b)
            a, b = next(old, None), next(new, None)


def compare(before, after):
    return list(iter_changes(before, after))


def detect_renames(changes):
    removed, added = defaultdict(list), defaultdict(list)
    others = []
    for change in changes:
        if change.status == "removed":
            entry = change.before
            removed[entry.size, entry.sha256].append(change)
        elif change.status == "added":
            entry = change.after
            added[entry.size, entry.sha256].append(change)
        else:
            others.append(change)
    for key, old in removed.items():
        new = added.get(key, ())
        if len(old) == len(new) == 1:
            others.append(Change(new[0].path, "renamed", old[0].before, new[0].after))
            del added[key]
        else:
            others.extend(old)
    for remaining in added.values():
        others.extend(remaining)
    return sorted(others, key=lambda change: change.path)
