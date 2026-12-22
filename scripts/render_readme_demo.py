"""Regenerate the README terminal demo from the local CLI and synthetic archives."""
from pathlib import Path
import os
import subprocess
import sys
import tempfile
from xml.sax.saxutils import escape

ROOT = Path(__file__).resolve().parents[1]
ARGS = ["diff", "app-v1.zip", "app-v2.zip", "--strip-before", "1", "--strip-after", "1"]
HEADER = '''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1000 448" role="img" aria-labelledby="title desc">
  <title id="title">Packdelta release archive comparison</title>
  <desc id="desc">Actual terminal output for the two synthetic archives created by examples/make_demo.py.</desc>
  <defs>
    <linearGradient id="frame" x2="0" y2="1">
      <stop stop-color="#1c242e"/>
      <stop offset="1" stop-color="#111820"/>
    </linearGradient>
  </defs>
  <rect width="1000" height="448" rx="20" fill="#0b1016"/>
  <rect x="1" y="1" width="998" height="446" rx="19" fill="none" stroke="#404a56" stroke-width="2"/>
  <rect x="17" y="17" width="966" height="414" rx="12" fill="#10161d" stroke="#36414d"/>
  <path d="M29 17h942a12 12 0 0 1 12 12v34H17V29a12 12 0 0 1 12-12Z" fill="url(#frame)"/>
  <path d="M17 63h966" stroke="#36414d"/>
  <circle cx="38" cy="40" r="5" fill="#ef8585"/>
  <circle cx="56" cy="40" r="5" fill="#e9c078"/>
  <circle cx="74" cy="40" r="5" fill="#69e5a0"/>
  <text x="500" y="45" text-anchor="middle" font-family="Arial, Helvetica, sans-serif" font-size="15" font-weight="600" fill="#c3cdd8">Packdelta · Release comparison</text>
  <text x="956" y="45" text-anchor="end" font-family="Arial, Helvetica, sans-serif" font-size="12" fill="#9aa9b7">demo / terminal</text>
  <g font-family="DejaVu Sans Mono, Consolas, Liberation Mono, monospace" font-size="16" xml:space="preserve">
'''

def main():
    # Isolate the demo from the working directory and use the checkout's CLI.
    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run([sys.executable, str(ROOT / "examples/make_demo.py")],
                       cwd=tmp, check=True)
        env = dict(os.environ, PYTHONPATH=str(ROOT / "src"),
                   PYTHONUTF8="1")
        output = subprocess.check_output([sys.executable, "-m", "packdelta", *ARGS],
                                         cwd=Path(tmp) / "demo", env=env,
                                         encoding="utf-8")
    lines = output.splitlines()
    if len(lines) != 12 or max(map(len, lines)) > 94:
        raise ValueError("Demo layout needs updating for the changed CLI output")
    elements = [HEADER, '    <text x="36" y="96" fill="#69e5a0">$ <tspan fill="#e5edf5">'
                + escape("packdelta " + " ".join(ARGS)) + '</tspan></text>']
    for index, line in enumerate(lines):
        if not line:
            continue
        color = "#dbe4ed"
        if line.startswith("added") or line.startswith("+"):
            color = "#89e7ac"
        elif line.startswith("removed"):
            color = "#f2a0a0"
        elif line.startswith("Change"):
            color = "#a2b1c1"
        if line.startswith("modified"):
            color = "#ebce8b"
        elements.append(f'    <text x="36" y="{130 + index * 23}" fill="{color}">{escape(line)}</text>')
    elements.extend(['  </g>', '</svg>', ''])
    (ROOT / ".github/assets/demo.svg").write_text("\n".join(elements), encoding="utf-8")

if __name__ == "__main__":
    main()
