"""Replay independent annual cases through the packaged formal-calculation entry point."""
from copy import deepcopy
from decimal import Decimal
from hashlib import sha256
from importlib.resources import files
import json
from pathlib import Path

from packages.application.enterprise_accounting import EnterpriseCalculator, EnterpriseInput, industry_module
from packages.application.enterprise_registry import INDUSTRIES
from packages.application.formal_accounting import FormalAccountingUseCase
from packages.persistence import InMemoryRecordRepository


ASSETS = ("grid_2015_parameters.json", "energy_gwp_parameters.json", "regional_gwp_parameters.json",
          "industry_fluorinated_gwp.json", "national_default_factors.json", "annual_factor_library.json",
          "power_2015_fuel_parameters.json", "cold_store_refrigerants.json")


def _fixture_input(standard, case, review):
    """Attach the probe's declared evidence and use the packaged national library for selected rows."""
    case = deepcopy(case)
    locations = {"header": [case["header"]], **case["tables"]}
    spec = industry_module(standard).FORM_SPEC
    source_tables = {"header": ("企业信息", spec["headers"]), **spec["tables"]}
    for table, row, context in review.get("factor_context", ()):
        locations[table][row - 1].update(context)
    for table, row, field, mode in review["sources"]:
        if mode == "国家库":
            locations[table][row - 1][field + "_factor_basis"] = mode
            continue
        title, fields = source_tables[table]
        label = next(label for key, label, _ in fields if key == field)
        evidence = f"合成演示资料 · {title}第 {row} 行（{label}）"
        if mode == "核算报告":
            evidence += f"｜{title}第 {row} 行｜合成核算底表及方法"
        locations[table][row - 1][field + "_factor_basis"] = f"{mode}：{evidence}"
    if "fixed_input" in review:
        table, row, field, amount = review["fixed_input"]
        locations[table][row - 1][field] = amount
    return case


def _positive_fixture(case, declaration):
    case = deepcopy(case)
    for table in declaration["omit"]:
        del case["tables"][table]
    case["header"].update(declaration.get("header", {}))
    case["tables"].update(declaration.get("add", {}))
    return case


def verify_industries(case_directory: Path) -> dict:
    groups = {}
    for path in sorted(case_directory.glob("*_enterprise_forms.json")):
        entries = json.loads(path.read_text(encoding="utf-8-sig"))
        if set(groups).intersection(entries):
            raise ValueError("重复的标准年度验证用例。")
        groups.update(entries)
    if set(groups) != set(INDUSTRIES):
        raise ValueError("年度算例与正式核算标准清单不一致。")
    reviews = json.loads((case_directory / "standalone_factor_acceptance.json").read_text(encoding="utf-8"))
    if set(reviews) != set(groups):
        raise ValueError("年度取值来源记录与成品验证清单不一致。")

    assets = {}
    for name in ASSETS:
        content = files("packages.standards").joinpath(name).read_bytes()
        version = json.loads(content)["asset_version"]
        if not isinstance(version, str) or not version:
            raise ValueError(f"随包参数资源版本缺失：{name}")
        assets[name] = {"version": version, "sha256": sha256(content).hexdigest()}

    results = {}
    for sid, case in sorted(groups.items()):
        review = reviews[sid]
        case = _fixture_input(sid, case, review)
        value = EnterpriseInput.make(sid, "probe.annual", case["header"], case["tables"])
        records = InMemoryRecordRepository()
        formal = FormalAccountingUseCase(EnterpriseCalculator(sid), records)
        outcome = formal.calculate(value)
        source_guard = None
        expected = review.get("corrected_total", case["expected"])
        if "missing_source" in review:
            if (not outcome.blocked or outcome.record is not None or records.list_all()
                    or not any(problem.code == "IND-VAL-INPUT"
                               and review["missing_source"] in problem.message
                               and "取值依据" in problem.message for problem in outcome.problems)):
                raise ValueError(f"{sid} 无来源的旧因子未被正确阻止：{outcome.problems!r}")
            source_guard = {"status": "BLOCKED_MISSING_SOURCE", "field": review["missing_source"]}
            if "positive" not in review:
                results[sid] = {"status": "AWAITING_VERIFIED_POSITIVE", "source_guard": source_guard}
                continue
            case = _positive_fixture(case, review["positive"])
            value = EnterpriseInput.make(sid, "probe.annual", case["header"], case["tables"])
            expected = review["positive"]["expected"]
            outcome = formal.calculate(value)
        if not outcome.successful:
            raise ValueError(f"{sid} 年度样例未完成：{outcome.problems!r}")
        result = outcome.result
        if (result.standard_id != sid or not result.lines or Decimal(result.total_amount) != Decimal(expected)
                or outcome.record is None or len(records.list_all()) != 1):
            raise ValueError(f"{sid} 年度核算实际值 {result.total_amount}，独立预期 {expected}。")
        factor_id = review.get("positive", {}).get("factor_id")
        if factor_id and not any(item.factor_id == factor_id for item in outcome.parameter_snapshots):
            raise ValueError(f"{sid} 年度记录未冻结预期的正式国家库来源：{factor_id}")
        results[sid] = {
            "status": "COMPLETED", "algorithm_version": result.algorithm_version, "total": str(result.total_amount),
            "unit": result.total_unit, "parameters": len(outcome.parameter_snapshots),
            **({"source_guard": source_guard} if source_guard is not None else {}),
        }
    return {"results": results, "assets": assets}
