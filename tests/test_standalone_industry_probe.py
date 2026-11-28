"""Require the same independent annual vectors for source and packaged diagnostics."""
import json
from pathlib import Path
import unittest
from unittest.mock import patch

from scripts.standalone_industry_probe import ASSETS, verify_industries
from scripts import standalone_entry
from packages.application.enterprise_accounting import INDUSTRIES


CASES = Path(__file__).resolve().parents[1] / "conformance" / "regional"


class StandaloneIndustryProbeTests(unittest.TestCase):
    def test_each_dynamic_implementation_and_packaged_parameter_is_exercised(self):
        report = verify_industries(CASES)
        self.assertEqual(set(report["results"]), set(INDUSTRIES))
        self.assertEqual(len(report["results"]), 51)
        self.assertEqual(set(report["assets"]), set(ASSETS))
        for proof in report["assets"].values():
            self.assertEqual(len(proof["sha256"]), 64)

    def test_fixture_coverage_and_independent_total_are_required(self):
        with self.assertRaisesRegex(ValueError, "清单"):
            verify_industries(CASES / "missing")
        original = Path.read_text
        def wrong_total(path, *args, **kwargs):
            raw = original(path, *args, **kwargs)
            if path.parent != CASES:
                return raw
            data = json.loads(raw)
            data[next(iter(data))]["expected"] = "-999"
            return json.dumps(data)
        with patch.object(Path, "read_text", wrong_total), self.assertRaisesRegex(ValueError, "独立预期"):
            verify_industries(CASES)

    def test_probe_requires_external_test_input_and_exclusive_output(self):
        for arguments in (["--probe-industries", "result.json"],
                          ["--probe-images", "result.json", "--industry-cases", str(CASES)]):
            with self.subTest(args=arguments), patch("sys.argv", ["app", *arguments]), self.assertRaises(SystemExit):
                standalone_entry.entry()
