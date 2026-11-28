# Release process

1. Update the version in pyproject.toml and src/packdelta/__init__.py.
2. Update CHANGELOG.md and create docs/releases/vX.Y.Z.md.
3. Run the test suite and build the release assets locally with Python 3.12:

       python -m pip install "setuptools>=77" wheel
       python -m pip install --no-build-isolation .
       python -m unittest discover -s tests -v
       python scripts/build_release.py

4. Smoke-test the wheel and the portable zipapp in a clean environment.
5. Wait for CI to pass on the release commit.
6. Create a branch named `release/vX.Y.Z` from the current main commit, or create and push an annotated tag matching the version. The release workflow checks the ref and metadata, builds the assets, verifies SHA256SUMS.txt, creates an annotated tag if starting from a release branch, and publishes the GitHub release.

Do not move published tags. Correct problems in a new patch release. Do not claim a package registry distribution channel until the package is actually registered and published there.
