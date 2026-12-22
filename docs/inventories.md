# Saved inventories

The usual way to obtain an inventory for the next release comparison:

```sh
packdelta inspect release.zip --format json > baseline.json
packdelta validate-inventory baseline.json
```

In version 0.5, policy checking and inventory saving can be combined:

```sh
packdelta check release.zip --policy release-policy.json --save-inventory new.json
packdelta diff baseline.json new.json
```

`validate-inventory` validates schema version, canonical paths, absence of conflicts, field types, file count, sizes, and SHA-256. Success returns code 0 and `valid: true`; errors return code 2 with diagnostics. Original build contents are not read, so structural validation does not establish entry authenticity. Filtered inventories cannot be used as complete baselines.

`check --save-inventory` creates a full `inspect` schema JSON after all rules pass. Previously computed hashes are used without rescanning. No inventory is created on policy violations. Choose a new path with the `.json` extension, outside the checked directory; the parent directory must exist. JSON size is limited to 64 MiB and `--max-input-bytes`.

The file is first fully written to a temporary file in the target directory, synchronized, then published via a hard link without overwriting. A filesystem that supports hard links (e.g. NTFS, APFS, ext4) is required. If writing fails or another file appears at the destination, the command exits with code 2 and preserves the existing file. To write to unsupported media, you can use `inspect --format json` output and verify the result yourself.

## Passing inventories between releases in CI

See the [example workflow](../examples/inventory-workflow.yml). On the first run, leave the baseline run ID empty: built-in checks are performed. For the next run, pass the ID of the successful workflow that saved the inventory and use your own `release-policy.json`. GitHub keeps inventories according to artifact retention periods; for long-term storage, include verified JSON among release files. Actions read permissions are needed to download from another run.

The Action checks the build and saves JSON using the `inventory-output` input; the `inventory` output contains the runner path on success. The external `upload-artifact` action attaches the file to the run.
