# JSON report contract

All commands with `--format json` return one JSON object to stdout on exit code 0 or 1. Input errors, exceeded scan limits, and interruptions need not return JSON; diagnostics go to stderr. Check the exit code before attempting to parse stdout.

Schema: [report-v1.schema.json](../schemas/report-v1.schema.json), JSON Schema Draft 2020-12. It describes the result structure for version 0.9.0, including optional fields and report variants. The schema is self-contained: all references are local and validation requires no network.

## Commands and examples

| Command | JSON examples |
| --- | --- |
| `inspect` | [Full](../schemas/examples/inspect.json), [filtered](../schemas/examples/inspect-filtered.json) |
| `diff` | [Ordinary](../schemas/examples/diff.json), [renames](../schemas/examples/diff-renames.json), [groups](../schemas/examples/diff-groups.json), [filtered summary](../schemas/examples/diff-summary.json) |
| `check` | [Pass](../schemas/examples/check-pass.json), [violations](../schemas/examples/check-fail.json) |
| `metadata` | [npm](../schemas/examples/metadata-npm.json), [wheel](../schemas/examples/metadata-wheel.json) |
| `metadata-diff` | [npm](../schemas/examples/metadata-diff-npm.json), [wheel](../schemas/examples/metadata-diff-wheel.json) |
| `verify-wheel` | [Pass](../schemas/examples/verify-wheel.json), [RECORD mismatch](../schemas/examples/verify-wheel-fail.json) |
| `duplicates` | [Full](../schemas/examples/duplicates.json), [filtered](../schemas/examples/duplicates-filtered.json) |
| `validate-policy` | [Policy requirements](../schemas/examples/validate-policy.json) |
| `validate-inventory` | [Pass](../schemas/examples/validate-inventory.json) |
| `compression` | [Full](../schemas/examples/compression.json), [filtered summary](../schemas/examples/compression-summary.json) |
| `diff --zip-metadata` | [Detailed](../schemas/examples/diff-zip-metadata.json), [groups and compression](../schemas/examples/diff-zip-metadata-groups.json), [summary](../schemas/examples/diff-zip-metadata-summary.json) |
| `check` with ZIP budgets | [Violations](../schemas/examples/check-compressed-fail.json) |
| `diff --compressed` | [Detailed](../schemas/examples/diff-compressed.json), [groups](../schemas/examples/diff-compressed-groups.json), [summary](../schemas/examples/diff-compressed-summary.json) |
| `manifest` | [Manifest](../schemas/examples/manifest.json) |
| `manifest-diff` | [Full](../schemas/examples/manifest-diff.json), [summary](../schemas/examples/manifest-diff-summary.json) |
| `verify-manifest` | [Pass](../schemas/examples/verify-manifest.json), [violations](../schemas/examples/verify-manifest-fail.json) |

Examples were produced by running the CLI on small, reproducible test archives. The tests recreate these archives, compare actual results with the examples, and check them using a real JSON Schema validator.

## Reading reports

- `schema_version` is the integer report format version, not the program version. Currently 1.
- `command` determines the field set. For `diff`, also consider `detail`: absence means individual file changes, `summary` means totals only, and `groups` means directory groups.
- All size values are integer bytes. Deltas may be negative; `archive_bytes` and `archive_delta_bytes` may be `null` if unavailable.
- `selection.full` contains sizes and file counts before filtering. Main metrics relate to selected files.
- `executable: null` means executable permission information is unavailable, not that execution is forbidden.
- For policy violations, use `rule` and structured fields. `message` is intended for humans and should not be parsed as a protocol.
- An omitted optional field differs from zero, an empty array, or `null`. For example, absence of `counts.renamed` means rename detection is disabled.
- The `zip_metadata` object in `diff` appears only with `--zip-metadata`; order, fields, and structure are described in the [reference](reproducibility.md).
- The `compression` object in `diff` is added only with `--compressed`. Change structure, ratio, and limitations are described in the [reference](compression.md).
- A manifest is independently validated against the [input format](manifests.md); `verify-manifest` returns the checked file count and violations.
- `--limit` does not truncate JSON; the chosen comparison mode and filters may affect its contents.

## Structural validation

From the repository root (the third-party dependency is needed only for schema validation, not for running Packdelta):

```sh
python -m pip install -r requirements-test.txt
python -m unittest discover -s tests -v
```

In your own application, use any Draft 2020-12 validator. The schema checks types and field structure but does not prove arithmetic correctness, hashes matching archive contents, or path safety. Use `packdelta validate-inventory` for full saved inventory validation. Checking files requires the original trusted artifact.

## Compatibility

Within schema 1, new fields and commands may be added without removing or changing the meaning of existing fields. Consumers should ignore unknown fields, check `command` and `schema_version`, and handle unknown enum values explicitly. The schema describes the current CLI version; new commands and variants may require a newer revision of schema 1. Incompatible structural changes will increase the schema version.

A saved full `inspect` is a separate input format with stricter requirements. For baseline use, do not add fields to `artifact` and `files` entries, apply filters, or modify paths or hashes. The version 0.2.1 report is stored in [test data](../tests/fixtures/inspect-v0.2.1.json) and verified by the current `validate-inventory` command and comparison against the source archive. The inventory is unsigned and does not establish release provenance.
