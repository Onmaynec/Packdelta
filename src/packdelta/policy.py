import json
from dataclasses import dataclass
from pathlib import Path

from .duplicates import duplicate_totals
from .model import Finding, PackError
from .paths import matches, validate_pattern

SENSITIVE = (
    "**/.env",
    "**/.env.*",
    "**/.npmrc",
    "**/.pypirc",
    "**/.git/**",
    "**/.ssh/**",
    "**/id_rsa",
    "**/id_ed25519",
    "**/*.key",
    "**/*.p12",
    "**/*.pfx",
    "**/credentials.json",
)
EXAMPLES = ("**/.env.example", "**/.env.sample", "**/.env.template")


def byte_limit(key, value):
    if type(value) is not int or value < 0:
        raise PackError(f"{key} must be a non-negative integer in bytes")


@dataclass(frozen=True)
class PathBudget:
    pattern: str
    max_expanded_bytes: int | None = None
    max_growth_bytes: int | None = None
    max_compressed_bytes: int | None = None
    max_compressed_growth_bytes: int | None = None

    @classmethod
    def parse(cls, value):
        limits = {"max_expanded_bytes", "max_growth_bytes", "max_compressed_bytes", "max_compressed_growth_bytes"}
        if not isinstance(value, dict) or set(value) - ({"pattern"} | limits):
            raise PackError("invalid path_budgets entry")
        if "pattern" not in value or not (limits & value.keys()):
            raise PackError("each path budget requires a pattern and at least one limit")
        validate_pattern(value["pattern"])
        for key in sorted(limits):
            if key in value:
                byte_limit(key, value[key])
        return cls(**value)


@dataclass(frozen=True)
class Policy:
    max_expanded_bytes: int | None = None
    max_archive_bytes: int | None = None
    max_file_bytes: int | None = None
    max_growth_bytes: int | None = None
    require: tuple[str, ...] = ()
    forbid: tuple[str, ...] = ()
    allow_sensitive: tuple[str, ...] = ()
    deny_sensitive_paths: bool = True
    path_budgets: tuple[PathBudget, ...] = ()
    deny_new_extensions: bool = False
    max_redundant_bytes: int | None = None
    max_duplicate_files: int | None = None
    max_compressed_bytes: int | None = None
    max_non_file_bytes: int | None = None
    max_compressed_growth_bytes: int | None = None

    @property
    def packed_baseline(self):
        return self.max_compressed_growth_bytes is not None or any(
            budget.max_compressed_growth_bytes is not None for budget in self.path_budgets
        )

    @property
    def packed_current(self):
        return (self.packed_baseline or self.max_compressed_bytes is not None or self.max_non_file_bytes is not None
                or any(budget.max_compressed_bytes is not None for budget in self.path_budgets))

    @property
    def baseline_required(self):
        return (self.packed_baseline or self.max_growth_bytes is not None or self.deny_new_extensions
                or any(budget.max_growth_bytes is not None for budget in self.path_budgets))

    def requirements(self):
        return {
            "baseline_required": self.baseline_required,
            "artifact_format": "zip" if self.packed_current else "archive" if self.max_archive_bytes is not None else "any",
            "baseline_format": "zip" if self.packed_baseline else "any",
        }

    @classmethod
    def load(cls, path):
        try:
            with Path(path).open(encoding="utf-8") as stream:
                text = stream.read(1_000_001)
            if len(text) > 1_000_000:
                raise PackError("policy file is too large")
            data = json.loads(text, object_pairs_hook=unique_keys)
        except (OSError, ValueError, RecursionError) as exc:
            raise PackError(f"invalid policy: {exc}") from exc
        if not isinstance(data, dict):
            raise PackError("policy must be a JSON object")
        unknown = data.keys() - cls.__dataclass_fields__.keys()
        if unknown:
            raise PackError(f"unknown policy field: {sorted(unknown)[0]!r}")
        for key, value in data.items():
            if key == "max_duplicate_files":
                if type(value) is not int or value < 0:
                    raise PackError(f"{key} must be a non-negative integer in files")
            elif key.startswith("max_"):
                byte_limit(key, value)
            if key in ("deny_sensitive_paths", "deny_new_extensions") and type(value) is not bool:
                raise PackError(f"{key} must be a boolean")
            if key in ("require", "forbid", "allow_sensitive"):
                if not isinstance(value, list) or len(value) > 100:
                    raise PackError(f"{key} must be an array of at most 100 patterns")
                for pattern in value:
                    validate_pattern(pattern)
                if len(set(value)) != len(value):
                    raise PackError(f"duplicate pattern in {key}")
                data[key] = tuple(value)
            if key == "path_budgets":
                if not isinstance(value, list) or len(value) > 100:
                    raise PackError("path_budgets must be an array of at most 100 entries")
                budgets = tuple(PathBudget.parse(item) for item in value)
                if len({budget.pattern for budget in budgets}) != len(budgets):
                    raise PackError("duplicate path budget pattern")
                data[key] = budgets
        return cls(**data)


def unique_keys(items):
    result = {}
    for key, value in items:
        if key in result:
            raise PackError(f"duplicate policy field: {key!r}")
        result[key] = value
    return result


def numeric_finding(rule, actual, maximum, *, path=None, pattern=None, baseline=None, unit="bytes"):
    return Finding(
        rule, path, f"{actual} {unit} exceeds {maximum} {unit}; over by {actual - maximum} {unit}",
        actual=actual, limit=maximum, unit=unit, baseline=baseline, pattern=pattern,
    )


def matching_bytes(inventory, pattern, packed=None):
    return sum((entry.size if packed is None else packed[entry.path][0])
               for entry in inventory.files if matches(entry.path, pattern))


def extension(path):
    name = path.rsplit("/", 1)[-1].lstrip(".")
    _, separator, suffix = name.rpartition(".")
    return "." + suffix.casefold() if separator and suffix else ""


def new_extensions(inventory, baseline):
    known = {extension(entry.path) for entry in baseline.files}
    introduced = {}
    for entry in inventory.files:
        suffix = extension(entry.path)
        if suffix not in known:
            if suffix not in introduced:
                introduced[suffix] = [entry.path, 0]
            introduced[suffix][1] += 1
    for suffix, (path, count) in sorted(introduced.items()):
        label = repr(suffix) if suffix else "extensionless files"
        yield Finding("new_extension", path, f"new extension {label}: {count} file(s)",
                      actual=count, limit=0, unit="files", extension=suffix)


def check(inventory, policy, baseline=None, *, packed=None, baseline_packed=None):
    if policy.packed_baseline and (baseline is None or baseline_packed is None):
        raise PackError("compressed growth budgets require --baseline with a ZIP archive")
    if policy.packed_current and (inventory.format != "zip" or packed is None):
        raise PackError("compressed budgets require a ZIP archive")
    if baseline is None:
        if policy.max_growth_bytes is not None:
            raise PackError("max_growth_bytes requires --baseline")
        if any(budget.max_growth_bytes is not None for budget in policy.path_budgets):
            raise PackError("path max_growth_bytes requires --baseline")
        if policy.deny_new_extensions:
            raise PackError("deny_new_extensions requires --baseline")
    if policy.max_archive_bytes is not None and inventory.archive_bytes is None:
        raise PackError("max_archive_bytes requires an archive input")
    findings = []
    baseline_bytes = baseline.bytes if baseline is not None else None
    budgets = (
        ("max_expanded_bytes", inventory.bytes, policy.max_expanded_bytes, None),
        ("max_archive_bytes", inventory.archive_bytes, policy.max_archive_bytes, None),
        ("max_growth_bytes", inventory.bytes - baseline_bytes if baseline is not None else None,
         policy.max_growth_bytes, baseline_bytes),
    )
    for rule, actual, maximum, previous in budgets:
        if maximum is not None and actual > maximum:
            findings.append(numeric_finding(rule, actual, maximum, baseline=previous))
    if policy.max_duplicate_files is not None or policy.max_redundant_bytes is not None:
        extra, redundant = duplicate_totals(inventory)
        for rule, actual, maximum, unit in (
            ("max_duplicate_files", extra, policy.max_duplicate_files, "files"),
            ("max_redundant_bytes", redundant, policy.max_redundant_bytes, "bytes"),
        ):
            if maximum is not None and actual > maximum:
                findings.append(numeric_finding(rule, actual, maximum, unit=unit))
    if policy.packed_current:
        current_packed = sum(size for size, _ in packed.values())
        old_packed = sum(size for size, _ in baseline_packed.values()) if baseline_packed is not None else None
        for rule, actual, maximum, previous in (
            ("max_compressed_bytes", current_packed, policy.max_compressed_bytes, None),
            ("max_non_file_bytes", inventory.archive_bytes - current_packed, policy.max_non_file_bytes, None),
            ("max_compressed_growth_bytes", current_packed - old_packed if old_packed is not None else None,
             policy.max_compressed_growth_bytes, old_packed),
        ):
            if maximum is not None and actual > maximum:
                findings.append(numeric_finding(rule, actual, maximum, baseline=previous))
    for budget in policy.path_budgets:
        current = matching_bytes(inventory, budget.pattern)
        maximum = budget.max_expanded_bytes
        if maximum is not None and current > maximum:
            findings.append(numeric_finding("path_max_expanded_bytes", current, maximum, pattern=budget.pattern))
        maximum = budget.max_growth_bytes
        if maximum is not None:
            previous = matching_bytes(baseline, budget.pattern)
            growth = current - previous
            if growth > maximum:
                findings.append(numeric_finding("path_max_growth_bytes", growth, maximum,
                                                pattern=budget.pattern, baseline=previous))
        if budget.max_compressed_bytes is not None or budget.max_compressed_growth_bytes is not None:
            current_packed = matching_bytes(inventory, budget.pattern, packed)
            maximum = budget.max_compressed_bytes
            if maximum is not None and current_packed > maximum:
                findings.append(numeric_finding("path_max_compressed_bytes", current_packed, maximum, pattern=budget.pattern))
            maximum = budget.max_compressed_growth_bytes
            if maximum is not None:
                previous = matching_bytes(baseline, budget.pattern, baseline_packed)
                growth = current_packed - previous
                if growth > maximum:
                    findings.append(numeric_finding("path_max_compressed_growth_bytes", growth, maximum,
                                                    pattern=budget.pattern, baseline=previous))
    if policy.deny_new_extensions:
        findings.extend(new_extensions(inventory, baseline))
    required = set(policy.require)
    for entry in inventory.files:
        path = entry.path
        if policy.max_file_bytes is not None and entry.size > policy.max_file_bytes:
            findings.append(numeric_finding("max_file_bytes", entry.size, policy.max_file_bytes, path=path))
        for pattern in policy.forbid:
            if matches(path, pattern):
                findings.append(Finding("forbid", path, f"matches {pattern!r}", pattern=pattern))
        if policy.deny_sensitive_paths:
            folded = path.casefold()
            if (
                any(matches(folded, pattern) for pattern in SENSITIVE)
                and not any(matches(folded, pattern) for pattern in EXAMPLES)
                and not any(matches(path, pattern) for pattern in policy.allow_sensitive)
            ):
                findings.append(Finding("sensitive_path", path, "possible private configuration or key file"))
        required = {pattern for pattern in required if not matches(path, pattern)}
    for pattern in sorted(required):
        findings.append(Finding("require", None, f"no file matches {pattern!r}", pattern=pattern))
    return findings
