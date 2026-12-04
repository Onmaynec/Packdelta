import argparse
import sys
from collections import Counter
from pathlib import Path

from . import __version__
from .compare import detect_renames, iter_changes
from .groups import summarize_changes
from .inventory import scan
from .model import Limits, PackError
from .policy import Policy, check
from .progress import Progress
from .render import render
from .selection import Selection, summary
from .snapshot import load_inventory, output_path, read_input, save_inventory, save_json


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
    parser.add_argument("--progress", action="store_true", help="report scanning progress to stderr")
    parser.add_argument("--max-entries", type=positive, default=defaults.entries)
    parser.add_argument("--max-member-bytes", type=positive, default=defaults.file_bytes)
    parser.add_argument("--max-total-bytes", type=positive, default=defaults.total_bytes)
    parser.add_argument("--max-input-bytes", type=positive, default=defaults.archive_bytes)


def filters(parser):
    parser.add_argument("--include", action="append", metavar="GLOB", help="include matching paths; repeatable")
    parser.add_argument("--exclude", action="append", metavar="GLOB", help="exclude matching paths; repeatable")


def parser():
    root = argparse.ArgumentParser(prog="packdelta", description="Inspect release artifacts without extracting them.")
    root.add_argument("--version", action="version", version=f"packdelta {__version__}")
    commands = root.add_subparsers(dest="command", required=True)
    inspect = commands.add_parser("inspect", help="list files, sizes and hashes")
    inspect.add_argument("artifact")
    inspect.add_argument("--strip-components", type=non_negative, default=0)
    common(inspect)
    filters(inspect)
    diff = commands.add_parser("diff", help="compare two artifacts by path and content")
    diff.add_argument("before", help="archive, directory or saved inspect JSON")
    diff.add_argument("after", help="archive, directory or saved inspect JSON")
    diff.add_argument("--strip-before", type=non_negative, default=0)
    diff.add_argument("--strip-after", type=non_negative, default=0)
    diff.add_argument("--fail-on-change", action="store_true")
    diff.add_argument("--zip-metadata", action="store_true", help="compare ZIP central directory metadata and order")
    diff.add_argument("--compressed", action="store_true", help="compare ZIP member compressed sizes and methods")
    diff.add_argument("--detect-renames", action="store_true", help="match unique removed and added files by size and SHA-256")
    detail = diff.add_mutually_exclusive_group()
    detail.add_argument("--summary-only", action="store_true", help="omit individual path changes")
    detail.add_argument("--group-by", type=int, choices=range(1, 6), metavar="DEPTH", help="group changes by directory depth (1-5)")
    common(diff)
    filters(diff)
    verify = commands.add_parser("check", help="check package paths and budgets")
    verify.add_argument("artifact")
    verify.add_argument("--policy", type=Path)
    verify.add_argument("--baseline", help="archive, directory or saved inspect JSON")
    verify.add_argument("--save-report", type=Path, metavar="PATH", help="save full JSON after a check, including policy findings")
    verify.add_argument("--save-inventory", type=Path, metavar="PATH", help="save a complete inventory after a successful check")
    verify.add_argument("--strip-components", type=non_negative, default=0)
    verify.add_argument("--strip-baseline", type=non_negative, default=0)
    common(verify)
    metadata = commands.add_parser("metadata", help="read npm or Python wheel package metadata")
    metadata.add_argument("artifact")
    metadata.add_argument("--kind", choices=("auto", "npm", "wheel"), default="auto")
    common(metadata)
    metadiff = commands.add_parser("metadata-diff", help="compare declared metadata of two packages")
    metadiff.add_argument("before")
    metadiff.add_argument("after")
    metadiff.add_argument("--kind", choices=("auto", "npm", "wheel"), default="auto")
    metadiff.add_argument("--fail-on-change", action="store_true")
    common(metadiff)
    wheel = commands.add_parser("verify-wheel", help="verify wheel files against RECORD")
    wheel.add_argument("artifact")
    common(wheel)
    duplicate = commands.add_parser("duplicates", help="find files with matching sizes and SHA-256")
    duplicate.add_argument("artifact")
    duplicate.add_argument("--strip-components", type=non_negative, default=0)
    duplicate.add_argument("--fail-on-duplicates", action="store_true")
    common(duplicate)
    filters(duplicate)
    validate = commands.add_parser("validate-inventory", help="validate a complete saved inventory")
    validate.add_argument("inventory")
    common(validate)
    validate_policy = commands.add_parser("validate-policy", help="validate policy and report input requirements without scanning")
    validate_policy.add_argument("policy", type=Path)
    validate_policy.add_argument("--format", choices=("text", "json", "markdown", "html"), default="text")
    validate_policy.add_argument("--limit", type=positive, default=50)
    compression = commands.add_parser("compression", help="inspect ZIP compressed sizes and methods")
    compression.add_argument("artifact")
    compression.add_argument("--strip-components", type=non_negative, default=0)
    compression.add_argument("--summary-only", action="store_true")
    common(compression)
    filters(compression)
    manifest = commands.add_parser("manifest", help="create an atomic SHA-256 manifest for explicit release files")
    manifest.add_argument("root", type=Path)
    manifest.add_argument("files", nargs="+", help="canonical paths relative to root")
    manifest.add_argument("--output", required=True, type=Path)
    common(manifest)
    verify_manifest = commands.add_parser("verify-manifest", help="verify SHA-256 manifest against local files")
    verify_manifest.add_argument("root", type=Path)
    verify_manifest.add_argument("manifest_file", type=Path)
    verify_manifest.add_argument("files", nargs="*", help="optional exact list of expected relative paths")
    common(verify_manifest)
    manifest_diff = commands.add_parser("manifest-diff", help="compare two release manifests without reading artifacts")
    manifest_diff.add_argument("before", type=Path)
    manifest_diff.add_argument("after", type=Path)
    manifest_diff.add_argument("--summary-only", action="store_true")
    manifest_diff.add_argument("--fail-on-change", action="store_true")
    common(manifest_diff)
    return root


def execute(args):
    if args.command == "validate-policy":
        policy = Policy.load(args.policy)
        return {"schema_version": 1, "command": "validate-policy", "valid": True,
                **policy.requirements()}, 0
    limits = Limits(args.max_entries, args.max_member_bytes, args.max_total_bytes, args.max_input_bytes)
    def progress(label):
        return Progress(label) if args.progress else None

    if args.command in ("manifest", "verify-manifest", "manifest-diff"):
        from .manifest import execute_manifest

        return execute_manifest(args, limits, progress("files"))
    if args.command == "compression":
        from .compression import compression_report, read_zip

        selection = Selection.from_args(args)
        full, packed = read_zip(args.artifact, limits=limits, strip=args.strip_components, progress=progress("artifact"))
        result = {"schema_version": 1, "command": "compression",
                  **compression_report(selection.apply(full), packed, args.summary_only)}
        if selection.active:
            result["selection"] = selection.data(artifact=full)
        return result, 0
    if args.command == "verify-wheel":
        from .wheel_record import verify_wheel

        inventory, findings, row_count, verified = verify_wheel(args.artifact, limits=limits, progress=progress("artifact"))
        return {
            "schema_version": 1, "command": "verify-wheel", "artifact": summary(inventory),
            "passed": not findings, "record_rows": row_count, "verified_files": verified,
            "finding_counts": dict(sorted(Counter(finding.rule for finding in findings).items())),
            "findings": [finding.data() for finding in findings],
        }, int(bool(findings))
    if args.command == "duplicates":
        from .duplicates import find_duplicates

        selection = Selection.from_args(args)
        full = read_input(args.artifact, limits=limits, strip=args.strip_components, progress=progress("artifact"))
        current = selection.apply(full)
        result = {"schema_version": 1, "command": "duplicates", "artifact": summary(current), **find_duplicates(current)}
        if selection.active:
            result["selection"] = selection.data(artifact=full)
        return result, int(bool(result["group_count"] and args.fail_on_duplicates))
    if args.command == "validate-inventory":
        inventory = load_inventory(args.inventory, limits=limits)
        tracker = progress("inventory")
        if tracker:
            tracker(len(inventory.files), inventory.bytes, finished=True)
        return {"schema_version": 1, "command": "validate-inventory", "artifact": summary(inventory), "valid": True}, 0
    if args.command == "metadata":
        from .metadata import inspect_metadata

        inventory, package = inspect_metadata(args.artifact, kind=args.kind, limits=limits, progress=progress("artifact"))
        return {"schema_version": 1, "command": "metadata", "artifact": summary(inventory), "package": package}, 0
    if args.command == "metadata-diff":
        from .metadata import inspect_metadata
        from .metadata_diff import compare_metadata

        old_inventory, old_package = inspect_metadata(args.before, kind=args.kind, limits=limits,
                                                     progress=progress("before"))
        new_inventory, new_package = inspect_metadata(args.after, kind=args.kind, limits=limits,
                                                     progress=progress("after"))
        details = compare_metadata(old_package, new_package)
        return {
            "schema_version": 1, "command": "metadata-diff", "kind": old_package["kind"],
            "before": {"artifact": summary(old_inventory), "name": old_package["name"], "version": old_package["version"]},
            "after": {"artifact": summary(new_inventory), "name": new_package["name"], "version": new_package["version"]},
            **details,
        }, int(bool(details["changes"] and args.fail_on_change))
    if args.command == "inspect":
        selection = Selection.from_args(args)
        full = scan(args.artifact, limits=limits, strip=args.strip_components, progress=progress('artifact'))
        current = selection.apply(full)
        result = {"schema_version": 1, "command": "inspect", "artifact": current.data()}
        if selection.active:
            result["selection"] = selection.data(artifact=full)
        return result, 0
    if args.command == "diff":
        selection = Selection.from_args(args)
        if args.compressed or args.zip_metadata:
            from .compression import compare_packing, read_zip
            from .zip_metadata import ZipMetadata, compare_zip_metadata

            old_metadata = ZipMetadata() if args.zip_metadata else None
            new_metadata = ZipMetadata() if args.zip_metadata else None

            full_before, old_packed = read_zip(args.before, limits=limits, strip=args.strip_before, progress=progress("before"), zip_metadata=old_metadata)
            full_after, new_packed = read_zip(args.after, limits=limits, strip=args.strip_after, progress=progress("after"), zip_metadata=new_metadata)
        else:
            full_before = read_input(args.before, limits=limits, strip=args.strip_before, progress=progress("before"))
            full_after = read_input(args.after, limits=limits, strip=args.strip_after, progress=progress("after"))
        before = selection.apply(full_before)
        after = selection.apply(full_after)
        changes = iter_changes(before, after)
        if args.detect_renames:
            changes = detect_renames(changes)
        details = summarize_changes(changes, before, after, depth=args.group_by,
                                    compact=args.summary_only, renames=args.detect_renames)
        result = {
            "schema_version": 1,
            "command": "diff",
            "before": summary(before),
            "after": summary(after),
            "delta_bytes": after.bytes - before.bytes,
            "archive_delta_bytes": (
                after.archive_bytes - before.archive_bytes
                if before.archive_bytes is not None and after.archive_bytes is not None else None
            ),
            **details,
        }
        if selection.active:
            result["selection"] = selection.data(before=full_before, after=full_after)
        changed = any(details["counts"].values())
        if args.compressed:
            packing = compare_packing(before, after, old_packed, new_packed, depth=args.group_by, compact=args.summary_only)
            result["compression"] = packing
            changed = changed or any(packing["counts"].values()) or bool(packing["non_file_delta_bytes"])
        if args.zip_metadata:
            metadata = compare_zip_metadata(before, after, old_metadata, new_metadata, selection,
                                            depth=args.group_by, compact=args.summary_only)
            result["zip_metadata"] = metadata
            changed = changed or any(metadata["counts"].values()) or bool(
                metadata["archive_comment"] and metadata["archive_comment"]["changed"]
            )
        return result, int(bool(changed and args.fail_on_change))
    report_sources = tuple(source for source in (args.artifact, args.baseline) if source)
    if args.save_report:
        output_path(args.save_report, sources=report_sources, label="report")
        if args.save_inventory:
            try:
                same_output = args.save_report.resolve() == args.save_inventory.resolve()
            except (OSError, RuntimeError) as exc:
                raise PackError(f"invalid output path: {exc}") from exc
            if same_output:
                raise PackError("report and inventory outputs must be different paths")
    policy = Policy.load(args.policy) if args.policy else Policy()
    packed = baseline_packed = None
    if policy.packed_baseline and not args.baseline:
        raise PackError("compressed growth budgets require --baseline with a ZIP archive")
    if policy.packed_current:
        from .compression import read_zip

        current, packed = read_zip(args.artifact, limits=limits, strip=args.strip_components, progress=progress("artifact"))
    else:
        current = scan(args.artifact, limits=limits, strip=args.strip_components, progress=progress("artifact"))
    if policy.packed_baseline:
        baseline, baseline_packed = read_zip(args.baseline, limits=limits, strip=args.strip_baseline, progress=progress("baseline"))
    else:
        baseline = read_input(args.baseline, limits=limits, strip=args.strip_baseline, progress=progress("baseline")) if args.baseline else None
    findings = check(current, policy, baseline, packed=packed, baseline_packed=baseline_packed)
    report = {
        "schema_version": 1,
        "command": "check",
        "artifact": summary(current),
        "passed": not findings,
        "finding_counts": dict(sorted(Counter(finding.rule for finding in findings).items())),
        "findings": [finding.data() for finding in findings],
    }
    if not findings and args.save_inventory:
        save_inventory(current, args.save_inventory, source=args.artifact, limits=limits)
    if args.save_report:
        save_json(report, args.save_report, sources=report_sources, limits=limits, label="report")
    return report, int(bool(findings))


def main(argv=None):
    args = parser().parse_args(argv)
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="backslashreplace")
        except (AttributeError, ValueError):
            pass
    try:
        result, code = execute(args)
        output = render(result, args.format, args.limit)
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
