# GitHub Action

Use Packdelta after the build step. The Action runs on GitHub-hosted Linux, Windows, and macOS runners, installs Python 3.12 through setup-python, and downloads the portable zipapp from Packdelta's public releases.

```yaml
- name: Check release
  id: packdelta
  uses: Onmaynec/packdelta@v0.9.0
  with:
    artifact: dist/app.zip
    policy: release-policy.json
    baseline: baseline.json
    inventory-output: current.json
    report-output: packdelta-report.json
    annotations: "true"
```

Paths are relative to the job working directory. Obtain the old archive or saved inventory in advance for baseline checks.

| Input | Default | Purpose |
| --- | --- | --- |
| `artifact` | Required | New build archive or directory |
| `policy` | Empty | JSON policy file |
| `baseline` | Empty | Old archive, directory, or complete inventory |
| `inventory-output` | Empty | New complete JSON inventory after a successful check (Packdelta 0.5 or later) |
| `report-output` | Empty | New complete JSON report on exit codes 0 and 1 (Packdelta 0.8 or later) |
| `annotations` | false | Up to 10 individual violation annotations and a truncation warning |
| `version` | `v0.9.0` | Zipapp version from public releases |
| `strip-components` | `0` | Strip leading path components from the new build |
| `strip-baseline` | `0` | Strip baseline path components; not applicable to JSON |

For npm packages, `strip-components: 1` is usually needed.

## Result

A Markdown report is added to the GitHub Actions job summary. The step exits with the `check` command's code and outputs `passed` (`true` or `false`), `exit-code` (exit code string), `inventory` (saved inventory path if supplied and check passed), and `report` (full JSON path on code 0 or 1 if supplied). Policy violations return 1; invalid builds or download errors return 2. The summary shows violation counts across all rules and excess values. Truncated tables show how many violations are displayed out of the total. For growth budgets and prohibiting new extensions, supply `baseline`.

An inventory is not created on errors or policy violations. The path must be outside the checked directory, the parent directory must already exist, and the target file must not exist. The Action does not upload inventories to artifact storage itself; see an example using `upload-artifact` and `download-artifact` in [inventories.md](inventories.md).

## Full report and annotations

```yaml
- name: Check build
  id: check
  uses: Onmaynec/packdelta@v0.9.0
  with:
    artifact: dist/app.zip
    policy: release-policy.json
    report-output: packdelta-report.json
    annotations: "true"
- name: Upload result
  if: always() && steps.check.outputs.report != ''
  uses: actions/upload-artifact@v4
  with:
    name: packdelta-report
    path: ${{ steps.check.outputs.report }}
```

`report-output` saves the entire JSON, including every violation, on success and policy rejection. An existing path is not overwritten. It must be outside checked directories and different from `inventory-output`. The parent directory must exist. Inventory and report are written atomically and separately; there is no transaction spanning both files. A save error causes exit code 2.

With `annotations: "true"`, the first ten violations appear as error annotations. Numeric limits display actual values, limits, and excess; one warning is emitted when more violations exist. Paths and strings are escaped so archive and policy data cannot create workflow commands. Annotations are not tied to source code lines: paths refer to archive contents. If only annotations are enabled, the report is read from a temporary file; supply `report-output` to save it. The check runs once.

New inputs require zipapp v0.8.0 or later; compatibility with older versions is retained when new inputs are disabled.

## Download

The Action does not use a GitHub token or require write permissions. It verifies the zipapp checksum against `SHA256SUMS.txt` from the same release before execution. This detects download corruption but is not a substitute for verifying release provenance. To pin the Action source in critical CI workflows, use the full commit SHA instead of a tag. Access to public GitHub releases is required; in a private network, install a pre-verified wheel or zipapp and call the CLI directly.
