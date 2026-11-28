from .model import Change


def compare(before, after):
    old = {entry.path: entry for entry in before.files}
    new = {entry.path: entry for entry in after.files}
    changes = []
    for path in sorted(old.keys() | new.keys()):
        a, b = old.get(path), new.get(path)
        if a is None:
            status = "added"
        elif b is None:
            status = "removed"
        elif a.sha256 != b.sha256:
            status = "modified"
        elif a.executable is not None and b.executable is not None and a.executable != b.executable:
            status = "mode"
        else:
            continue
        changes.append(Change(path, status, a, b))
    return changes
