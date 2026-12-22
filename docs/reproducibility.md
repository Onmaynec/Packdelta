# ZIP reproducibility diagnostics

```sh
packdelta diff old.zip new.zip --zip-metadata
packdelta diff old.whl new.whl --zip-metadata --compressed --fail-on-change
packdelta diff old.zip new.zip --zip-metadata --group-by 2 --format json
```

Ordinary comparison examines content and available executable permissions, while `--zip-metadata` additionally compares ZIP central directory entry properties. ZIP, wheel, APK, JAR, and other Packdelta ZIP containers are supported. TAR, directories, and full `inspect` inventories are unsuitable because they lack the required metadata.

Archives are fully scanned even with filtering. When `--compressed` is also enabled, data for both modes is collected in one pass over each archive.

## Fields

| Field in `fields` | What is compared |
| --- | --- |
| `timestamp` | Six DOS date/time components from the central directory; no timezone |
| `method` | Compression method |
| `flags` | ZIP flags |
| `create_system`, `create_version`, `extract_version` | Creator system and ZIP versions |
| `external_attr`, `internal_attr` | External and internal attributes |
| `comment`, `extra` | Change to entry comment or extra fields, including same-length changes |
| `order` | Change in relative position among common entries |

The report includes ordinary files and explicit directory entries, except the root removed during normalization. Matching uses normalized path and entry type (file or directory). Additions and removals are listed separately. Order is measured among entries present in both builds and the selected scope: inserting a new file does not itself change other positions. `common_order` is the zero-based index among common entries on each side.

Timestamps, numeric attributes, methods, and flags appear in `before` and `after`. For extra fields and comments, only length (`extra_bytes`, `comment_bytes`) and whether they changed are displayed, without raw data or hashes. Container comments are compared separately (`archive_comment`) and are not considered with filtering, where the field is `null`.

## Comparison result

The `zip_metadata` field contains `counts`, `common_entries`, `archive_comment`, and details for the selected mode:

- `added` / `removed` — new and missing entries.
- `metadata_changed` — matching entries with at least one changed property other than order.
- `order_changed` — number of matching entries whose relative order changed.

An entry may count toward both latter counters. Detailed mode shows `changes` with changed fields and `content_changed`: whether the file SHA-256/size changed; false for directories and null for additions and removals. Grouping shows counters by directory (an explicit directory entry uses its parent path). Summary mode omits individual changes. When renames are detected in the main comparison, ZIP statistics still match paths independently.

With `--fail-on-change`, changes in the main comparison, metadata, order, added/removed entries, and container comments (if available) are included. Without `--zip-metadata`, previous behavior remains unchanged.

## Limitations

These are reproducibility diagnostics, not a full byte-for-byte ZIP comparison. Not all local headers, offsets, container prefixes and suffixes, or compressed data streams themselves are compared. Even a fully matching report does not prove archive files are identical. For byte-for-byte verification, use SHA-256 of finished artifacts or [release manifests](manifests.md).

[JSON example](../schemas/examples/diff-zip-metadata.json) · [ZIP compressed size](compression.md)
