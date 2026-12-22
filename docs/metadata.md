# Package metadata

```sh
packdelta metadata app-1.0.0.tgz
packdelta metadata app-1.0.0-py3-none-any.whl --format json
packdelta metadata ./package --kind npm
```

The command fully scans a build with the usual limits while reading selected manifests. Nothing is extracted to disk, installed, or executed. No network requests are made. Checksums and metadata are read in one pass.

## npm

Recognizes `package/package.json` (typical `npm pack` output) or root-level `package.json`. If both exist, the command refuses to choose between them.

| JSON field | Contents |
| --- | --- |
| `name`, `version`, `license`, `private` | Main package fields |
| `dependencies` | Application dependencies |
| `devDependencies` | Development dependencies |
| `peerDependencies` | Requirements for consumer environment |
| `optionalDependencies` | Optional dependencies |
| `engines` | Requirements for Node.js and other tools |

Unknown fields, including scripts, are not displayed. String fields `name` and `version` are required; license, if specified, must be a string. Version ranges are returned without interpretation.

## Python wheel

The build root must contain exactly one `*.dist-info` directory containing `METADATA` and `WHEEL`.

| JSON field | Contents |
| --- | --- |
| `name`, `version` | Name and version |
| `metadata_version`, `wheel_version` | Format versions |
| `requires_python` | Python version requirement |
| `requires_dist` | List of Requires-Dist lines, including environment markers |
| `provides_extra` | Available optional dependency groups |
| `license_expression`, `license` | Declared license information |
| `tags`, `root_is_purelib` | Compatibility tags and installation type |

The command does not evaluate markers against the current system or verify signatures, RECORD contents (use [verify-wheel](wheel-record.md) for that), wheel filename consistency with metadata, or executable code compatibility. It extracts information for inspection, but does not replace a package validator.

## Format and limits

The type is detected automatically by default; `.whl` selects wheel, while other builds are searched for a supported manifest. If both npm and wheel are detected, specify `--kind npm` or `--kind wheel`. Only up to 1 MiB per document and 4 MiB for all selected documents are retained; other contents are processed by ordinary streaming scanning. Parse errors or missing manifests return code 2.

JSON contains `schema_version: 1`, `command: "metadata"`, an `artifact` summary, and a `package` object with `kind` and `path`. The report may contain sensitive information (e.g. private dependency registry URLs), so review it before publishing.

## Version comparison

```sh
packdelta metadata-diff app-1.0.0.tgz app-1.1.0.tgz --format json
packdelta metadata-diff old.whl new.whl --fail-on-change
```

Both sources must use the same format. Code 1 with `--fail-on-change` means selected metadata changed; code 2 means a read error or ambiguous format. Without the flag, differences are not an error. The command accepts the same actual builds as `metadata`; saved inventories do not contain manifests and cannot be used here.

Declared fields are compared, not dependency resolution results. For npm, each dependency group and `engines` are compared separately. For wheels, the distribution name in `Requires-Dist` is normalized (case and sequences of `-`, `_`, `.`), and all requirement lines for that name are compared as sorted lists. Markers, extras, version constraints, and duplicate lines are retained. Reordering requirements, tags, or extras in a manifest is not itself a change. A change in the spelling of a line may count as a change even if constraints are equivalent. Compatibility or security of a new version cannot be determined from this report alone.

JSON contains `before` and `after` (name, version, build summary), `kind`, overall `counts`, and a `changes` array. Each item includes `section`, `name`, `status` (`added`, `removed`, `modified`), `before`, and `after`. For wheels, dependency values are lists of strings. Missing values are represented by `null`. The sensitive-data warning also applies to comparisons.
