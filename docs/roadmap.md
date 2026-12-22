# Roadmap

Development priorities without guaranteed release dates.

## 0.2 — released

- Path filtering, comparison against saved inventories, and GitHub Action.

## 0.3 — released

- npm and wheel metadata inspection, change grouping, scan progress, and performance measurements.

## 0.4 — released

- Package metadata comparison, path budgets, new extension rejection, and structured CI diagnostics.

## 0.5 — released

- RECORD verification for wheels.
- Exact duplicate detection.
- Inventory validation and atomic saving, GitHub Action integration.

## 0.6 — released

- Detect unambiguous renames and moves when comparing builds.
- Policies limiting duplicate file size and redundant copy counts.
- Machine-readable JSON report documentation and backward compatibility checks.

## 0.7 — released

- ZIP compression report: individual entry sizes and largest contributors to packed size.
- Compare compressed sizes of two ZIP builds and diagnose changes to packaging without content changes.
- Verifiable checksum manifest for multiple completed release artifacts.

## 0.8 — released

- Compare ZIP metadata without content changes: timestamps, methods, attributes, and entry order for build reproducibility analysis.
- Budget policies for packed size of individual paths and ZIP overhead control.
- Concise GitHub Actions annotations with limit violation diagnostics and full JSON report saving.

## 0.9 — release candidate

- [x] Machine-readable policy schema and separate pre-scan configuration validation command.
- [x] Compare two release manifests: added, removed, and modified artifacts.
- [x] Prepare CLI and JSON format stabilization ahead of 1.0: expanded compatibility checks and upgrade documentation.

- [ ] Publish verified v0.9.0 tag and successfully verify the published Action.

## 1.0 — stabilization

- [x] Automated migration and rollback scenario using the published zipapp and built packages.
- [ ] Confirm migration after 0.9.0 publication and on user builds.
- [x] Additional regressions for corrupt ZIP/TAR files and archive substitution at open time.
- [x] Wheel and zipapp verification matrix on Linux, Windows, and macOS.
- [x] Streaming JSON and Python allocation measurement script.
- [x] Independent repeat build and SHA-256 comparison; candidate bundles in CI.
- [ ] Confirm CI results and checks on real builds.
- [ ] Final CLI, JSON, wheel, zipapp, and GitHub Action verification on supported platforms.

## Future development

- Compare with package registry versions when network access is explicitly authorized.
- Additional archive formats as demand emerges.

For version 1.0, plans are to stabilize the CLI and versioned JSON schema, expand the collection of test archives, and add reproducible release checks. The exact scope depends on feedback from real use cases.
