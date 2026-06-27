from __future__ import annotations

import json
import sys
import traceback
from pathlib import Path

from backend_generate import run as run_generate
from backend_import_workbook import read_workbook


def main(argv: list[str]) -> int:
    if len(argv) < 3 or argv[1] not in {"generate", "import"}:
        print(json.dumps({"ok": False, "error": "用法：backend_cli generate <config.json> 或 backend_cli import <workbook.xlsx>"}, ensure_ascii=False))
        return 2
    try:
        mode = argv[1]
        path = Path(argv[2])
        if mode == "generate":
            result = run_generate(path)
        else:
            result = read_workbook(path)
        print(json.dumps(result, ensure_ascii=False))
        return 0
    except Exception:
        print(json.dumps({"ok": False, "error": traceback.format_exc()}, ensure_ascii=False))
        return 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
