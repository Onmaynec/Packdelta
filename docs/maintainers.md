# Release procedure

1. For development, use the next version with a `.devN` suffix and leave published links unchanged. Before releasing, remove the suffix in `pyproject.toml` and `src/packdelta/__init__.py`, update the Action version, fallback in `scripts/action_check.py`, README, and examples.
2. Update `CHANGELOG.md` and create `docs/releases/vX.Y.Z.md`.
3. Run tests and build the release files locally with Python 3.12:

       python -m pip install "setuptools>=77" wheel
       python -m pip install --no-build-isolation .
       python -m pip install -r requirements-test.txt
       python -m unittest discover -s tests -v
       python scripts/build_release.py --verify-reproducible

4. Run `python scripts/test_release_contract.py`: check wheel/zipapp contents, versions, checksums, and offline installation in a clean environment.
5. Wait for successful CI checks for the release commit.
6. Create and push an annotated tag `vX.Y.Z` from a verified commit reachable from `main`. Release branches are not required. The release process verifies the version, commit origin, and metadata; builds files, verifies `SHA256SUMS.txt`, creates and validates `release-manifest.json`, and publishes a GitHub Release for the existing tag.

The builder produces four files from a clean source snapshot; --verify-reproducible compares hashes of two builds in the same environment before moving them to dist. CI saves verified candidate bundles and benchmarks but does not publish dev versions. The publication workflow requires an annotated tag.

Do not modify published tags. Fixes ship in a new version. Do not advertise installation from a package registry until the package has actually been registered and published.

## Project language

English is the primary language for the README, documentation, changelog, issues, pull request descriptions, maintainer comments, commit messages, and release notes. Program identifiers, commands, and the original MIT License text remain unchanged. Published tags and commit history are not rewritten when the documentation language changes.
