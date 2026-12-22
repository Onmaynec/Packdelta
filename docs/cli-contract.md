# CLI contract and transition to 1.0

This document establishes expected behavior in version 0.9.0 and criteria for the stable 1.0.0 release. The previous upgrade release is v0.8.0; use v0.9.0 after the verified tag is published. Do not reuse published versions or tags for new artifacts.

## Commands

| Command | Input | Result |
| --- | --- | --- |
| inspect | Directory/archive | Full or filtered inventory, logical sizes, and SHA-256 |
| diff | Two directories, archives, or saved inventories | File changes; optional grouping and summary mode |
| check | Directory/archive, optional policy and baseline | Violations with numeric values, report/inventory saving |
| metadata / metadata-diff | npm or wheel | Limited metadata set or its diff |
| verify-wheel | Wheel | RECORD verification |
| duplicates | Directory/archive/full inventory | Exact duplicate groups |
| validate-inventory | Full JSON inventory | Structural validation |
| compression | ZIP | Compressed sizes and methods |
| manifest / verify-manifest | Explicit relative paths and manifest | Create/verify SHA-256 |
| manifest-diff (0.9) | Two manifests | Changes in relative paths, hashes, and sizes |
| validate-policy (0.9) | Policy JSON | Validation and build requirements |

`--format json` outputs machine-readable JSON; text, Markdown, and HTML are for humans. `--limit` does not truncate JSON. Input errors go to stderr, as does progress. Argument parsing is handled by the CLI, not the shell.

## Exit codes

- 0: command completed successfully (policy/integrity check passed).
- 1: check/verify-manifest/verify-wheel violations, differences with --fail-on-change, or duplicates with --fail-on-duplicates. Without the respective flag, differences alone are not a diff error.
- 2: invalid argument, invalid input, limit exceeded, or inaccessible source.
- 130: interrupted by the user during execution.

## Formats

The [report schema 1](../schemas/report-v1.schema.json) allows new fields without changing the meaning of existing ones; program and schema versions are independent. Full `inspect` as baseline input, manifests, and [policies](../schemas/policy-v1.schema.json) are validated more strictly: do not add arbitrary fields to saved inputs. Incompatible changes require a new format version and migration instructions.

Not guaranteed stable: human-readable formatting, diagnostic order across different rules, format/rename detection heuristics for ambiguous data, processing speed, and optional diagnostic options. Network sources and additional archive formats remain outside the stable contract. The tool does not execute files and does not replace verifying a trusted source or digital signature.

## Upgrading

1. Save the previous wheel or zipapp and the policies, manifests, and full inventories you use.
2. Install the newly published wheel in a separate environment with Python 3.10+ or run the zipapp alongside the old one. For development, pip install from a verified main checkout; do not mix published and dev-version files.
3. Verify --version and the release SHA256SUMS.txt; run --help, validate-inventory, and verify-manifest against old data. Before updating the GitHub Action, pin the old tag; after the new tag is released, switch to it in a test branch.
4. On 0.9, run validate-policy, remove identical patterns within each list, and fix invalid paths. Repeat check against the old baseline and compare JSON and exit codes.
5. If results differ unexpectedly, save reports, revert to the previous zipapp/environment, and open an issue with a minimal example. Formats are not automatically migrated.

## 1.0 readiness criteria

- All format and exit code commitments are covered by regression tests, including published 0.2.1, 0.6.0, and 0.7.0 data.
- CI passes on supported OS and Python versions; packages pass separate installation, content, and version checks.
- Release notes, SHA-256, manifest, and verified wheel/zipapp are published. Tag, program version, Action, and release examples agree.
- No known blocking compatibility or integrity defects; upgrades, rollbacks, and limits are fully verified against real builds.
- 1.0 is not considered released until publication has been verified and discovered blockers have been closed.
