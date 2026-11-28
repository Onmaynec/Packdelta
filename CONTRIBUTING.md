# Contributing

A useful bug report includes the Packdelta version, OS, command, expected output and a minimal artifact that reproduces the problem. Never attach real credentials or proprietary packages.

## Development

    python -m venv .venv
    python -m pip install -e .
    python -m unittest discover -s tests -v

Use the Python standard library unless a dependency solves a problem that cannot reasonably be handled otherwise. Keep the CLI and JSON schema backwards compatible within a release series. Cover changes to path normalization, format parsing, and failure behavior with tests.

Open an issue before making broad CLI or policy-schema changes. Small fixes, tests and documentation corrections are welcome as pull requests.
