import json
from dataclasses import dataclass
from pathlib import Path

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
            if key.startswith("max_") and (type(value) is not int or value < 0):
                raise PackError(f"{key} must be a non-negative integer in bytes")
            if key == "deny_sensitive_paths" and type(value) is not bool:
                raise PackError(f"{key} must be a boolean")
            if key in ("require", "forbid", "allow_sensitive"):
                if not isinstance(value, list) or len(value) > 100:
                    raise PackError(f"{key} must be an array of at most 100 patterns")
                for pattern in value:
                    validate_pattern(pattern)
                data[key] = tuple(value)
        return cls(**data)


def unique_keys(items):
    result = {}
    for key, value in items:
        if key in result:
            raise PackError(f"duplicate policy field: {key!r}")
        result[key] = value
    return result


def check(inventory, policy, baseline=None):
    if policy.max_growth_bytes is not None and baseline is None:
        raise PackError("max_growth_bytes requires --baseline")
    if policy.max_archive_bytes is not None and inventory.archive_bytes is None:
        raise PackError("max_archive_bytes requires an archive input")
    findings = []
    budgets = (
        ("max_expanded_bytes", inventory.bytes, policy.max_expanded_bytes),
        ("max_archive_bytes", inventory.archive_bytes, policy.max_archive_bytes),
        ("max_growth_bytes", inventory.bytes - baseline.bytes if baseline else None, policy.max_growth_bytes),
    )
    for rule, actual, maximum in budgets:
        if maximum is not None and actual > maximum:
            findings.append(Finding(rule, None, f"{actual} bytes exceeds {maximum} bytes"))
    required = set(policy.require)
    for entry in inventory.files:
        path = entry.path
        if policy.max_file_bytes is not None and entry.size > policy.max_file_bytes:
            findings.append(Finding("max_file_bytes", path, f"{entry.size} bytes exceeds {policy.max_file_bytes} bytes"))
        for pattern in policy.forbid:
            if matches(path, pattern):
                findings.append(Finding("forbid", path, f"matches {pattern!r}"))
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
        findings.append(Finding("require", None, f"no file matches {pattern!r}"))
    return findings
