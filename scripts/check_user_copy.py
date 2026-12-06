"""Check directly visible desktop wording, including accessible input help."""
from __future__ import annotations

import ast
from collections import defaultdict
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
# Inspect user-facing arguments only. Identifiers, formula symbols, diagnostic
# payloads, logger arguments and versioned records have their own contracts.
TEXT_CALLS = {
    "QLabel", "QPushButton", "QCheckBox", "QGroupBox", "setText",
    "setToolTip", "setPlaceholderText", "setAccessibleDescription",
    "setAccessibleName", "setWindowTitle",
}
INTERNAL = re.compile(r"(?<![A-Za-z])(?:Domain|Resolver|FCV|FCm|FCh|SHA-256)(?![A-Za-z])|参数快照|内部周期")
OBSOLETE = {"计算并保存记录", "计算并生成正式记录", "导出核算报告（Word）", "导出报告（Word）"}


def visible_fragments(path: Path):
    tree = ast.parse(path.read_text(encoding="utf-8-sig"))
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        name = getattr(node.func, "attr", None) or getattr(node.func, "id", None)
        arguments = []
        if name in TEXT_CALLS and node.args:
            arguments.append(node.args[0])
        if name == "_button" and len(node.args) >= 2:
            arguments.append(node.args[1])
        arguments.extend(item.value for item in node.keywords if item.arg == "help_text")
        for argument in arguments:
            for value in ast.walk(argument):
                if isinstance(value, ast.Constant) and isinstance(value.value, str):
                    yield value.lineno, value.value.strip()


def main() -> int:
    errors = []
    usages = defaultdict(list)
    for path in sorted((ROOT / "packages/ui").rglob("*.py")):
        for line, value in visible_fragments(path):
            location = f"{path.relative_to(ROOT).as_posix()}:{line}"
            if INTERNAL.search(value) or value in OBSOLETE:
                errors.append(f"{location} 普通界面含内部术语或旧操作名：{value}")
            if len(value) >= 15 and value.endswith(("。", "！", "？")):
                usages[value].append(location)
    for sentence, locations in sorted(usages.items()):
        if len(locations) >= 3:
            print(f"文案重复 {len(locations)} 次：{sentence}（{', '.join(locations)}）")
    for error in errors:
        print(error, file=sys.stderr)
    return int(bool(errors))


if __name__ == "__main__":
    raise SystemExit(main())
