# Reports for large builds

Ordinary `diff` displays every change to build contents. For initial analysis, creating the full list is not necessary.

## Grouping

```sh
packdelta diff old.zip new.zip --group-by 1
packdelta diff old.zip new.zip --group-by 2 --format json
```

Depth is a number from 1 to 5. For example, `src/assets/icon.svg` belongs to group `src` at depth 1 and `src/assets` at depth 2. Root-level files belong to group `.`. Only groups with changes are displayed; group sizes and file counts include unchanged files. With filtering, both metrics refer to the selected scope.

JSON in this mode contains overall statistics and `detail: "groups"`, `group_depth`, and `groups`. Each group includes path, sizes and file counts before and after, size delta, and counts by change type. The `changes` field is omitted.

## Summary only

```sh
packdelta diff old.zip new.zip --summary-only --format json
```

Sizes, counts, and exit codes match ordinary comparisons; JSON contains `detail: "summary"` instead of a `changes` list. `--group-by` and `--summary-only` are mutually exclusive. Neither skips hashing or input archive validation.

## Renames and moves

```sh
packdelta diff old.zip new.zip --detect-renames
packdelta diff baseline.json new.zip --detect-renames --group-by 2 --format json
```

After comparing paths, Packdelta searches for pairs among removed and added files. Matching requires identical size and SHA-256 and exactly one removed and one added file with that content. Unchanged paths are excluded from matching; filtering considers only selected paths. Content changed during a move is not recognized as a rename. A match is a content-based heuristic, not proof of file history.

In detailed JSON, an entry has `status: "renamed"`; `path` contains the new path and `before.path` the old path. `delta_bytes` is zero. If executable permission changed, its old and new values appear in `before.executable` and `after.executable`; a separate `mode` entry is not created for the same pair.

With the flag, `counts.renamed` is present in all modes (including zero renames), and a matched pair does not increase `added` or `removed`. `--fail-on-change` considers renames. Without the flag, previous fields and counts are retained.

When grouping, group `counts.renamed` refers to the new path and `counts.renamed_out` to files leaving for another group. A rename within a group counts only toward `renamed`. Therefore, moving between groups appears in both rows but is counted once in the overall statistics. Group size deltas account for both sides of the move. Rename matching requires additional memory proportional to the number of changed paths, even with `--summary-only`.

[Machine-readable JSON schema and examples](json-contract.md).

## Progress and measurements

`--progress` is supported by all commands. Reading prints a message at least at each subsequent 1000 entries or 64 MiB of processed data, then a result for each source on completion. Loading a saved inventory reports a result after validation. Messages go to stderr; stdout remains the report.

In the repository directory, run:

```sh
python scripts/benchmark.py --files 10000 --bytes-per-file 1024 --runs 5
```

The script creates two temporary uncompressed ZIP builds with identical paths and modified content in every tenth file. It measures median CLI runtime and JSON size for ordinary inspection, comparison, grouping, and summary. To compare with a prior release, pass the path to its `src` directory through `--baseline-src`. Results depend on storage, filesystem cache, OS, and Python. This is a synthetic test, not a guarantee of uniform speedup for all archives.
