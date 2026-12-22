# Packdelta 1.0 acceptance

Version 1.0.0.dev2 is a development candidate, not a published release. The stable interface is established only after acceptance. Contracts: [CLI](cli-contract.md), [JSON](json-contract.md), [policies](policy.md).

## Guarantees after acceptance

- Python 3.10+, Linux, Windows, macOS; no network access or third-party dependencies during CLI execution.
- Report schema 1 and codes 0/1/2/130. New report fields may be added; incompatible changes require a new format version and migration instructions.
- Archives are neither extracted nor executed. Size and entry-count limits apply by default. The tool is not a sandbox, content-based secret scanner, or signature verification system.

## Pre-release checks

1. Complete 0.9.0 publication and the Action smoke test.
2. Pass the CI matrix and wheel/zipapp checks on all three operating systems.
3. Compare old and new CLI reports on your own ZIP, TAR, wheel, npm, and directory builds; check passing and rejected policies, saved inventories and manifests, limits, and corrupt inputs. Record results.
4. Verify upgrade and rollback in separate environments: retain the prior wheel/zipapp and unchanged inputs. Do not modify published tags.
5. After acceptance, remove the dev suffix, synchronize the Action, examples, and docs, prepare v1.0.0 notes, and follow the [release procedure](maintainers.md).
6. Verify SHA-256, release-manifest.json, and the published Action. Only then consider the release stable.

## Automated migration check

```sh
python scripts/build_release.py
python scripts/test_upgrade.py --previous v0.8.0
```

The script downloads only the explicitly selected published zipapp and SHA256SUMS.txt, verifies the checksum, and runs old and new CLIs in separate processes. It compares reports on the published zipapp, new wheel, and test ZIP/TAR/directories, checks old inventories and manifests with the new CLI, and repeats verification with the old version after rollback. Network access is required only for this acceptance script, not the CLI. After 0.9.0 is released, repeat with `--previous v0.9.0`. For your own verified packages, supply `--previous-app PATH --previous-sha256 HEX` without downloading.

## Reproducibility and performance

```sh
python scripts/build_release.py --verify-reproducible
python scripts/benchmark.py --files 10000 --runs 3 --measure-memory
```

Builds run twice from clean source snapshots using the same local toolchain. SHA-256 hashes of the wheel, zipapp, checksum file, and manifest are verified; only then is the bundle moved to dist. This does not guarantee identical bytes across operating systems or Python/setuptools/zlib versions. Pin the environment for comparisons.

The benchmark measures median time separately from tracemalloc; peak_python_bytes is peak tracked Python allocations, not process RSS. CI saves results and candidate packages as temporary artifacts without publishing a release. There are no fixed timing thresholds yet.

CI checks do not replace acceptance testing on real builds. If blocking defects are found, retain the dev version and fix them before tagging.
