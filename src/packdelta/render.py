import html
import json
import unicodedata
from heapq import nsmallest


def size(value):
    if value is None:
        return "n/a"
    for divisor, unit in ((1024**3, "GiB"), (1024**2, "MiB"), (1024, "KiB")):
        if abs(value) >= divisor:
            return f"{value / divisor:.1f} {unit}"
    return f"{value} B"


def signed(value):
    return ("+" if value > 0 else "") + size(value)


def display(value):
    return "".join(
        c.encode("unicode_escape").decode("ascii") if unicodedata.category(c).startswith("C") else c
        for c in str(value)
    )


def summary(data):
    kind = data["command"]
    if kind == "inspect":
        current = data["artifact"]
        return (
            f"{display(current['name'])} · {current['file_count']:,} files",
            f"{size(current['expanded_bytes'])} expanded",
            "Selected files only" if "selection" in data else
            f"{size(current['archive_bytes'])} on disk" if current["archive_bytes"] is not None else "Directory",
        )
    if kind == "diff":
        counts = data["counts"]
        expanded = f"{signed(data['delta_bytes'])} expanded"
        if "selection" in data:
            expanded += " (selected files only)"
        archive_delta = data["archive_delta_bytes"]
        if archive_delta is not None:
            expanded += f" · {signed(archive_delta)} packed"
        return (
            f"{display(data['before']['name'])} → {display(data['after']['name'])}",
            expanded,
            f"{counts['added']} added · {counts['removed']} removed · {counts['modified']} modified · {counts['mode']} mode"
            + (f" · {counts['renamed']} renamed" if "renamed" in counts else ""),
        )
    if kind == "compression":
        artifact = data["artifact"]
        ratio = "n/a" if data["ratio"] is None else f"{data['ratio']:.1%}"
        return (display(artifact["name"]), f"{size(data['compressed_bytes'])} compressed file data",
                f"{size(artifact['expanded_bytes'])} expanded · {ratio} ratio · {size(data['non_file_bytes'])} other archive bytes")
    if kind == "manifest":
        return ("SHA-256 manifest", f"{data['file_count']:,} files", f"{size(data['total_bytes'])} total")
    if kind == "manifest-diff":
        counts = data["counts"]
        return (f"Manifest: {data['before']['file_count']:,} → {data['after']['file_count']:,} files",
                f"{signed(data['delta_bytes'])} total",
                " · ".join(f"{counts[key]} {key}" for key in ("added", "removed", "modified", "unchanged")))
    if kind == "verify-manifest":
        return ("SHA-256 manifest", "PASS" if data["passed"] else "FAIL",
                f"{data['verified_files']:,} / {data['file_count']:,} verified · {len(data['findings'])} findings")
    if kind == "duplicates":
        return (display(data["artifact"]["name"]), f"{data['group_count']:,} duplicate groups",
                f"{data['duplicate_files']:,} redundant copies · {size(data['redundant_bytes'])} logical bytes")
    if kind == "validate-policy":
        return ("Policy configuration", "VALID",
                f"Artifact: {data['artifact_format']} · Baseline: "
                f"{'required' if data['baseline_required'] else 'optional'} ({data['baseline_format']})")
    if kind == "validate-inventory":
        return (display(data["artifact"]["name"]), "VALID",
                f"{data['artifact']['file_count']:,} files · {size(data['artifact']['expanded_bytes'])}")
    if kind == "verify-wheel":
        return (display(data["artifact"]["name"]), "PASS" if data["passed"] else "FAIL",
                f"{data['verified_files']:,} verified files · {len(data['findings']):,} findings")
    if kind == "metadata-diff":
        before, after = data["before"], data["after"]
        counts = data["counts"]
        return (f"{display(before['name'])} {display(before['version'])} → {display(after['name'])} {display(after['version'])}",
                f"{data['kind']} metadata",
                f"{counts['added']} added · {counts['removed']} removed · {counts['modified']} modified")
    if kind == "metadata":
        package = data["package"]
        return (display(data["artifact"]["name"]), f"{display(package['name'])} {display(package['version'])}",
                f"{package['kind']} package · {data['artifact']['file_count']:,} files")
    return (
        f"{display(data['artifact']['name'])}",
        "PASS" if data["passed"] else "FAIL",
        f"{len(data['findings'])} policy findings",
    )


def smallest(items, limit, key):
    if limit is None or limit >= len(items):
        return sorted(items, key=key)
    return nsmallest(limit, items, key=key)


def metadata_rows(package):
    for key, value in package.items():
        if key in ("kind", "name", "version") or value is None:
            continue
        if isinstance(value, dict):
            for name, detail in value.items():
                yield display(key), display(name), display(detail)
        elif isinstance(value, list):
            for detail in value:
                yield display(key), "—", display(detail)
        else:
            yield display(key), "—", display(value)


def metadata_value(value):
    if value is None:
        return "—"
    if isinstance(value, (list, bool)):
        return display(json.dumps(value, ensure_ascii=False))
    return display(value)


def table_data(data, limit=None):
    command = data["command"]
    if command == "inspect":
        entries = data["artifact"]["files"]
        items = smallest(entries, limit, key=lambda e: (-e["size"], e["path"]))
        headers = ("Bytes", "SHA-256", "Path")
        rows = [(size(entry["size"]), entry["sha256"][:12], display(entry["path"])) for entry in items]
        return headers, rows, len(entries)
    if command == "diff":
        if data.get("detail") == "summary":
            return (), [], 0
        if data.get("detail") == "groups":
            groups = data["groups"]
            items = smallest(groups, limit, key=lambda g: (-abs(g["delta_bytes"]), g["path"]))
            headers = ("Before", "After", "Delta", "Changes", "Directory")
            rows = [(size(g["before_bytes"]), size(g["after_bytes"]), signed(g["delta_bytes"]),
                     str(sum(g["counts"].values())), display(g["path"])) for g in items]
            return headers, rows, len(groups)
        changes = data["changes"]
        headers = ("Change", "Before", "After", "Delta", "Path")
        items = smallest(changes, limit, key=lambda c: (-abs(c["delta_bytes"]), c["path"]))
        rows = [
            (
                c["status"],
                size(c["before"]["size"]) if c["before"] else "—",
                size(c["after"]["size"]) if c["after"] else "—",
                signed(c["delta_bytes"]),
                display(c["before"]["path"] + " → " + c["path"] if c["status"] == "renamed" else c["path"]),
            )
            for c in items
        ]
        return headers, rows, len(changes)
    if command == "compression":
        entries = data.get("files", [])
        items = entries[:limit]
        rows = [(size(e["expanded_bytes"]), size(e["compressed_bytes"]),
                 "—" if e["ratio"] is None else f"{e['ratio']:.1%}", str(e["method"]), display(e["path"]))
                for e in items]
        return ("Expanded", "Compressed", "Ratio", "Method", "Path") if "files" in data else (), rows, len(entries)
    if command == "manifest":
        entries = data["files"]
        rows = [(size(e["size"]), e["sha256"], display(e["path"])) for e in entries[:limit]]
        return ("Bytes", "SHA-256", "Path"), rows, len(entries)
    if command == "manifest-diff":
        if data["detail"] == "summary":
            return (), [], 0
        entries = data["entries"]
        rows = [(e["status"], size(e["before"]["size"]) if e["before"] else "—",
                 size(e["after"]["size"]) if e["after"] else "—", signed(e["delta_bytes"]),
                 e["before"]["sha256"] if e["before"] else "—",
                 e["after"]["sha256"] if e["after"] else "—", display(e["path"])) for e in entries[:limit]]
        return ("Change", "Before", "After", "Delta", "SHA-256 before", "SHA-256 after", "Path"), rows, len(entries)
    if command == "duplicates":
        groups = data["groups"]
        rows = []
        for group in groups[:limit]:
            paths = "; ".join(display(path) for path in group["paths"][:5])
            if group["file_count"] > 5:
                paths += f"; +{group['file_count'] - 5} more"
            rows.append((str(group["file_count"]), size(group["size"]), size(group["redundant_bytes"]),
                         group["sha256"][:12], paths))
        return ("Copies", "File bytes", "Redundant", "SHA-256", "Paths"), rows, len(groups)
    if command in ("validate-inventory", "validate-policy"):
        return (), [], 0
    if command == "metadata-diff":
        changes = data["changes"]
        rows = [(c["status"], display(c["section"]), display(c["name"]),
                 metadata_value(c["before"]), metadata_value(c["after"])) for c in changes[:limit]]
        return ("Change", "Section", "Name", "Before", "After"), rows, len(changes)
    if command == "metadata":
        rows = list(metadata_rows(data["package"]))
        return ("Field", "Name", "Value"), rows[:limit], len(rows)
    headers = ("Rule", "Path", "Detail")
    findings = data["findings"]
    rows = [(f["rule"], display(f["path"] or f.get("pattern") or "—"), display(f["message"])) for f in findings[:limit]]
    return headers, rows, len(findings)


def packing_table(data, limit):
    packing = data["compression"]
    if data.get("detail") == "summary":
        return (), [], 0
    if data.get("detail") == "groups":
        groups = packing["groups"]
        items = smallest(groups, limit, key=lambda g: (-abs(g["delta_bytes"]), g["path"]))
        rows = [(size(g["before_bytes"]), size(g["after_bytes"]), signed(g["delta_bytes"]),
                 str(g["counts"]["repacked"]), display(g["path"])) for g in items]
        return ("Compressed before", "Compressed after", "Delta", "Repacked", "Directory"), rows, len(groups)
    changes = packing["changes"]
    items = smallest(changes, limit, key=lambda c: (-abs(c["delta_bytes"]), c["path"]))
    rows = [(c["status"], size(c["before"]["compressed_bytes"]) if c["before"] else "—",
             size(c["after"]["compressed_bytes"]) if c["after"] else "—", signed(c["delta_bytes"]),
             f"{c['before']['method'] if c['before'] else '—'} → {c['after']['method'] if c['after'] else '—'}",
             display(c["path"])) for c in items]
    return ("Packing change", "Compressed before", "Compressed after", "Delta", "Method", "Path"), rows, len(changes)


def zip_metadata_table(data, limit):
    metadata = data["zip_metadata"]
    if data.get("detail") == "groups":
        entries = metadata["groups"]
        rows = [(str(g["counts"]["added"]), str(g["counts"]["removed"]),
                 str(g["counts"]["metadata_changed"]), str(g["counts"]["order_changed"]),
                 display(g["path"])) for g in entries[:limit]]
        return ("Added", "Removed", "Metadata", "Order", "Directory"), rows, len(entries)
    changes = metadata["changes"]
    rows = [(c["status"], ", ".join(c["fields"]) or "—",
             "—" if c["content_changed"] is None else str(c["content_changed"]).lower(),
             display(c["path"])) for c in changes[:limit]]
    return ("ZIP change", "Fields", "Content changed", "Path"), rows, len(changes)


def report_tables(data, limit):
    primary = table_data(data, limit)
    if data["command"] == "diff" and ("compression" in data or "zip_metadata" in data):
        if data.get("detail") == "summary":
            return []
        tables = [("Content changes", primary)]
        if "compression" in data:
            tables.append(("ZIP packing changes", packing_table(data, limit)))
        if "zip_metadata" in data:
            tables.append(("ZIP metadata changes", zip_metadata_table(data, limit)))
        return tables
    return [(None, primary)]

def report_note(data):
    notes = []
    if data.get("detail") == "summary":
        notes.append("Summary only. Individual changes omitted.")
    elif data.get("detail") == "groups":
        notes.append(f"Grouped by directory (depth {data['group_depth']}). Only directories with changes are shown.")
    if data["command"] == "diff" and data.get("detail") == "groups" and "renamed" in data["counts"]:
        notes.append("Moves across groups count in both source and destination rows.")
    if data["command"] == "validate-inventory":
        notes.append("Inventory structure is valid; contents are not authenticated.")
    if data["command"] == "diff" and "compression" in data:
        packing = data["compression"]
        counts = packing["counts"]
        notes.append(f"Compressed file data: {signed(packing['delta_bytes'])}; "
                     + f"{counts['repacked']} repacked with unchanged contents; "
                     + f"other archive bytes: {signed(packing['non_file_delta_bytes']) if packing['non_file_delta_bytes'] is not None else 'n/a'}.")
    if data["command"] == "diff" and "zip_metadata" in data:
        metadata = data["zip_metadata"]
        counts = metadata["counts"]
        comment = metadata["archive_comment"]
        notes.append(f"ZIP metadata: {counts['added']} added · {counts['removed']} removed · "
                     f"{counts['metadata_changed']} metadata changed · {counts['order_changed']} order changed; "
                     f"archive comment: {'n/a' if comment is None else 'changed' if comment['changed'] else 'unchanged'}.")
    if data["command"] == "compression":
        notes.append("Compressed sizes describe ZIP file entries; other bytes include headers, directory entries and archive metadata.")
    if data["command"] in ("manifest", "verify-manifest", "manifest-diff"):
        notes.append("Checksums verify file integrity, not publisher identity.")
    if data["command"] in ("check", "verify-wheel", "verify-manifest"):
        counts = data.get("finding_counts", {})
        if counts:
            notes.append("Findings by rule: " + "; ".join(f"{rule}: {count}" for rule, count in counts.items()) + ".")
    note = selection_note(data)
    if note:
        notes.append(note)
    return " ".join(notes) or None


def selection_note(data):
    selection = data.get("selection")
    if selection is None:
        return None
    full = selection["full"]
    if data["command"] in ("inspect", "duplicates", "compression"):
        total = full["artifact"]
        return f"Filtered report. Full artifact: {total['file_count']:,} files, {size(total['expanded_bytes'])}."
    before, after = full["before"], full["after"]
    return (f"Filtered report. Full artifacts: {before['file_count']:,} → {after['file_count']:,} files; "
            f"expanded delta {signed(after['expanded_bytes'] - before['expanded_bytes'])}.")


def text_report(data, limit):
    first, second, third = summary(data)
    lines = [f"packdelta {data['command']}", "", first, f"{second}  |  {third}", ""]
    note = report_note(data)
    if note:
        lines.extend([note, ""])
    for title, (headers, rows, total) in report_tables(data, limit):
        if title:
            lines.extend([title, ""])
        if rows:
            widths = [min(80, max(len(header), *(len(row[i]) for row in rows))) for i, header in enumerate(headers[:-1])]
            for row in [headers, *rows]:
                lines.append("  ".join([*(value.ljust(width) for value, width in zip(row[:-1], widths)), row[-1]]))
        elif data.get("detail") != "summary" and data["command"] not in ("validate-inventory", "validate-policy"):
            if data["command"] == "duplicates":
                lines.append("No duplicate groups.")
            else:
                lines.append("No entries." if data["command"] in ("inspect", "metadata", "compression", "manifest") else "No changes." if data["command"] in ("diff", "metadata-diff") else "All checks passed.")
        if total > len(rows):
            lines.append(f"\n{total - len(rows):,} more; increase --limit or use --format json.")
        if title:
            lines.append("")
    return "\n".join(lines)


def markdown_cell(value):
    value = html.escape(str(value), quote=True).replace("|", "&#124;").replace("`", "&#96;")
    return value.replace("*", "&#42;").replace("_", "&#95;").replace("[", "&#91;").replace("]", "&#93;")


def markdown_report(data, limit):
    first, second, third = summary(data)
    lines = [f"## Packdelta / {data['command']}", "", markdown_cell(first), "", f"**{markdown_cell(second)}** · {markdown_cell(third)}", ""]
    note = report_note(data)
    if note:
        lines.extend([markdown_cell(note), ""])
    for title, (headers, rows, total) in report_tables(data, limit):
        if title:
            lines.extend([f"### {title}", ""])
        if rows:
            lines.extend(["| " + " | ".join(headers) + " |", "| " + " | ".join("---" for _ in headers) + " |"])
            lines.extend("| " + " | ".join(markdown_cell(value) for value in row) + " |" for row in rows)
        elif title:
            lines.append("No changes.")
        if total > len(rows):
            lines.extend(["", f"Showing {len(rows)} of {total} entries; {total - len(rows)} more entries omitted."])
        if title:
            lines.append("")
    return "\n".join(lines)


def html_report(data, limit):
    esc = html.escape
    first, second, third = summary(data)
    table_parts = []
    shown = total = 0
    for title, (headers, rows, count) in report_tables(data, limit):
        shown += len(rows)
        total += count
        if title:
            table_parts.append(f"<h2>{esc(title)}</h2>")
        if headers:
            headings = "".join(f"<th>{esc(value)}</th>" for value in headers)
            body = "".join("<tr>" + "".join(f"<td>{esc(value)}</td>" for value in row) + "</tr>" for row in rows)
            table_parts.append(f'<div class="scroll"><table><thead><tr>{headings}</tr></thead><tbody>{body}</tbody></table></div>')
        if title and not rows:
            table_parts.append("<p>No changes.</p>")
    more = "Summary only" if data.get("detail") == "summary" or data["command"] in ("validate-inventory", "validate-policy") else f"{shown:,} / {total:,} entries"
    note = report_note(data)
    note_html = f'<p class="muted">{esc(note)}</p>' if note else ""
    table_html = "".join(table_parts)
    content_note = "Selected metadata fields" if data["command"] in ("metadata", "metadata-diff") else "No file contents included"
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="color-scheme" content="dark"><title>Packdelta / {esc(data['command'])}</title>
<style>
*{{box-sizing:border-box}}body{{background:#080808;color:#eee;font:14px system-ui,sans-serif;margin:0}}main{{max-width:1200px;margin:auto;padding:48px 24px}}header{{display:flex;align-items:center;justify-content:space-between;border-bottom:1px solid #303030;padding-bottom:20px}}.brand{{font-weight:700;font-size:20px;letter-spacing:-.04em}}.muted{{color:#a0a0a0}}.eyebrow{{font:12px ui-monospace,monospace;letter-spacing:.12em;text-transform:uppercase}}h1{{font-size:clamp(22px,4vw,38px);letter-spacing:-.04em;overflow-wrap:anywhere}}.metrics{{display:grid;grid-template-columns:1fr 2fr;gap:12px;margin:28px 0}}.metric{{padding:20px;background:#101010;border:1px solid #303030;border-radius:8px}}.value{{font-size:22px;font-weight:600;overflow-wrap:anywhere}}.scroll{{overflow-x:auto;border:1px solid #303030;border-radius:8px}}table{{width:100%;border-collapse:collapse;text-align:left}}th{{background:#151515;color:#a0a0a0;font-size:12px;text-transform:uppercase;letter-spacing:.06em}}th,td{{padding:13px 16px;border-bottom:1px solid #262626}}td{{font:13px ui-monospace,monospace;overflow-wrap:anywhere}}tr:last-child td{{border-bottom:0}}td:last-child{{min-width:200px}}footer{{margin-top:20px;font-size:12px;color:#aaa}}@media(max-width:600px){{main{{padding:28px 16px}}.metrics{{grid-template-columns:1fr}}}}
</style></head><body><main><header><span class="brand">packdelta<span class="muted"> /</span></span><span class="eyebrow muted">Release inventory</span></header>
<p class="eyebrow muted">{esc(data['command'])}</p><h1>{esc(first)}</h1><div class="metrics"><div class="metric"><div class="eyebrow muted">Result</div><div class="value">{esc(second)}</div></div><div class="metric"><div class="eyebrow muted">Summary</div><div class="value">{esc(third)}</div></div></div>
{note_html}{table_html}
<footer>{more} · Generated locally with Packdelta · {content_note}</footer></main></body></html>"""


def render(data, output_format, limit):
    if output_format == "json":
        return json.dumps(data, indent=2, ensure_ascii=True)
    if output_format == "markdown":
        return markdown_report(data, limit)
    if output_format == "html":
        return html_report(data, limit)
    return text_report(data, limit)


def write_report(data, output_format, limit, stream):
    """Write JSON in bounded batches, preserving the existing serialization."""
    if output_format != "json":
        stream.write(render(data, output_format, limit))
    else:
        encoder = json.JSONEncoder(indent=2, ensure_ascii=True)
        parts = []
        length = 0
        for part in encoder.iterencode(data):
            parts.append(part)
            length += len(part)
            if length >= 65536:
                stream.write("".join(parts))
                parts.clear()
                length = 0
        if parts:
            stream.write("".join(parts))
    stream.write("\n")
