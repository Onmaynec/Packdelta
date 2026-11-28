# Policy reference

Pass a JSON file to `packdelta check artifact --policy policy.json`. Omitted fields use their defaults. Unknown keys and incorrect types are errors. Numeric budgets are non-negative integers expressed in bytes. A limit is violated only when the measured value is strictly greater than the budget.

| Field | Default | Meaning |
| --- | --- | --- |
| `max_expanded_bytes` | none | Total logical file size |
| `max_archive_bytes` | none | Size of the archive file itself; unavailable for directories |
| `max_file_bytes` | none | Maximum logical size of a single file |
| `max_growth_bytes` | none | Maximum increase in expanded size compared with `--baseline` |
| `require` | [] | Every pattern must match at least one file |
| `forbid` | [] | No file may match any pattern |
| `deny_sensitive_paths` | true | Flag common private configuration and key filenames |
| `allow_sensitive` | [] | Exempt paths from the built-in filename check only |

Patterns use forward slashes and are relative to the normalized artifact root (after stripping components, if requested). `*` and `?` match within one path component; a component of `**` matches zero or more components. Bracket expressions are supported. Custom patterns are case-sensitive. The built-in sensitive-path check is case-insensitive.

Examples:

- `README*` matches root README files.
- `**/README*` matches README files at any depth.
- `dist/*.js` matches JavaScript files immediately within dist.
- `**/*.map` matches source maps anywhere.
- `test/**` matches root test directory contents.

The built-in checks cover .env and .env.* (excluding .env.example, .env.sample and .env.template), .npmrc, .pypirc, .git, .ssh, id_rsa, id_ed25519, .key, .p12, .pfx and credentials.json. They are deliberately conservative filename checks, not proof of secret exposure. Allow known safe filenames via `allow_sensitive` where necessary.

## Baselines

```json
{
  "max_growth_bytes": 1048576,
  "max_expanded_bytes": 52428800
}
```

```sh
packdelta check dist/app-v2.zip --baseline releases/app-v1.zip --policy policy.json
```

The first budget measures expanded bytes, not compressed bytes or percentage growth. A missing baseline is an error when a growth budget is set.

## JSON output

Use `--format json` for automation. Version 1 includes the command name and either a complete inventory, a comparison with counts and per-file changes, or a pass/fail result and findings. The size fields and file hashes are stable across platforms, except that executable-bit knowledge depends on the input format and platform.
