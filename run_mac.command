#!/bin/zsh
set -e
cd "$(dirname "$0")"

if [ ! -x ".venv/bin/python" ]; then
  /usr/bin/python3 -m venv .venv
fi

if ! .venv/bin/python - <<'PY' >/dev/null 2>&1
import openpyxl
import docx
PY
then
  .venv/bin/python -m pip install -r requirements.txt
fi

exec .venv/bin/python web_app.py
