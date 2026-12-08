#!/bin/bash
set -euo pipefail

tool_dir="$(cd "$(dirname "$0")" && pwd)"
cd "$tool_dir"

if ! command -v python3 >/dev/null 2>&1; then
  echo "Please install Python 3.10 or newer, then open this tool again."
  read -r -p "Press Return to close..." || true
  exit 1
fi
if ! python3 -c 'import sys; assert sys.version_info >= (3, 10)' 2>/dev/null; then
  echo "Python 3.10 or newer is required."
  read -r -p "Press Return to close..." || true
  exit 1
fi

if [[ ! -x "$tool_dir/.venv/bin/python" ]]; then
  echo "Preparing the tool (first run only)..."
  python3 -m venv "$tool_dir/.venv"
fi
python_bin="$tool_dir/.venv/bin/python"
if ! "$python_bin" -c 'import numpy, scipy, PIL' >/dev/null 2>&1; then
  echo "Installing image-processing dependencies (first run only)..."
  "$python_bin" -m pip install -r "$tool_dir/requirements.txt"
fi

if [[ $# -ge 1 ]]; then
  input_photo="$1"
else
  input_photo="$(osascript -e 'POSIX path of (choose file with prompt "Choose one portrait photo")')" || exit 0
fi

"$python_bin" "$tool_dir/square_extend_one_input.py" "$input_photo"
echo "Done. The square PNG is beside your original photo."
read -r -p "Press Return to close..." || true
