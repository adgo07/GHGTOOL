"""Replay independent annual cases through the packaged formal-calculation entry point."""
from decimal import Decimal
from hashlib import sha256
from importlib.resources import files
import json
from pathlib import Path

from packages.application.enterprise_accounting import EnterpriseCalculator, EnterpriseInput, INDUSTRIES


ASSETS = ("grid_2015_parameters.json", "energy_gwp_parameters.json", "regional_gwp_parameters.json")


def verify_industries(case_directory: Path) -> dict:
    groups = {}
    for path in sorted(case_directory.glob("*_enterprise_forms.json")):
        entries = json.loads(path.read_text(encoding="utf-8-sig"))
        if set(groups).intersection(entries):
            raise ValueError("重复的标准年度验证用例。")
        groups.update(entries)
    if set(groups) != set(INDUSTRIES):
        raise ValueError("年度算例与正式核算标准清单不一致。")

    assets = {}
    for name in ASSETS:
        content = files("packages.standards").joinpath(name).read_bytes()
        version = json.loads(content)["asset_version"]
        if not isinstance(version, str) or not version:
            raise ValueError(f"随包参数资源版本缺失：{name}")
        assets[name] = {"version": version, "sha256": sha256(content).hexdigest()}

    results = {}
    for sid, case in sorted(groups.items()):
        value = EnterpriseInput.make(sid, "probe.annual", case["header"], case["tables"])
        outcome = EnterpriseCalculator(sid).calculate(value)
        if not outcome.successful:
            raise ValueError(f"{sid} 年度样例未完成：{outcome.problems!r}")
        result = outcome.result
        if result.standard_id != sid or not result.lines or Decimal(result.total_amount) != Decimal(case["expected"]):
            raise ValueError(f"{sid} 年度核算实际值 {result.total_amount}，独立预期 {case['expected']}。")
        results[sid] = {"algorithm_version": result.algorithm_version, "total": str(result.total_amount),
                        "unit": result.total_unit, "parameters": len(outcome.parameter_snapshots)}
    return {"results": results, "assets": assets}
