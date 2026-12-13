from __future__ import annotations

import base64
import json
import sys
import traceback
from pathlib import Path

from backend_generate import run as run_generate
from backend_import_workbook import read_workbook
from student_import_plan import run_payload as run_student_import_plan


def main(argv: list[str]) -> int:
    if len(argv) < 3 or argv[1] not in {"generate", "import", "plan-students", "statistics"}:
        print(json.dumps({"ok": False, "error": "用法：backend_cli generate <config.json>、import <workbook.xlsx> 或 plan-students <导入配置.json>"}, ensure_ascii=False))
        return 2
    try:
        mode = argv[1]
        path = Path(argv[2])
        if mode == "statistics":
            from statistics_pdf import preview_statistics
            preview = preview_statistics(json.loads(path.read_text(encoding="utf-8")))
            result = {"ok": True, **{k: v for k,v in preview.items() if k not in ("pdf","pages")},
                      "pdf": base64.b64encode(preview["pdf"]).decode("ascii")}
        elif mode == "generate":
            result = run_generate(path)
        elif mode == "import":
            result = read_workbook(path)
        else:
            result = run_student_import_plan(json.loads(path.read_text(encoding="utf-8")))
        print(json.dumps(result, ensure_ascii=False))
        return 0
    except Exception:
        print(json.dumps({"ok": False, "error": traceback.format_exc()}, ensure_ascii=False))
        return 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
