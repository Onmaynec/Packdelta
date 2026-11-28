import html
import json
import unicodedata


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
            f"{counts['added']} added · {counts['removed']} removed · {counts['modified']} modified · {counts['mode']} mode",
        )
    return (
        f"{display(data['artifact']['name'])}",
        "PASS" if data["passed"] else "FAIL",
        f"{len(data['findings'])} policy findings",
    )


def table_data(data, limit=None):
    command = data["command"]
    if command == "inspect":
        items = sorted(data["artifact"]["files"], key=lambda e: (-e["size"], e["path"]))
        headers = ("Bytes", "SHA-256", "Path")
        rows = [(size(entry["size"]), entry["sha256"][:12], display(entry["path"])) for entry in items]
    elif command == "diff":
        headers = ("Change", "Before", "After", "Delta", "Path")
        items = sorted(data["changes"], key=lambda c: (-abs(c["delta_bytes"]), c["path"]))
        rows = [
            (
                c["status"],
                size(c["before"]["size"]) if c["before"] else "—",
                size(c["after"]["size"]) if c["after"] else "—",
                signed(c["delta_bytes"]),
                display(c["path"]),
            )
            for c in items
        ]
    else:
        headers = ("Rule", "Path", "Detail")
        rows = [(f["rule"], display(f["path"] or "—"), display(f["message"])) for f in data["findings"]]
    return headers, rows[:limit], len(rows)


def selection_note(data):
    selection = data.get("selection")
    if selection is None:
        return None
    full = selection["full"]
    if data["command"] == "inspect":
        total = full["artifact"]
        return f"Filtered report. Full artifact: {total['file_count']:,} files, {size(total['expanded_bytes'])}."
    before, after = full["before"], full["after"]
    return (f"Filtered report. Full artifacts: {before['file_count']:,} → {after['file_count']:,} files; "
            f"expanded delta {signed(after['expanded_bytes'] - before['expanded_bytes'])}.")


def text_report(data, limit):
    first, second, third = summary(data)
    headers, rows, total = table_data(data, limit)
    lines = [f"packdelta {data['command']}", "", first, f"{second}  |  {third}", ""]
    note = selection_note(data)
    if note:
        lines.extend([note, ""])
    if rows:
        widths = [max(len(header), *(len(row[i]) for row in rows)) for i, header in enumerate(headers[:-1])]
        for row in [headers, *rows]:
            lines.append("  ".join([*(value.ljust(width) for value, width in zip(row[:-1], widths)), row[-1]]))
    else:
        lines.append("No entries." if data["command"] == "inspect" else "No changes." if data["command"] == "diff" else "All checks passed.")
    if total > len(rows):
        lines.append(f"\n{total - len(rows):,} more; increase --limit or use --format json.")
    return "\n".join(lines)


def markdown_cell(value):
    value = html.escape(str(value), quote=True).replace("|", "&#124;").replace("`", "&#96;")
    return value.replace("*", "&#42;").replace("_", "&#95;").replace("[", "&#91;").replace("]", "&#93;")


def markdown_report(data, limit):
    first, second, third = summary(data)
    headers, rows, total = table_data(data, limit)
    lines = [f"## Packdelta / {data['command']}", "", markdown_cell(first), "", f"**{markdown_cell(second)}** · {markdown_cell(third)}", ""]
    note = selection_note(data)
    if note:
        lines.extend([markdown_cell(note), ""])
    if rows:
        lines.extend(["| " + " | ".join(headers) + " |", "| " + " | ".join("---" for _ in headers) + " |"])
        lines.extend("| " + " | ".join(markdown_cell(value) for value in row) + " |" for row in rows)
    if total > len(rows):
        lines.extend(["", f"{total - len(rows)} more entries omitted."])
    return "\n".join(lines)


def html_report(data, limit):
    esc = html.escape
    first, second, third = summary(data)
    headers, rows, total = table_data(data, limit)
    headings = "".join(f"<th>{esc(value)}</th>" for value in headers)
    body = "".join(
        "<tr>" + "".join(f"<td>{esc(value)}</td>" for value in row) + "</tr>" for row in rows
    )
    more = f"{len(rows):,} / {total:,} entries"
    note = selection_note(data)
    note_html = f'<p class="muted">{esc(note)}</p>' if note else ""
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="color-scheme" content="dark"><title>Packdelta / {esc(data['command'])}</title>
<style>
*{{box-sizing:border-box}}body{{background:#080808;color:#eee;font:14px system-ui,sans-serif;margin:0}}main{{max-width:1200px;margin:auto;padding:48px 24px}}header{{display:flex;align-items:center;justify-content:space-between;border-bottom:1px solid #303030;padding-bottom:20px}}.brand{{font-weight:700;font-size:20px;letter-spacing:-.04em}}.muted{{color:#a0a0a0}}.eyebrow{{font:12px ui-monospace,monospace;letter-spacing:.12em;text-transform:uppercase}}h1{{font-size:clamp(22px,4vw,38px);letter-spacing:-.04em;overflow-wrap:anywhere}}.metrics{{display:grid;grid-template-columns:1fr 2fr;gap:12px;margin:28px 0}}.metric{{padding:20px;background:#101010;border:1px solid #303030;border-radius:8px}}.value{{font-size:22px;font-weight:600;overflow-wrap:anywhere}}.scroll{{overflow-x:auto;border:1px solid #303030;border-radius:8px}}table{{width:100%;border-collapse:collapse;text-align:left}}th{{background:#151515;color:#a0a0a0;font-size:12px;text-transform:uppercase;letter-spacing:.06em}}th,td{{padding:13px 16px;border-bottom:1px solid #262626}}td{{font:13px ui-monospace,monospace;overflow-wrap:anywhere}}tr:last-child td{{border-bottom:0}}td:last-child{{min-width:200px}}footer{{margin-top:20px;font-size:12px;color:#aaa}}@media(max-width:600px){{main{{padding:28px 16px}}.metrics{{grid-template-columns:1fr}}}}
</style></head><body><main><header><span class="brand">packdelta<span class="muted"> /</span></span><span class="eyebrow muted">Release inventory</span></header>
<p class="eyebrow muted">{esc(data['command'])}</p><h1>{esc(first)}</h1><div class="metrics"><div class="metric"><div class="eyebrow muted">Result</div><div class="value">{esc(second)}</div></div><div class="metric"><div class="eyebrow muted">Summary</div><div class="value">{esc(third)}</div></div></div>
{note_html}<div class="scroll"><table><thead><tr>{headings}</tr></thead><tbody>{body}</tbody></table></div>
<footer>{more} · Generated locally with Packdelta · No file contents included</footer></main></body></html>"""


def render(data, output_format, limit):
    if output_format == "json":
        return json.dumps(data, indent=2, ensure_ascii=True)
    if output_format == "markdown":
        return markdown_report(data, limit)
    if output_format == "html":
        return html_report(data, limit)
    return text_report(data, limit)
