# Changelog

## 1.0.0 — in development

- Documentation and repository-maintained messages now use English; refreshed the README banner and reproducible terminal demo.

- dev2: Stream JSON in chunks without an additional full report string; compact entry, change, and violation models.
- dev2: Isolated wheel/zipapp builds, fixed packaging time, automatic manifest, and SHA-256 comparison of two independent builds.
- dev2: Measure peak Python allocations; save benchmark results and candidate bundles in CI.

- dev1: Descriptor-based directory traversal on supported POSIX systems, directory identity checks during recursion, and substitution regression tests.
- dev1: Automated upgrade and rollback checks against the published zipapp with SHA-256 verification, including saved-data compatibility.

- TAR opens through a verified descriptor; archive state is checked before and after reading. The decoded stream is read through EOF using the existing limit.
- ZIP: contradictory STORED sizes, encrypted entries, and directories containing data are rejected during ordinary scanning.
- Expanded corrupt archive regressions and release package checks on three operating systems.
- Prepared the stable release contract and acceptance guide.

## 0.9.0

- Expanded wheel and zipapp checks: configuration errors and same-size manifest changes are tested in installed release packages.
- `manifest-diff` — compare two strictly validated manifests by path, size, and SHA-256, with summary mode, all report formats, and `--fail-on-change`.

- `validate-policy` — validate configuration before reading an artifact, with JSON Schema and format/baseline requirements.
- CLI contract, compatibility tests for releases 0.2.1, 0.6.0, and 0.7.0, and wheel and zipapp checks in CI.

## 0.8.0

- `diff --zip-metadata` — compare ZIP entry properties and order; diagnose comments and extra fields without exposing their contents.
- ZIP policies: `max_compressed_bytes`, `max_non_file_bytes`, `max_compressed_growth_bytes`, and per-pattern compressed size and growth budgets.
- `check --save-report` — atomically save complete JSON on exit codes 0 and 1 regardless of stdout format.
- GitHub Action: `report-output`, `report` output, and optional bounded violation annotations.
- Extended the JSON contract without changing the schema version; added compatibility and release scenario checks.

## 0.7.0

- `compression` command — compressed ZIP file size, compression ratio, separate overhead accounting, filters, and summary mode.
- `diff --compressed` — changes in packed size and compression methods, including unchanged content, grouping, and summary reports.
- `manifest` and `verify-manifest` — atomically create and verify a list of sizes and SHA-256 hashes for explicitly specified files.
- ZIP is scanned through a verified file descriptor, with archive state checked before and after reading.
- Extended the JSON contract, format tests, and release checks; retained schema 1 and ordinary diff compatibility.

## 0.6.0

- `diff --detect-renames` — unambiguous renames and moves by size and SHA-256, including filters, saved inventories, and compact modes.
- `check` — `max_redundant_bytes` and `max_duplicate_files` limits with numeric diagnostics.
- Published JSON Schema for all commands and report variants, validated examples, and a compatibility test for a version 0.2.1 inventory.
- Without new flags, the CLI and existing JSON fields remain unchanged; runtime still has no third-party dependencies.

## 0.5.0

- `verify-wheel` checks RECORD against archive files, sizes, and secure hashes.
- `duplicates` detects exact size and SHA-256 matches in archives, directories, and saved inventories.
- `validate-inventory` validates the structure and limits of a full inventory.
- `check --save-inventory` saves an inventory after a successful check without replacing an existing file.
- The GitHub Action supports the `inventory-output` input and `inventory` output; added an example of passing an inventory between releases.
- Releases are verified against RECORD before publication; the published Action verifies inventory creation on success and absence on failure.

## 0.4.0

- `metadata-diff` compares declared versions, dependencies, environment requirements, and tags for npm and wheels.
- New policy rules `path_budgets` and `deny_new_extensions` control selected path growth and new extensions relative to a baseline.
- JSON violations for numeric rules include the actual value, limit, excess, and unit.
- CI reports show the result for each rule, including when row counts are capped.
- Added tests for policy-rejected builds when verifying the published Action.

## 0.3.0

- Added `metadata` for npm packages and Python wheels: dependencies, version, license, and environment requirements.
- Directory grouping for comparisons via `--group-by` (depth 1 to 5).
- `--summary-only` avoids building a detailed change list.
- `--progress` reports reading progress for large builds to stderr.
- Removed duplicate path indexing during scans without path stripping; comparisons use a sequential merge of sorted lists.
- Reduced the cost of producing JSON and bounded text reports.
- Added a reproducible performance benchmark and tests for new modes.

## 0.2.1

- Fixed GitHub Action messages on Windows with non-UTF-8 console encoding.
- Added a regression check for CP1252 console output.

## 0.2.0

- `diff` accepts saved JSON inventories for both sources; `check --baseline` also accepts an inventory.
- Added repeatable `--include` and `--exclude` options for inspection and comparison.
- Filtered JSON reports separately include full-build metrics.
- Validate schema, hashes, sizes, paths, and limits when loading a saved inventory.
- Added reusable GitHub Action with SHA-256 verification and Markdown report in the job summary.
- Expanded tests and usage examples.

## 0.1.0

- Inspect archives and directories, computing SHA-256 for each file.
- Compare build contents and total file size changes.
- Validate JSON policy and detect suspicious filenames.
- Text, JSON, Markdown, and standalone HTML reports.
- Portable zipapp, wheel package, and release checksums.
