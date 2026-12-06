"""Compatibility import for the industry workbook adapter."""

import sys

import packages.excel.industry_workbook as industry_workbook

sys.modules[__name__] = industry_workbook
