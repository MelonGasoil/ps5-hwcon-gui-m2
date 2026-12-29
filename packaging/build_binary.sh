#!/usr/bin/env bash
# Builds the standalone PS5 Hardware Control executable.

set -euo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.."

SPEC_DIR="$(mktemp -d)"
trap 'rm -rf -- "$SPEC_DIR"' EXIT

pyi-makespec \
  --onefile \
  --name ps5-hwcon-gui \
  --specpath "$SPEC_DIR" \
  --paths "$PWD" \
  --add-data "$PWD/ps5hwcon/icon.png:ps5hwcon" \
  --add-data "$PWD/ps5hwcon/check.svg:ps5hwcon" \
  --exclude-module tkinter \
  "$PWD/packaging/pyinstaller_entry.py"

python3 - "$SPEC_DIR/ps5-hwcon-gui.spec" <<'PY'
import sys
from pathlib import Path

p = Path(sys.argv[1])
text = p.read_text()

anchor = "\npyz = PYZ("

replacement = """
# Use the host Fontconfig library with the host configuration.
excluded = [
    entry for entry in a.binaries
    if entry[0].rsplit("/", 1)[-1].startswith(("libfontconfig.so", "libexpat.so"))
]

print("Excluded bundled system libraries:", excluded)

a.binaries = [
    entry for entry in a.binaries
    if entry not in excluded
]

pyz = PYZ("""

assert anchor in text
p.write_text(text.replace(anchor, replacement, 1))
PY

pyinstaller \
  --noconfirm \
  --clean \
  --distpath "$PWD/dist" \
  --workpath "$PWD/build" \
  "$SPEC_DIR/ps5-hwcon-gui.spec"

echo "Built dist/ps5-hwcon-gui"
