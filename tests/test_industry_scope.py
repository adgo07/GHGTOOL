import re
import unittest
from pathlib import Path

from packages.ui.industry_scope import INDUSTRY_SCOPE, edition_stage


def support_rows():
    source = Path(__file__).resolve().parents[1] / "docs/USER_STANDARD_SUPPORT.md"
    for line in source.read_text("utf8").splitlines():
        if not line.startswith("| [GB/T 32151."):
            continue
        _, ref, *cells, _ = line.split("|")
        number, year, name = re.match(r" \[GB/T 32151\.(\d+)—(\d+) (.*?)\]", ref).groups()
        values = [re.sub(r"\[([^]]+)\]\([^)]+\)", r"\1", x.strip()).replace("\x60", "") for x in cells]
        yield ("gbt_32151_" + number + "_" + year, year), (f"GB/T 32151.{number}—{year}", name, *values)



class IndustryScopeTests(unittest.TestCase):
    def test_scope_matches_published_checklist(self):
        self.assertEqual(len(INDUSTRY_SCOPE), 52)
        self.assertEqual(INDUSTRY_SCOPE, dict(support_rows()))
        self.assertEqual(sum(edition_stage(*key) == "测试" for key in INDUSTRY_SCOPE), 51)
        self.assertEqual(edition_stage("gbt_32151_34_2024", "2024"), "待验收")
        self.assertFalse(edition_stage("gbt_32151_34_2024", "2025"))

    def test_incomplete_annual_cover_identifies_missing_tables(self):
        from io import BytesIO
        from docx import Document
        from packages.application.reporting.annual_format import arrange_annual_report
        from packages.core.reporting_model import ReportModel, ReportSection
        from packages.infrastructure.reporting import render_report_docx

        sections = arrange_annual_report("gbt_32151_8_2023", (ReportSection("enterprise", "", ()),), (), {})
        missing = next(s for s in sections if s.section_id == "pending-annexes")
        model = ReportModel("1", "example", "水泥生产企业", "2023", "2025年度", "", (), sections, (),
                            layout_id="industry-annual-v2", cover_fields=(("企业", "示例"),))
        document = Document(BytesIO(render_report_docx(model)))
        self.assertIn("测试 · 编制稿", document.paragraphs[1].text)
        self.assertIn("适用版本：2023", document.paragraphs[1].text)
        self.assertIn("B.2", missing.notes[0])
        self.assertEqual(document.paragraphs[3].text, missing.notes[0])
