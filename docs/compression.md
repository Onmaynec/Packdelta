# ZIP compressed size

Ordinary commands measure logical file sizes and compare SHA-256 of decompressed content. Compression level, headers, and other container data may change even when contents are identical.

## Inspection

```sh
packdelta compression dist/app.zip
packdelta compression dist/package.whl --format json
packdelta compression dist/app.apk --include "assets/**" --summary-only
```

ZIP, wheel, JAR, WAR, APK, AAB, and PYZ are supported. TAR, directories, and saved `inspect` inventories lack the required information and are not accepted. Sizes and methods come from the ZIP central directory; files are fully scanned with the usual path, type, limit, and integrity checks. Files are not extracted. Filtering does not disable validation of excluded entries.

| Field | Meaning |
| --- | --- |
| `compressed_bytes` | Sum of compressed file data sizes |
| `artifact.expanded_bytes` | Total original size |
| `non_file_bytes` | Archive size minus the sum of compressed file sizes |
| `ratio` | Compressed / original size, rounded to six decimal places; `null` for zero original size |
| `files[].method` | Numeric ZIP method identifier (0 — stored, 8 — DEFLATE) |

Rows in `files` are sorted by descending compressed size, then by path for ties. The ratio may exceed 1, for example with short files. `non_file_bytes` includes headers, central directory, comments, directory entries, and other data that is not compressed regular-file data. It is the remaining container size, not an estimate of possible savings.

`--include`, `--exclude`, and `--strip-components` behave as in `inspect`. For selected paths, total archive size and `non_file_bytes` are `null`: overhead cannot be precisely attributed to selected files. `--summary-only` omits the `files` list while retaining totals.

## Comparison

```sh
packdelta diff old.zip new.zip --compressed
packdelta diff old.whl new.whl --compressed --group-by 1 --format markdown
packdelta diff old.zip new.zip --compressed --summary-only --fail-on-change
```

The flag adds an independent `compression` field to JSON. It contains `before` and `after` states, compressed data `delta_bytes`, remaining container `non_file_delta_bytes`, and counts:

- `added` and `removed` — new and deleted paths, including empty files.
- `changed` — matching path with changed content if compressed size or method also changed.
- `repacked` — matching path with unchanged size and SHA-256 but a different compressed size or method.

If only contents changed and compressed size and method are unchanged, the change already appears in the main `diff` result. Two compressed data streams of identical size and method are not distinguished; this is not a byte-for-byte container comparison.

The detailed report contains `compression.changes` with old and new sizes and methods. `--group-by` displays separate directory-level `compression.groups`, including unchanged files in totals for directories with changes. `--summary-only` omits individual paths. When combined with `--detect-renames`, the main comparison matches renames while packaging statistics independently account for old and new paths.

`--fail-on-change` with compression analysis enabled considers content, entry size or method changes, and changes in `non_file_delta_bytes` (when available). Container size changes without compressed content changes may appear only in the latter field. This metric is unavailable with filtering. Without the flag, ordinary comparison behavior and format are unchanged.

[JSON contract](json-contract.md) · [Example report](../schemas/examples/diff-compressed.json)
