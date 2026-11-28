<p align="center">
  <img src=".github/assets/wordmark.svg" alt="Packdelta" width="680">
</p>

<p align="center">
  <b>Know exactly what you're shipping.</b>
</p>

<p align="center">
  <a href="https://github.com/Onmaynec/packdelta/actions/workflows/ci.yml"><img src="https://github.com/Onmaynec/packdelta/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
  <a href="https://github.com/Onmaynec/packdelta/releases/latest"><img src="https://img.shields.io/github/v/release/Onmaynec/packdelta" alt="Latest release"></a>
  <a href="LICENSE"><img src="https://img.shields.io/github/license/Onmaynec/packdelta" alt="License"></a>
</p>

Packdelta inspects the artifact that leaves your machine, not the source tree that produced it. Compare two releases, track down a size regression, and catch files that should never have been packaged.

It runs locally, reads without extraction, and has no runtime dependencies beyond Python.

<p align="center">
  <img src=".github/assets/demo.svg" alt="Packdelta comparing two release archives" width="840">
</p>

## Install

Download the portable `packdelta-0.1.0.pyz` from [Releases](https://github.com/Onmaynec/packdelta/releases) and run:

```sh
python packdelta-0.1.0.pyz --help
```

Or install the release wheel:

```sh
python -m pip install packdelta-0.1.0-py3-none-any.whl
packdelta --version
```

Python 3.10 or newer is required. On Windows, use `py -3` if `python` is not on PATH. To build from a local checkout, run `python -m pip install .`.

## Usage

Inspect an archive:

```sh
packdelta inspect dist/app.zip
```

Compare an old release against a new one:

```sh
packdelta diff releases/app-v1.zip dist/app-v2.zip
```

Package directories and archives use the same comparison model. To ignore a versioned wrapper directory, strip one path component from each archive:

```sh
packdelta diff v1.tgz v2.tgz --strip-before 1 --strip-after 1
```

Content changes are detected even if sizes match. The total expanded and packed size deltas are reported separately. Archive compression, timestamps and member order are not treated as content changes. Executable-bit changes are detected when both inputs expose that metadata.

## Check in CI

By default, `check` flags a small set of suspicious filenames, including `.env`, `.npmrc`, private-key names and files inside `.git`. For other requirements, commit a policy to your project:

```json
{
  "max_expanded_bytes": 52428800,
  "max_file_bytes": 10485760,
  "require": ["LICENSE*", "README*"],
  "forbid": ["**/*.map", "**/test/**"]
}
```

```sh
packdelta check dist/app.zip --policy release-policy.json
```

A failed check exits with code 1. Add `--baseline old.zip` and set `max_growth_bytes` in the policy to enforce a size growth budget relative to the previous artifact.

For an npm package, run `npm pack` first and pass the generated `.tgz` to Packdelta. Use `--strip-components 1` on an archive with a `package/` wrapper if your policy matches package-relative paths.

See [policy reference](docs/policy.md) for all fields, pattern syntax and examples.

## Reports

All commands accept `--format text|json|markdown|html`.

```sh
packdelta diff old.zip new.zip --format html > report.html
packdelta check dist/app.zip --format markdown >> "$GITHUB_STEP_SUMMARY"
packdelta inspect dist/app.zip --format json > inventory.json
```

The text, Markdown and HTML reports show up to 50 rows by default. Use `--limit 200` for more. JSON always includes the complete result and carries a `schema_version` field. It includes no file contents.

## Supported inputs

| Format | Extensions |
| --- | --- |
| Directory | Any local directory |
| ZIP | .zip, .whl, .jar, .war, .apk, .aab, .pyz |
| TAR | .tar, .tar.gz, .tgz, .tar.bz2, .tbz2, .tar.xz, .txz |

Packdelta treats these as file containers. It does not parse package-specific manifests, native binaries, or nested archives.

## Exit codes

| Code | Meaning |
| --- | --- |
| 0 | Scan completed; check passed |
| 1 | Policy violation, or differences with `diff --fail-on-change` |
| 2 | Invalid usage, unreadable input, invalid archive, or scan limit exceeded |
| 130 | Interrupted |

## Limits and safety

The default scan limits are 100,000 entries, 512 MiB per file, 2 GiB expanded total and 2 GiB archive size. Change them with `--max-entries`, `--max-member-bytes`, `--max-total-bytes` or `--max-input-bytes`. TAR metadata also has separate bounds. All sizes are in bytes.

Directory entries are used for path validation but don't count toward displayed file totals. Links, sparse TAR members, special files, unsafe and conflicting paths are rejected. Duplicate and case-insensitive path conflicts are rejected for portability even on case-sensitive filesystems. Directory scans include hidden files and do not respect .gitignore.

Size means logical file bytes, not allocated filesystem blocks or compressed bytes per member. No extraction or execution occurs. Filename checks are not a secret scanner; archives can still contain credentials under unexpected names. Scan your own build artifacts rather than treating this as a sandbox for untrusted archives.

## Development

```sh
python -m pip install -e .
python -m unittest discover -s tests -v
python examples/make_demo.py
packdelta diff demo/app-v1.zip demo/app-v2.zip --strip-before 1 --strip-after 1
```

See [contributing](CONTRIBUTING.md), [security](SECURITY.md), [changelog](CHANGELOG.md) and the [roadmap](docs/roadmap.md).

MIT licensed.
