# Policy reference

Pass a JSON file to `packdelta check artifact --policy policy.json`. Omitted fields use defaults. Unknown keys and invalid types produce errors. Numeric constraints are nonnegative integer byte counts, except `max_duplicate_files` (file count). A violation is recorded only when the limit is strictly exceeded.

| Field | Default | Purpose |
| --- | --- | --- |
| `max_expanded_bytes` | None | Total logical file size |
| `max_archive_bytes` | None | Archive size itself; not applicable to directories |
| `max_file_bytes` | None | Maximum logical size of an individual file |
| `max_growth_bytes` | None | Maximum total size growth relative to `--baseline` |
| `max_compressed_bytes` | None | Total compressed ZIP file data size |
| `max_non_file_bytes` | None | Remaining ZIP size after subtracting compressed file data |
| `max_compressed_growth_bytes` | None | Permitted compressed size growth relative to a ZIP baseline |
| `max_redundant_bytes` | None | Logical size of redundant content copies |
| `max_duplicate_files` | None | Number of redundant content copies |
| `path_budgets` | [] | Independent size and growth limits for path patterns |
| `deny_new_extensions` | false | Prohibit extensions absent from the baseline |
| `require` | [] | Each pattern must match at least one file |
| `forbid` | [] | No file may match the specified patterns |
| `deny_sensitive_paths` | true | Check common private configuration and key filenames |
| `allow_sensitive` | [] | Exceptions for the built-in filename check only |

Patterns use forward slashes and are relative to the normalized build root (after path component stripping, if specified). The `*` and `?` characters match within one path component. A standalone `**` component matches zero or more components. Bracket expressions are supported. User-supplied patterns are case-sensitive; the built-in suspicious filename check is not.

Examples:

- `README*` — root-level README files.
- `**/README*` — README files at any depth.
- `dist/*.js` — JavaScript files directly in the dist directory.
- `**/*.map` — source maps at any depth.
- `test/**` — contents of the root test directory.

Built-in rules cover `.env` and `.env.*` (except `.env.example`, `.env.sample`, and `.env.template`), `.npmrc`, `.pypirc`, `.git`, `.ssh`, `id_rsa`, `id_ed25519`, `.key`, `.p12`, `.pfx`, and `credentials.json`. These are filename checks, not proof that secrets are present. Add known safe names to `allow_sensitive` when necessary.


## Validate configuration before scanning

Since version 0.9.0:

```sh
packdelta validate-policy examples/compressed-policy.json --format json
```

The command uses the same strict loader as `check`, does not open the build, and does not access the network. In the JSON report, `baseline_required` indicates whether `--baseline` is needed; `artifact_format` is `any` (directory or supported archive), `archive`, or `zip`; `baseline_format` is `any` (directory, archive, or full saved inventory) or `zip`. Code 0 means a valid policy; code 2 means an input error. Validating requirements does not establish whether a particular build passes the policy.

The [policy JSON Schema](../schemas/policy-v1.schema.json) requires no network and describes all fields. The loader additionally checks duplicate JSON keys, identical patterns with different budgets, exact integer limit types, and path normalization. Repetitions within one pattern list are now rejected; remove duplicates before upgrading (this does not change check semantics). Distinct lists and fnmatch glob syntax, including literal brackets, are preserved.

## Baseline build for comparison

```json
{
  "max_growth_bytes": 1048576,
  "max_expanded_bytes": 52428800
}
```

```sh
packdelta check dist/app-v2.zip --baseline releases/app-v1.zip --policy policy.json
```

If the old archive is no longer available, use its full inventory:

```sh
packdelta inspect releases/app-v1.zip --format json > baseline.json
packdelta check dist/app-v2.zip --baseline baseline.json --policy policy.json
```

The inventory must be UTF-8 with a `.json` extension, generated without filtering and saved from a trusted build. Paths are already normalized, so `--strip-baseline` does not apply. Inventory checksums are not digital signatures.

The first limit measures growth in logical file size in bytes, not compressed size or percentage growth. When a growth limit is set, a missing baseline is an error.

## Pattern budgets

```json
{
  "path_budgets": [
    {"pattern": "assets/**", "max_expanded_bytes": 10485760, "max_growth_bytes": 1048576},
    {"pattern": "**/*.js", "max_expanded_bytes": 2097152}
  ],
  "deny_new_extensions": true
}
```

Each entry contains a unique `pattern` and at least one limit: `max_expanded_bytes`, `max_growth_bytes`, `max_compressed_bytes`, `max_compressed_growth_bytes`. Up to 100 entries are allowed. Rules are applied independently, so a file may participate in multiple budgets. Size is calculated for all matching files, including unchanged ones. If nothing matches, size is zero; a size reduction does not violate a growth limit.

`max_growth_bytes` in any budget and `deny_new_extensions: true` require `--baseline`. Comparisons may use an archive, directory, or full saved inventory. Patterns apply to paths after the specified component stripping for each build.

The new-extension rule compares the set of final filename suffixes across the entire build, case-insensitively. For example, `file.TXT` and `file.txt` have the same extension, `file.tar.gz` has extension `.gz`, and files such as `README`, `.env`, and `file.` are considered extensionless. Any previously absent extension (including no extension) produces one violation per type, with the first path and total number of files of that type. The rule does not analyze MIME types or file contents.

## ZIP compressed size budgets

```json
{
  "max_compressed_bytes": 20971520,
  "max_non_file_bytes": 1048576,
  "max_compressed_growth_bytes": 524288,
  "path_budgets": [
    {"pattern": "assets/**", "max_compressed_bytes": 5242880, "max_compressed_growth_bytes": 262144}
  ]
}
```

```sh
packdelta check new.zip --baseline old.zip --policy examples/compressed-policy.json
```

Sizes come from the ZIP central directory during ordinary full scanning. `max_compressed_bytes` limits the sum of compressed data for all files, while `max_non_file_bytes` limits the remaining container size (headers, directory, comments, and other data). The latter is not apportioned to paths. `max_compressed_growth_bytes` limits the difference in compressed sizes between new and prior builds. In `path_budgets`, these limits apply to the sum of matching files; rules are named `path_max_compressed_bytes` and `path_max_compressed_growth_bytes`.

All new rules require a ZIP container (including wheel and APK). A compressed data growth limit requires a ZIP baseline. Directories, TAR, and `inspect` inventories cannot be used to calculate compressed growth. Saved inventories remain valid for ordinary logical growth, even with an absolute compressed size budget for the new build. Limits are nonnegative integers; equality passes and reductions do not violate growth limits.

[Compressed size details](compression.md).

## Duplicate budget

```json
{
  "max_redundant_bytes": 1048576,
  "max_duplicate_files": 5
}
```

Files with identical size and SHA-256 form a group. For a group of N files of size S, N−1 copies are redundant, with logical size S × (N−1). Totals are summed across all groups. For example, three copies of a 1024-byte file yield two redundant copies and 2048 redundant bytes. Two copies of an empty file yield one redundant copy and zero bytes.

Limits are independent; equality is allowed, and exceeding a limit creates a violation with `rule` equal to the field name, `actual`, `limit`, `excess`, and `unit` (`bytes` or `files`). Hashes are calculated during ordinary scanning; files do not need to be read again. No baseline is required. This estimates logical size, not guaranteed savings after compression.

To see redundant copy paths, use `packdelta duplicates artifact`. The policy does not delete files and applies to the entire build.

## JSON output

Use `--format json` for automation. Schema version 1 includes the command name and full inventory, comparison results with statistics and individual file changes, or check results with a violation list. File sizes and hashes are identical across platforms; availability of executable permission information depends on format and platform.

In a `check` report, violations retain `rule`, `path`, and `message`. Version 0.4 added:

| Field | When present |
| --- | --- |
| `actual`, `limit`, `excess`, `unit` | Numeric constraints: actual value, threshold, difference, and unit (`bytes` or `files`) |
| `baseline` | Size of matching baseline files for growth constraints; `actual` then represents growth itself |
| `pattern` | Path budgets, required and forbidden patterns |
| `extension` | `new_extension` rule; an empty string means no extension |

For path budgets, rule identifiers are `path_max_expanded_bytes`, `path_max_growth_bytes`, `path_max_compressed_bytes`, and `path_max_compressed_growth_bytes`. The `finding_counts` field contains the number of violations per rule even if the human-readable report is limited by `--limit`. JSON is not truncated. With `--save-report report.json`, the full result is saved on code 0 or 1 regardless of stdout format. Scan errors (code 2) produce no report. The machine-readable schema and examples are described in the [JSON contract](json-contract.md). Existing policies and exit codes are retained; JSON consumers should ignore unfamiliar fields.

The `inspect` and `diff` commands have `--include` and `--exclude` options. When used, `selection` contains patterns and metrics for complete builds, while main metrics relate only to selected files. The archive size field for the selected scope is `null`. The `check` command does not accept filters; policy applies to the entire build.
