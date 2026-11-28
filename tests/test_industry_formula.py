"""Cross-industry input contracts, independent of any reference factor database."""
import unittest
from decimal import Decimal, Inexact, ROUND_DOWN, localcontext

from packages.standards.industry_formula import Field, Formula


class IndustryFormulaTests(unittest.TestCase):
    def setUp(self):
        self.f = Formula("weighted", "试算", "测试条款", (
            Field("mass", "质量", "t"),
            Field("fraction", "质量分数", "%", maximum="100"),
            Field("divisor", "计量值", "t", exclusive_minimum=True),
        ), "t", lambda x: x["mass"] * x["fraction"] / 100 / x["divisor"])

    def test_zero_is_a_value_and_endpoints_are_inclusive(self):
        self.assertEqual(self.f.calculate({"mass": "0", "fraction": "100", "divisor": "1"}), 0)

    def test_missing_nonfinite_extra_invalid_and_out_of_range_are_rejected(self):
        valid = {"mass": "12", "fraction": "70", "divisor": "3"}
        for key, value in (("fraction","100.0001"),("mass","-1"),("mass",True),("mass",0.1),
                           ("mass","NaN"),("mass","Infinity"),("divisor","0"),("mass",""),
                           ("mass","=2+3"),("mass",None),("unknown","3")):
            with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                self.f.calculate({**valid, key: value})
        with self.assertRaises(ValueError):
            self.f.calculate({"mass":"0"})

    def test_result_is_independent_of_host_context(self):
        with localcontext() as context:
            context.prec = 4
            context.rounding = ROUND_DOWN
            context.traps[Inexact] = True
            context.Emax = 4
            result = self.f.calculate({"mass":"2000000","fraction":"100","divisor":"3"})
        self.assertEqual(result, Decimal("666666.6666666666666666666666666666666667"))
