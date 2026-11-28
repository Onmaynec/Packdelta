import argparse
import sys
from collections import Counter
from dataclasses import asdict
from pathlib import Path

from . import __version__
from .compare import compare
from .inventory import scan
from .model import Limits, PackError
from .policy import Policy, check
from .render import render


def positive(value):
    try:
        number = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("expected an integer") from exc
    if number <= 0:
        raise argparse.ArgumentTypeError("value must be positive")
    return number


def non_negative(value):
    try:
        number = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("expected an integer") from exc
    if not 0 <= number <= 100:
        raise argparse.ArgumentTypeError("expected a number from 0 to 100")
    return number


def common(parser):
    defaults = Limits()
    parser.add_argument("--format", choices=("text", "json", "markdown", "html"), default="text")
    parser.add_argument("--limit", type=positive, default=50, help="maximum displayed rows; JSON is always complete")
    parser.add_argument("--max-entries", type=positive, default=defaults.entries)
    parser.add_argument("--max-member-bytes", type=positive, default=defaults.file_bytes)
    parser.add_argument("--max-total-bytes", type=positive, default=defaults.total_bytes)
    parser.add_argument("--max-input-bytes", type=positive, default=defaults.archive_bytes)


def parser():
    root = argparse.ArgumentParser(prog="packdelta", description="Inspect release artifacts without extracting them.")
    root.add_argument("--version", action="version", version=f"packdelta {__version__}")
    commands = root.add_subparsers(dest="command", required=True)
    inspect = commands.add_parser("inspect", help="list files, sizes and hashes")
    inspect.add_argument("artifact")
    inspect.add_argument("--strip-components", type=non_negative, default=0)
    common(inspect)
    diff = commands.add_parser("diff", help="compare two artifacts by path and content")
    diff.add_argument("before")
    diff.add_argument("after")
    diff.add_argument("--strip-before", type=non_negative, default=0)
    diff.add_argument("--strip-after", type=non_negative, default=0)
    diff.add_argument("--fail-on-change", action="store_true")
    common(diff)
    verify = commands.add_parser("check", help="check package paths and budgets")
    verify.add_argument("artifact")
    verify.add_argument("--policy", type=Path)
    verify.add_argument("--baseline")
    verify.add_argument("--strip-components", type=non_negative, default=0)
    verify.add_argument("--strip-baseline", type=non_negative, default=0)
    common(verify)
    return root


def execute(args):
    limits = Limits(args.max_entries, args.max_member_bytes, args.max_total_bytes, args.max_input_bytes)
    if args.command == "inspect":
        current = scan(args.artifact, limits=limits, strip=args.strip_components)
        return {"schema_version": 1, "command": "inspect", "artifact": current.data()}, 0
    if args.command == "diff":
        before = scan(args.before, limits=limits, strip=args.strip_before)
        after = scan(args.after, limits=limits, strip=args.strip_after)
        changes = compare(before, after)
        counts = Counter(change.status for change in changes)
        result = {
            "schema_version": 1,
            "command": "diff",
            "before": {k: v for k, v in before.data().items() if k != "files"},
            "after": {k: v for k, v in after.data().items() if k != "files"},
            "delta_bytes": after.bytes - before.bytes,
            "archive_delta_bytes": (
                after.archive_bytes - before.archive_bytes
                if before.archive_bytes is not None and after.archive_bytes is not None else None
            ),
            "counts": {key: counts[key] for key in ("added", "removed", "modified", "mode")},
            "changes": [change.data() for change in changes],
        }
        return result, int(bool(changes and args.fail_on_change))
    policy = Policy.load(args.policy) if args.policy else Policy()
    current = scan(args.artifact, limits=limits, strip=args.strip_components)
    baseline = scan(args.baseline, limits=limits, strip=args.strip_baseline) if args.baseline else None
    findings = check(current, policy, baseline)
    return {
        "schema_version": 1,
        "command": "check",
        "artifact": {k: v for k, v in current.data().items() if k != "files"},
        "passed": not findings,
        "findings": [asdict(finding) for finding in findings],
    }, int(bool(findings))


def main(argv=None):
    args = parser().parse_args(argv)
    try:
        result, code = execute(args)
        output = render(result, args.format, args.limit)
        try:
            sys.stdout.reconfigure(encoding="utf-8")
        except (AttributeError, ValueError):
            pass
        print(output)
        return code
    except PackError as exc:
        print(f"packdelta: {str(exc)!r}", file=sys.stderr)
        return 2
    except BrokenPipeError:
        return 2
    except KeyboardInterrupt:
        print("packdelta: interrupted", file=sys.stderr)
        return 130
