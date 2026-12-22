# Contributing

When reporting a bug, include the Packdelta version, operating system, command, expected result, and a minimal archive that reproduces the problem. Do not attach real credentials or private builds.

## Environment setup

    python -m venv .venv
    python -m pip install -e .
    python -m pip install -r requirements-test.txt
    python -m unittest discover -s tests -v

Use the Python standard library whenever a task can be solved without third-party dependencies. Preserve CLI and JSON schema backward compatibility within a version series. Changes to path normalization, format handling, and error behavior must be covered by tests.

Open an issue to discuss major CLI or policy schema changes before implementing them. Small fixes, additional tests, and documentation improvements can be submitted via a pull request.

## Project language

English is the primary language of Packdelta. Write all new repository-maintained documentation, user-facing messages, code comments, issue and pull request titles and descriptions, maintainer comments, commit messages, changelogs, and release notes in English. Preserve literal test data, file names, and machine-readable API values regardless of language.

## README artwork

The self-contained SVG assets live in `.github/assets/`. Regenerate the terminal illustration with `python scripts/render_readme_demo.py` after changing the demo or CLI text output. The script captures actual CLI output from synthetic archives; no private artifacts are used. Check both SVGs at README width against light and dark page backgrounds before submitting changes.
