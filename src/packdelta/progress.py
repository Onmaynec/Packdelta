import sys


class Progress:
    def __init__(self, label):
        self.label = label
        self.entries = 0
        self.expanded = 0

    def __call__(self, entries, expanded, *, finished=False):
        if finished or entries - self.entries >= 1000 or expanded - self.expanded >= 64 * 1024**2:
            state = "done" if finished else "scanning"
            print(f"packdelta: {self.label}: {state}; {entries:,} entries, {expanded:,} bytes",
                  file=sys.stderr, flush=True)
            self.entries = entries
            self.expanded = expanded
