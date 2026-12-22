<p align="center">
  <img src=".github/assets/wordmark.svg" alt="Packdelta" width="840">
</p>

<p align="center">
  <b>Inspect release contents before publishing.</b>
</p>

<p align="center">
  <a href="https://github.com/Onmaynec/packdelta/actions/workflows/ci.yml"><img src="https://github.com/Onmaynec/packdelta/actions/workflows/ci.yml/badge.svg" alt="CI checks"></a>
  <a href="https://github.com/Onmaynec/packdelta/releases/latest"><img src="https://img.shields.io/github/v/release/Onmaynec/packdelta" alt="Latest release"></a>
  <a href="LICENSE"><img src="https://img.shields.io/github/license/Onmaynec/packdelta" alt="License"></a>
</p>

Packdelta inspects the finished build your users will receive, not the source code. Compare releases, find the causes of archive size growth, and identify files that should never ship.

The tool runs locally without extracting archives and requires nothing beyond Python.

<p align="center">
  <img src=".github/assets/demo.svg" alt="Packdelta diff command showing two additions, one removal, three modifications, and 3.0 MiB of logical size growth" width="840">
</p>

## Installation

The 1.0 preparation branch is at version `1.0.0.dev2`; the installation examples refer to the previous 0.9.0 release once published. [1.0 acceptance criteria](docs/production-readiness.md).

Version 0.9.0 introduces the `manifest-diff` and `validate-policy` commands. Built packages are available in Releases after the corresponding tag is published. [CLI contract and upgrades](docs/cli-contract.md).

Download the portable `packdelta-0.9.0.pyz` from [Releases](https://github.com/Onmaynec/packdelta/releases) and run:

```sh
python packdelta-0.9.0.pyz --help
```

Alternatively, install the prebuilt wheel:

```sh
python -m pip install packdelta-0.9.0-py3-none-any.whl
packdelta --version
```

Python 3.10 or later is required. On Windows, replace `python` with `py -3` if Python is not on your PATH. To install from a local checkout, run `python -m pip install .`.

## Usage

Inspect an archive:

```sh
packdelta inspect dist/app.zip
```

Compare an older release with a newer one:

```sh
packdelta diff releases/app-v1.zip dist/app-v2.zip
```

Archives and directories are handled alike. To ignore an outer directory whose name contains the version number, strip the first path component from each archive:

```sh
packdelta diff v1.tgz v2.tgz --strip-before 1 --strip-after 1
```

Content changes are detected even when file sizes are identical. Changes in total file size and archive size are reported separately. Compression level, timestamps, and entry order are not considered content changes. Changes to executable permissions are detected if both sources provide the relevant metadata.

### Renames and moves

If a file changes path but retains its content, it can be reported in a separate category:

```sh
packdelta diff old.zip new.zip --detect-renames
packdelta diff old.zip new.zip --detect-renames --group-by 1 --format json
```

Only unambiguous pairs of removed and added files are matched by size and SHA-256. Ambiguous pairs remain separate additions and removals. Without the flag, behavior is unchanged; a move counts as a change with `--fail-on-change`. [Report details](docs/reports.md).

### Compressed size

```sh
packdelta compression dist/app.zip
packdelta compression dist/app.whl --include "assets/**" --summary-only
packdelta diff old.zip new.zip --compressed --format html > report.html
```

For ZIP containers (including wheel, APK, and JAR), Packdelta reports the compressed data size of individual files separately from the rest of the archive. With `--compressed`, it also compares compressed sizes and compression methods, even if contents are unchanged. [Compression reference](docs/compression.md).

### ZIP build reproducibility

```sh
packdelta diff old.zip new.zip --zip-metadata --compressed --fail-on-change
```

This mode reports changes to timestamps, flags, attributes, methods, extra fields, and central directory entry order. Comments are compared without displaying their contents. It diagnoses differences rather than proving byte-for-byte reproducibility. [Reference](docs/reproducibility.md).

### Compare without the old archive

Save an inventory before deleting the previous build:

```sh
packdelta inspect releases/app-v1.zip --format json > v1.json
packdelta diff v1.json dist/app-v2.zip
```

The JSON records paths, sizes, SHA-256 hashes, and available executable permission information. Both `diff` arguments can be such inventories. An inventory also works with `check --baseline v1.json`. Save it in UTF-8 with the `.json` extension and use only trusted source data: the file is unsigned and does not establish build provenance on its own. If you need `--strip-components`, specify it when creating the inventory.

### Path filtering

```sh
packdelta inspect dist/app.zip --include "src/**" --exclude "**/*.map"
packdelta diff old.zip new.zip --include "**/*.js" --include "**/*.css" --fail-on-change
```

Quote patterns to prevent shell expansion. Multiple `--include` patterns are combined, while `--exclude` takes precedence. The syntax matches [policy patterns](docs/policy.md). Filtering only changes the report scope: all archive entries are validated, while `--fail-on-change` considers selected paths. The archive size itself is not apportioned among selected files. A filtered JSON report cannot be used as a complete comparison inventory.

### Large builds

Identify which directories account for size growth without listing thousands of paths:

```sh
packdelta diff old.zip new.zip --group-by 1
packdelta diff old.zip new.zip --group-by 2 --format markdown
packdelta diff old.zip new.zip --summary-only --fail-on-change
packdelta inspect dist/app.zip --progress --format json > inventory.json
```

Grouping shows total file sizes before and after in directories with changes. `--summary-only` keeps only overall statistics; both modes still detect content changes. `--progress` prints reading progress to stderr without disrupting the report format. [Compact reports](docs/reports.md).

### Package metadata

```sh
packdelta metadata my-package-1.0.0.tgz
packdelta metadata my_package-1.0.0-py3-none-any.whl --format json
```

For npm, dependencies, license, and environment requirements are available; for wheels, name, version, Python requirements, dependencies with markers, and compatibility tags are available. Packages are not installed, and source code and scripts are not executed. The command reads only selected manifest fields. [Fields and limitations](docs/metadata.md).

Check changes in dependencies and requirements between two releases:

```sh
packdelta metadata-diff app-1.0.0.tgz app-1.1.0.tgz
packdelta metadata-diff old.whl new.whl --format markdown --fail-on-change
```

Differences are based on declared values, without resolving dependencies or evaluating version ranges. When comparing wheels, requirements for the same distribution with different markers are retained.

### Wheel integrity verification

```sh
packdelta verify-wheel dist/app-1.0.0-py3-none-any.whl
```

Checks file membership, sizes, and hashes declared in RECORD. The archive is not installed. This checks internal consistency, not package provenance. [Details](docs/wheel-record.md).

### Duplicate content

```sh
packdelta duplicates dist/app.zip --format markdown
packdelta duplicates inventory.json --include "assets/**" --fail-on-duplicates
```

Files are grouped by size and SHA-256. The report shows the number of redundant copies and their logical size; actual space savings after removal depend on packaging. Filters and complete saved inventories are supported.

### Release file manifest

```sh
packdelta manifest dist app.zip app.whl --output release.json --format json
packdelta verify-manifest dist release.json app.zip app.whl
packdelta manifest-diff old-release.json release.json --summary-only
```

Specify a root directory and relative names of finished files. The manifest records each file's size and SHA-256, and the generated list can ship with the release. Verification detects missing, changed, and unexpected files in the specified list. The manifest is not a digital signature. [Details and CI example](docs/manifests.md).

## CI checks

By default, `check` detects several suspicious filenames, including `.env`, `.npmrc`, private key names, and contents of `.git`. For additional requirements, add a policy file to your repository:

```json
{
  "max_expanded_bytes": 52428800,
  "max_file_bytes": 10485760,
  "require": ["LICENSE*", "README*"],
  "forbid": ["**/*.map", "**/test/**"]
}
```

```sh
packdelta validate-policy release-policy.json --format json
packdelta check dist/app.zip --policy release-policy.json
```

`validate-policy` validates the configuration and reports baseline and format requirements without scanning an artifact.

A policy violation causes exit code 1. Specify `--baseline old.zip` and the `max_growth_bytes` policy option to limit size growth relative to the previous build.

For npm packages, first run `npm pack` and pass the resulting `.tgz` archive to Packdelta. If rules use paths relative to the package root, use `--strip-components 1` to remove the outer `package/` directory.

Since version 0.4, you can limit growth for individual directories or file types:

```json
{
  "path_budgets": [
    {"pattern": "assets/**", "max_expanded_bytes": 10485760, "max_growth_bytes": 1048576},
    {"pattern": "**/*.js", "max_growth_bytes": 262144}
  ],
  "deny_new_extensions": true
}
```

```sh
packdelta check dist/app.zip --baseline previous.json --policy release-policy.json
```

The violation report includes the actual value, limit, and excess.

To control redundant content copies in CI, add independent limits to the policy:

```json
{
  "max_redundant_bytes": 1048576,
  "max_duplicate_files": 5
}
```

The first limit constrains the logical size of redundant copies, and the second constrains their count (excluding the first instance in each group). Empty duplicates count only toward the number of copies.

For ZIP, you can enforce compressed data size and remaining container size:

```json
{
  "max_compressed_bytes": 20971520,
  "max_non_file_bytes": 1048576,
  "path_budgets": [
    {"pattern": "assets/**", "max_compressed_bytes": 5242880}
  ]
}
```

Compressed growth budgets require an older ZIP archive because a saved `inspect` inventory does not store packaging information. [All rules](docs/policy.md).

After a successful policy check, you can immediately save a complete inventory for the next build:

```sh
packdelta check dist/app.zip --policy release-policy.json --save-inventory current.json
packdelta validate-inventory current.json
```

To save the full `check` result regardless of policy violations, add `--save-report report.json`. The new report does not overwrite an existing file.

The file is written atomically; existing files are not overwritten. For details and an example of passing an inventory between releases, see [saved inventories](docs/inventories.md). All options, pattern syntax, and examples are in the [policy reference](docs/policy.md).

### GitHub Actions

Add a step after building the artifact:

```yaml
- uses: Onmaynec/packdelta@v0.9.0
  with:
    artifact: dist/app.zip
    policy: release-policy.json
    report-output: packdelta-report.json
    annotations: "true"
```

The Action downloads the specified zipapp version, verifies SHA-256, checks the build, and adds a report to the job summary. A policy violation fails the step; the full JSON can be saved and uploaded as an artifact even with exit code 1. See [Action inputs and outputs](docs/github-action.md) and the [example workflow](examples/github-actions.yml).

## Reports

All commands support `--format text|json|markdown|html`.

```sh
packdelta diff old.zip new.zip --format html > report.html
packdelta check dist/app.zip --format markdown >> "$GITHUB_STEP_SUMMARY"
packdelta inspect dist/app.zip --format json > inventory.json
```

Text, Markdown, and HTML reports contain up to 50 rows per table by default. Use `--limit 200` to increase the number of rows. JSON contains the complete result for the selected scope and report mode, along with the `schema_version` field. Filtering adds a `selection` field with information about the full build. Ordinary reports do not display file contents; `metadata` and `metadata-diff` return selected manifest fields. Integrity and duplicate reports do not display content.

For integrations, see the [JSON version 1 contract](docs/json-contract.md), machine-readable [schema](schemas/report-v1.schema.json), and [example results](schemas/examples).

## Supported formats

| Format | Extensions |
| --- | --- |
| Directory | Any local directory |
| ZIP | .zip, .whl, .jar, .war, .apk, .aab, .pyz |
| TAR | .tar, .tar.gz, .tgz, .tar.bz2, .tbz2, .tar.xz, .txz |
| Saved inventory | .json (for `diff`, `duplicates`, `validate-inventory`, and `check --baseline`) |

The `inspect`, `diff`, and `check` commands treat builds as file containers. The `metadata` and `metadata-diff` commands additionally recognize npm and wheels. The tool does not analyze executables or nested archives.

## Exit codes

| Code | Meaning |
| --- | --- |
| 0 | Scan completed, check passed |
| 1 | Policy violation or differences with `diff --fail-on-change`, `metadata-diff --fail-on-change`, or `manifest-diff --fail-on-change`; duplicates with `duplicates --fail-on-duplicates`; RECORD or manifest mismatches; packaging changes with `diff --compressed --fail-on-change` |
| 2 | Usage error, inaccessible source, invalid archive, or scan limit exceeded |
| 130 | Interrupted |

## Limitations and security

Default scan limits: 100,000 entries, 512 MiB per file, 2 GiB total file size, and 2 GiB archive size. Change them with `--max-entries`, `--max-member-bytes`, `--max-total-bytes`, or `--max-input-bytes`. TAR metadata has separate limits. Reading a saved JSON inventory has an additional 64 MiB limit. Size options are specified in bytes.

Directory entries participate in path validation but are not counted as files. Links, sparse TAR entries, special files, invalid paths, and conflicting paths are rejected. Duplicate paths and case-insensitive conflicts are prohibited even on case-sensitive file systems. Directory scans include hidden files and do not apply `.gitignore` rules.

Without compression analysis, file size means logical size, not disk usage. The `compression` command and `diff --compressed` separately report ZIP entry compressed size. Files are neither extracted nor executed. Filename checks are not a substitute for secret scanning: credentials can be stored under arbitrary names. Inspect your own or trusted builds; do not use the tool as a sandbox for untrusted archives.

## Development

```sh
python -m pip install -e .
python -m pip install -r requirements-test.txt
python -m unittest discover -s tests -v
python examples/make_demo.py
packdelta diff demo/app-v1.zip demo/app-v2.zip --strip-before 1 --strip-after 1
python scripts/benchmark.py --files 10000 --runs 3
```

Additional resources: [contributing](CONTRIBUTING.md), [security](SECURITY.md), [changelog](CHANGELOG.md), and [roadmap](docs/roadmap.md).

The project is licensed under the MIT License.
