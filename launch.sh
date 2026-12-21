#!/usr/bin/env bash
# Usage: ./launch.sh <script.py> [args...]
# Ensures Python 3.10+, a .venv, and requirements.txt, then runs the script inside the venv.
set -euo pipefail

cd "$(dirname "$0")"
VENV=.venv
STAMP=$VENV/.requirements-installed

die() { echo "error: $*" >&2; exit 1; }

[ $# -ge 1 ] || die "usage: $0 <script.py> [args...]"
[ -f "$1" ] || die "no such script: $1"

# Pick the newest Python 3.10+ on the PATH. Cloud shells often ship an older python3
# alongside a newer python3.x.
PY=""
for c in python3.13 python3.12 python3.11 python3.10 python3; do
  if command -v "$c" >/dev/null 2>&1 && "$c" -c 'import sys; sys.exit(sys.version_info < (3, 10))' 2>/dev/null; then
    PY=$(command -v "$c"); break
  fi
done
[ -n "$PY" ] || die "Python 3.10+ required, found $(python3 -V 2>&1 || echo none). On AWS CloudShell: sudo dnf install -y python3.11"

if [ ! -x "$VENV/bin/python" ]; then
  echo "creating $VENV" >&2
  "$PY" -m venv "$VENV" || die "venv creation failed (Debian/Ubuntu: apt install python3-venv)"
fi

if [ ! -f "$STAMP" ] || [ requirements.txt -nt "$STAMP" ]; then
  echo "installing requirements" >&2
  "$VENV/bin/python" -m pip install -q -r requirements.txt || die "pip install failed"
  touch "$STAMP"
fi

exec "$VENV/bin/python" "$@"
