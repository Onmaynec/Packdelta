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
