# Release checksum manifest

A manifest is useful when a release consists of several files and needs integrity verification as a set.

## Creation

```sh
packdelta manifest dist app.zip app.whl --output release.json
```

The first argument is an existing root directory. List filenames relative to it, e.g. `linux/app.tar.gz` and `windows/app.zip`. At least one file is required; argument order does not affect the result. Archives are not extracted: SHA-256 is calculated over the complete contents of each finished file. No network is used.

The manifest is UTF-8 JSON with `schema_version: 1`, `command: "manifest"`, `file_count`, `total_bytes`, and a `files` array (path, size, SHA-256) sorted by path. It contains no absolute paths, creation times, or host information. With `--format json`, stdout contains the same data as the generated file.

The output path must end in `.json`. An existing file is never replaced; choose a new name. Writing occurs in a temporary file and is published atomically using a hard link. On filesystems without hard-link support, creation fails without leaving a partial manifest.

## Verification

```sh
packdelta verify-manifest dist release.json
packdelta verify-manifest dist release.json app.zip app.whl --format json
```

Without a list of names, all manifest entries are verified. With an explicit list, the scope must match the manifest exactly. Unlisted directory files are not examined: to detect unexpected files, provide the complete expected set from your build process.

| Rule | Meaning |
| --- | --- |
| `manifest_missing` | File in the checked scope is not found on disk |
| `manifest_not_selected` | Manifest entry is absent from the explicitly supplied list |
| `manifest_unexpected` | Name in the list is absent from the manifest |
| `manifest_size` | Size mismatch (actual — measured; limit — expected) |
| `manifest_hash` | SHA-256 mismatch (actual_sha256 and expected_sha256) |

One file may have two violations. Exit code 0 means successful verification, 1 means mismatches, and 2 means an input error, invalid manifest, or inability to read a file safely. `--limit` shortens only the human-readable report.

## Comparing two releases (since version 0.9.0)

```sh
packdelta manifest-diff old-release.json new-release.json
packdelta manifest-diff old-release.json new-release.json --summary-only --format json --fail-on-change
```

The command strictly validates both manifests using the same loader as `verify-manifest`. Release files are not opened and the network is not used. Entries are reported by exact relative paths as `added`, `removed`, `modified`, and `unchanged`, with old and new sizes and SHA-256, plus size growth (new minus old). A hash change at the same size counts as a change. Renames count as removal and addition; the report is sorted by path.

`--summary-only` retains counts, bundle sizes, and total growth without individual entries. Formats `text`, `json`, `markdown`, and `html` are available; `--limit` only truncates human-readable tables. Code 0 means a valid comparison; with `--fail-on-change`, code 1 indicates any addition, removal, or modification; code 2 indicates invalid input or exceeded limits. JSON contains `schema_version: 1`, `command: "manifest-diff"`, `detail`, `before`, `after`, `delta_bytes`, `counts`, and, in full mode, `entries`.

## Limitations

Names use forward slashes. Absolute paths, `..`, links, special files, case-insensitive conflicts, and names not portable to Windows are rejected. The root directory must exist and cannot be a link. Limits `--max-entries`, `--max-member-bytes`, `--max-total-bytes`, and `--max-input-bytes` apply to explicitly specified files and the manifest; JSON size is additionally limited to 64 MiB. Create and verify manifests after the build finishes, without modifying files concurrently.

SHA-256 verifies consistency with a trusted manifest, not authorship. If an attacker replaces both the file and the manifest, verification alone will not detect the substitution. Download the manifest through a trusted channel or sign it separately.

## CI example

In the release job after building:

```sh
packdelta manifest dist app.zip app.whl --output release.json
packdelta verify-manifest dist release.json app.zip app.whl
```

Pass `release.json` and the artifacts themselves to the publishing stage; repeat verification before uploading. These commands require no third-party libraries.

[JSON contract](json-contract.md) · [Example manifest](../schemas/examples/manifest.json)
