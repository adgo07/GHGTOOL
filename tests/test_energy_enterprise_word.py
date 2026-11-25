"""The annual Word brief consumes frozen business results, including non-additive disclosures."""
from datetime import datetime, timezone
from decimal import Decimal
from io import BytesIO
import json
from types import SimpleNamespace
import unittest

from docx import Document
from packages.application.enterprise_accounting import EnterpriseCalculator, EnterpriseInput, enterprise_report
from packages.core.models import ParameterSelectionMethod
from packages.infrastructure.reporting.word_renderer import render_report_docx


def frozen_report(standard, header, tables):
    value=EnterpriseInput.make(standard,"test.1",{"year":"2026","scope_confirmed":True,**header},tables)
    now=datetime(2026,11,25,tzinfo=timezone.utc)
    result=EnterpriseCalculator(standard).calculate(value,calculated_at=now)
    assert result.successful, result.problems
    evidence=result.evidence
    record=SimpleNamespace(standard_id=standard,standard_version=evidence.standard_version,
                           input_snapshot=evidence.input_snapshot,calculation_result=result.result,record_id="test.1",
                           created_at=now,problems=result.problems)
    model=enterprise_report(record,*[json.loads(getattr(evidence,name)) for name in (
        "raw_input_snapshot_json","trace_snapshot_json","provenance_snapshot_json","reporting_snapshot_json","report_qualification_json")])
    document=Document(BytesIO(render_report_docx(model)))
    rows=[[cell.text for cell in row.cells] for table in document.tables for row in table.rows]
    return result,rows


class FrozenIndustryBriefTests(unittest.TestCase):
    def test_chemical_units_and_green_power_visible_but_not_counted_twice(self):
        result,rows=frozen_report("gbt_32151_10_2023",{"nitric_activity":"否"},{
            "power_in":[dict(unit_id="车间甲",amount=10,factor=".3",source_note="laboratory"),
                        dict(unit_id="车间乙",amount=20,factor=".2")],
            "green_power":[dict(kind="外购",amount=12)],})
        self.assertEqual(result.result.total_amount,7)
        for label,value in (("车间甲",3),("车间乙",4),("外购绿电",12)):
            self.assertTrue(any(row[0]==label and Decimal(row[1])==value for row in rows),rows)
        self.assertTrue(any("laboratory" in cell for row in rows for cell in row))

    def test_unit_summary_uses_unit_frozen_with_the_record(self):
        standard = "gbt_32151_15_2023"
        now = datetime(2026, 11, 25, tzinfo=timezone.utc)
        record = SimpleNamespace(
            standard_id=standard, standard_version="2023", created_at=now, record_id="refinery.sample", problems=(),
            input_snapshot=SimpleNamespace(enterprise_name="化工厂区", period=SimpleNamespace(start=now)),
            calculation_result=SimpleNamespace(total_amount=Decimal("3"), total_unit="tCO₂"),
        )
        trace = {"lines": [], "unit_totals": {"厂区甲": "1", "厂区乙": "2"}}
        report = enterprise_report(record, {}, trace, {"parameters": []}, {}, {})
        table = next(table for section in report.sections for table in section.tables if table.table_id == "units")
        self.assertEqual([row.cells[-1].value for row in table.rows], ["tCO₂", "tCO₂"])

    def test_coal_appendix_d_market_only_is_visible_alongside_mine_post_activity(self):
        result,rows=frozen_report("gbt_32151_11_2026",{"noncontinuous_annual":"否"},{
            "nonfossil_power":[dict(flow_id="交易甲",route="市场交易单列",amount=5,factor=".2",inclusion="仅单列")],
            "mines":[dict(mine_id="矿甲",kind="露天",method="产量因子",coal=10000,ch4_factor=1,post_activity="有",post_factor=".2")],})
        self.assertEqual(result.result.total_amount,Decimal("240.912"))
        self.assertTrue(any("市场交易单列" in row[0] and "仅单列" in row[0] and Decimal(row[1])==1 for row in rows))
        self.assertTrue(any("矿甲" in row[0] and "矿后甲烷" in row[0] and Decimal(row[1])==Decimal(".2") for row in rows))
        self.assertTrue(any(s.selection_method==ParameterSelectionMethod.SYSTEM_RECOMMENDED and s.unit_used=="tCO₂e/tCH₄"
                            for s in result.parameter_snapshots))
        self.assertTrue(any("6.2.3.1" in cell and "GB/T 32151.11" in cell for row in rows for cell in row))
